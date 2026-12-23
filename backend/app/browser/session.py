"""Real Chromium investigation browser (Playwright).

* Isolated, ephemeral browser context per investigation (no cookies/storage persisted, downloads blocked).
* Every network request from the page is re-validated against the SSRF policy; private targets are aborted.
* Live view: Chrome DevTools `Page.startScreencast` frames are published to the investigation's frame channel.
* Recording: Playwright video recording saved against the investigation id.
* Inspection: real navigation, scrolling, rendered DOM extraction, lab performance timings, screenshots.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Browser, BrowserContext, Page, Playwright, Route, async_playwright

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.events import EventEmitter
from app.crawler.safe_http import UnsafeURLError, resolve_public
from app.models import BrowserArtifact

log = logging.getLogger("browser")

INSPECT_JS = r"""
() => {
  const vh = window.innerHeight;
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const ctaRe = /(contact|call|quote|consult|book|schedule|enquir|inquir|request|talk to|hire|get started|start|buy|order|subscribe|sign up|whatsapp|get in touch|free audit|free trial)/i;
  const clickables = [...document.querySelectorAll('a,button,input[type=submit],input[type=button]')].filter(vis);
  const ctas = clickables.map(el => { const r = el.getBoundingClientRect();
      return { text: (el.innerText || el.value || '').trim().replace(/\s+/g,' ').slice(0, 80),
               top: Math.round(r.top + window.scrollY), above_fold: (r.top + window.scrollY) < vh,
               href: el.getAttribute('href'), w: Math.round(r.width), h: Math.round(r.height) }; })
    .filter(c => c.text && ctaRe.test(c.text));
  const forms = [...document.querySelectorAll('form')].filter(vis).map(f => ({
      fields: [...f.querySelectorAll('input,select,textarea')].filter(i => !['hidden','submit','button'].includes((i.type||'').toLowerCase())).length,
      required: f.querySelectorAll('[required]').length,
      top: Math.round(f.getBoundingClientRect().top + window.scrollY) }));
  const telAbove = [...document.querySelectorAll('a[href^="tel:"]')].filter(vis).some(a => a.getBoundingClientRect().top + window.scrollY < vh);
  const h1 = [...document.querySelectorAll('h1')].filter(vis).map(h => h.innerText.trim().slice(0, 200));
  const heroText = (document.elementFromPoint(window.innerWidth/2, Math.min(vh/3, 300)) || document.body).closest('section,header,div')?.innerText?.trim().replace(/\s+/g,' ').slice(0, 600) || '';
  const smallTaps = clickables.filter(el => { const r = el.getBoundingClientRect(); return r.width < 24 || r.height < 24; }).length;
  const bodyFont = parseFloat(getComputedStyle(document.body).fontSize || '16');
  const nav = performance.getEntriesByType('navigation')[0];
  return {
    ctas: ctas.slice(0, 30), forms, h1, hero_text: heroText,
    tel_above_fold: telAbove, doc_height: document.documentElement.scrollHeight,
    viewport_width: window.innerWidth, viewport_height: vh,
    horizontal_overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
    small_tap_targets: smallTaps, clickable_count: clickables.length, body_font_px: bodyFont,
    rendered_words: (document.body.innerText || '').split(/\s+/).filter(Boolean).length,
    timing: nav ? { ttfb_ms: Math.round(nav.responseStart), dom_content_loaded_ms: Math.round(nav.domContentLoadedEventEnd),
                    load_ms: Math.round(nav.loadEventEnd), transfer_bytes: nav.transferSize } : null,
  };
}
"""

VITALS_JS = r"""
() => new Promise(resolve => {
  const out = { lcp_ms: null, cls: 0 };
  try {
    new PerformanceObserver(l => { const e = l.getEntries(); if (e.length) out.lcp_ms = Math.round(e[e.length-1].startTime); })
      .observe({ type: 'largest-contentful-paint', buffered: true });
    new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) out.cls += e.value; })
      .observe({ type: 'layout-shift', buffered: true });
  } catch (e) {}
  setTimeout(() => { out.cls = Math.round(out.cls * 1000) / 1000; resolve(out); }, 1200);
})
"""

HIGHLIGHT_JS = r"""
(sel) => {
  const els = [...document.querySelectorAll(sel)].slice(0, 12);
  els.forEach(el => { el.dataset.giPrevOutline = el.style.outline; el.style.outline = '2px solid #14b8a6'; el.style.outlineOffset = '2px'; });
  return els.length;
}
"""
UNHIGHLIGHT_JS = r"""
() => { document.querySelectorAll('[data-gi-prev-outline]').forEach(el => { el.style.outline = el.dataset.giPrevOutline || ''; delete el.dataset.giPrevOutline; }); }
"""


class InvestigationBrowser:
    def __init__(self, investigation_id: str, emitter: EventEmitter, agent_key: str = "crawler"):
        self.investigation_id = investigation_id
        self.emitter = emitter
        self.agent_key = agent_key
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page | None = None
        self._video_tmp = Path(tempfile.mkdtemp(prefix="gi-video-"))
        self._host_ok: dict[str, bool] = {}
        self._last_frame = 0.0
        self._current_url: str | None = None
        self._current_title: str | None = None
        self.blocked_requests: list[str] = []
        self.started = time.time()
        self.screenshot_count = 0

    async def _guard(self, route: Route) -> None:
        url = route.request.url
        scheme = url.split(":", 1)[0].lower()
        if scheme in ("data", "blob", "about"):
            await route.continue_()
            return
        if scheme not in ("http", "https"):
            await route.abort("blockedbyclient")
            return
        p = urlsplit(url)
        host = p.hostname or ""
        if host not in self._host_ok:
            try:
                await resolve_public(host, p.port or (443 if scheme == "https" else 80))
                self._host_ok[host] = True
            except UnsafeURLError:
                self._host_ok[host] = False
        if not self._host_ok[host]:
            self.blocked_requests.append(url[:200])
            await route.abort("blockedbyclient")
            return
        if route.request.resource_type in ("media",):
            await route.abort("blockedbyclient")  # keep recordings small; media is not needed for inspection
            return
        await route.continue_()

    async def start(self) -> None:
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=settings.browser_headless,
            args=["--disable-dev-shm-usage", "--no-first-run", "--disable-extensions", "--mute-audio",
                  "--disable-background-networking", "--disable-sync", "--disable-default-apps"],
        )
        ctx_kwargs: dict[str, Any] = dict(
            viewport={"width": 1280, "height": 800}, device_scale_factor=1,
            java_script_enabled=settings.browser_js_enabled, accept_downloads=False,
            service_workers="block", ignore_https_errors=False, locale="en-IN",
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/131.0 Safari/537.36 GrowthIntelligenceBrowser/1.0"),
        )
        if settings.browser_recording_enabled:
            ctx_kwargs.update(record_video_dir=str(self._video_tmp), record_video_size={"width": 1280, "height": 800})
        self._context = await self._browser.new_context(**ctx_kwargs)
        await self._context.route("**/*", self._guard)
        self.page = await self._context.new_page()
        self.page.set_default_navigation_timeout(settings.browser_nav_timeout_ms)
        cdp = await self._context.new_cdp_session(self.page)

        async def on_frame(params: dict) -> None:
            try:
                await cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
            except Exception:
                return
            now = time.time()
            if now - self._last_frame < 0.15:  # ~6-7 fps cap
                return
            self._last_frame = now
            await self.emitter.frame(params["data"], self._current_url, self._current_title)

        cdp.on("Page.screencastFrame", lambda p: asyncio.ensure_future(on_frame(p)))
        await cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": settings.browser_screencast_quality,
            "maxWidth": 1280, "maxHeight": 800, "everyNthFrame": 1,
        })
        await self.emitter.emit("browser.session_started", self.agent_key, viewport="1280x800",
                                js_enabled=settings.browser_js_enabled, recording=settings.browser_recording_enabled,
                                live_stream="cdp_screencast")

    async def _screenshot(self, step: str, full: bool = False) -> dict | None:
        assert self.page
        name = f"{self.investigation_id}-{self.screenshot_count:02d}.jpg"
        path = settings.screenshots_dir / name
        try:
            await self.page.screenshot(path=str(path), type="jpeg", quality=70, full_page=full,
                                       timeout=15000)
        except Exception as e:
            log.info("screenshot failed: %s", e)
            return None
        self.screenshot_count += 1
        async with SessionLocal() as db:
            art = BrowserArtifact(investigation_id=self.investigation_id, kind="screenshot", path=str(path),
                                  page_url=self._current_url, title=self._current_title, step=step,
                                  bytes=path.stat().st_size)
            db.add(art)
            await db.commit()
            await db.refresh(art)
        await self.emitter.emit("browser.screenshot_created", self.agent_key, artifact_id=art.id, step=step,
                                url=self._current_url, title=self._current_title)
        return {"artifact_id": art.id, "step": step}

    async def _scroll_through(self, max_steps: int = 8) -> None:
        """Scroll like a person: real pointer movement and wheel input. Many sites (e.g. WP Rocket "delay JS")
        keep scripts, lazy content and reveal animations dormant until genuine input events arrive, and
        programmatic window.scrollTo() does not count as input."""
        assert self.page
        vp = self.page.viewport_size or {"width": 1280, "height": 800}
        cx, cy = vp["width"] // 2, vp["height"] // 2
        try:
            await self.page.mouse.move(cx - 120, cy - 80, steps=4)
            await self.page.mouse.move(cx, cy, steps=4)
        except Exception:
            pass
        await asyncio.sleep(0.6)
        height = await self.page.evaluate("document.documentElement.scrollHeight")
        vh = vp["height"]
        steps = min(max_steps, max(1, int(height / vh)))
        delta = max(200, int(height / (steps + 1)))
        for _ in range(steps):
            await self.page.mouse.wheel(0, delta)
            await asyncio.sleep(0.55)
        await self.emitter.emit("browser.scrolled", self.agent_key, url=self._current_url, steps=steps,
                                document_height=height)
        await self.page.mouse.wheel(0, -(delta * steps + vh))
        await asyncio.sleep(0.4)
        await self.page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        await asyncio.sleep(0.3)

    async def inspect(self, url: str, step_label: str) -> dict[str, Any]:
        """Navigate to a URL, scroll it, extract rendered data and capture a screenshot."""
        assert self.page
        await self.emitter.emit("browser.navigation_started", self.agent_key, url=url, step=step_label)
        t = time.perf_counter()
        out: dict[str, Any] = {"url": url}
        try:
            resp = await self.page.goto(url, wait_until="domcontentloaded")
            try:
                await self.page.wait_for_load_state("load", timeout=12000)
            except Exception:
                out["load_timeout"] = True
            self._current_url = self.page.url
            self._current_title = await self.page.title()
            out.update(final_url=self.page.url, status=resp.status if resp else None, title=self._current_title,
                       nav_ms=int((time.perf_counter() - t) * 1000))
            await self.emitter.emit("browser.navigation_completed", self.agent_key, url=self.page.url,
                                    status=out["status"], title=self._current_title, elapsed_ms=out["nav_ms"])
        except Exception as e:
            out["error"] = str(e)[:300]
            await self.emitter.emit("browser.navigation_failed", self.agent_key, url=url, error=out["error"])
            return out
        try:
            vitals = await self.page.evaluate(VITALS_JS)
            out["lab_vitals"] = vitals
        except Exception:
            out["lab_vitals"] = None
        # Many sites animate content in on scroll; scroll first so the inspected DOM reflects what a visitor sees.
        await asyncio.sleep(1.0)
        await self._scroll_through()
        await asyncio.sleep(1.0)
        shot = await self._screenshot(f"{step_label}: above the fold")
        if shot:
            out["screenshot_id"] = shot["artifact_id"]
        try:
            n = await self.page.evaluate(HIGHLIGHT_JS, "h1, h2")
            await self.emitter.emit("browser.inspecting", self.agent_key, url=self.page.url, target="headings",
                                    elements=n)
            await asyncio.sleep(0.8)
            await self.page.evaluate(UNHIGHLIGHT_JS)
            data = await self.page.evaluate(INSPECT_JS)
            out["rendered"] = data
            cta_sel = "a[href^='tel:'], a[href*='wa.me'], form, button"
            n2 = await self.page.evaluate(HIGHLIGHT_JS, cta_sel)
            await self.emitter.emit("browser.inspecting", self.agent_key, url=self.page.url,
                                    target="calls-to-action and forms", elements=n2)
            await asyncio.sleep(0.8)
            await self.page.evaluate(UNHIGHLIGHT_JS)
        except Exception as e:
            out["inspect_error"] = str(e)[:200]
        await self.emitter.emit("browser.content_extracted", self.agent_key, url=self.page.url,
                                ctas=len((out.get("rendered") or {}).get("ctas", [])),
                                forms=len((out.get("rendered") or {}).get("forms", [])),
                                rendered_words=(out.get("rendered") or {}).get("rendered_words"))
        return out

    async def mobile_check(self, url: str) -> dict[str, Any]:
        assert self.page
        await self.page.set_viewport_size({"width": 390, "height": 844})
        await self.emitter.emit("browser.navigation_started", self.agent_key, url=url, step="Mobile viewport check (390×844)")
        out: dict[str, Any] = {"url": url, "viewport": "390x844"}
        try:
            await self.page.goto(url, wait_until="domcontentloaded")
            try:
                await self.page.wait_for_load_state("load", timeout=10000)
            except Exception:
                pass
            self._current_url = self.page.url
            self._current_title = await self.page.title()
            await self.emitter.emit("browser.navigation_completed", self.agent_key, url=self.page.url,
                                    title=self._current_title, step="mobile")
            await asyncio.sleep(1.0)
            await self._scroll_through(max_steps=6)
            await asyncio.sleep(0.8)
            out["rendered"] = await self.page.evaluate(INSPECT_JS)
            shot = await self._screenshot("Mobile: above the fold")
            if shot:
                out["screenshot_id"] = shot["artifact_id"]
        except Exception as e:
            out["error"] = str(e)[:300]
        finally:
            await self.page.set_viewport_size({"width": 1280, "height": 800})
        return out

    async def close(self) -> dict[str, Any] | None:
        info = None
        video = None
        try:
            if self.page:
                video = self.page.video
            if self._context:
                await self._context.close()
            if video:
                src = Path(await video.path())
                if src.exists():
                    size_mb = src.stat().st_size / 1_048_576
                    dest = settings.recordings_dir / f"{self.investigation_id}.webm"
                    if size_mb <= settings.browser_recording_max_mb:
                        shutil.move(str(src), dest)
                        duration = int((time.time() - self.started) * 1000)
                        async with SessionLocal() as db:
                            art = BrowserArtifact(investigation_id=self.investigation_id, kind="recording",
                                                  path=str(dest), step="Full investigation session",
                                                  bytes=dest.stat().st_size, duration_ms=duration)
                            db.add(art)
                            await db.commit()
                            await db.refresh(art)
                        info = {"artifact_id": art.id, "bytes": art.bytes, "duration_ms": duration}
                        await self.emitter.emit("browser.recording_saved", self.agent_key, **info)
                    else:
                        await self.emitter.emit("browser.recording_discarded", self.agent_key,
                                                reason=f"exceeded {settings.browser_recording_max_mb} MB limit")
        except Exception as e:
            log.warning("browser close error: %s", e)
        finally:
            if self._browser:
                await self._browser.close()
            if self._pw:
                await self._pw.stop()
            shutil.rmtree(self._video_tmp, ignore_errors=True)
            await self.emitter.emit("browser.session_closed", self.agent_key,
                                    blocked_requests=len(self.blocked_requests),
                                    screenshots=self.screenshot_count)
        return info


def jpeg_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()
