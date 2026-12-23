"""Site Crawler & Browser agent: HTTP crawl and real-browser inspection run concurrently on the same investigation."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from sqlalchemy import update

from app.agents.base import AgentOutput, AgentReporter, SharedState
from app.browser.session import InvestigationBrowser
from app.core.config import settings
from app.core.db import SessionLocal
from app.crawler.crawler import SiteCrawler
from app.models import InvestigationPage

log = logging.getLogger("crawler_agent")
KEY = "crawler"
BROWSE_PRIORITY = re.compile(r"(contact|service|about|pricing|package|solution|seo|marketing)", re.I)

PAGE_COLUMNS = ("url", "final_url", "status_code", "depth", "content_type", "response_ms", "bytes", "title",
                "meta_description", "canonical", "robots_meta", "x_robots_tag", "lang", "viewport", "h1", "headings",
                "word_count", "links_internal", "links_external", "images_total", "images_missing_alt", "schema_types",
                "jsonld", "open_graph", "hreflang", "redirect_chain", "signals", "content_hash", "source", "error")


def page_row(inv_id: str, p: dict[str, Any]) -> InvestigationPage:
    vals = {k: p.get(k) for k in PAGE_COLUMNS if p.get(k) is not None}
    vals["text_excerpt"] = p.get("main_text") or None
    vals["url"] = p["url"][:2000]
    if "jsonld" in vals:
        vals["jsonld"] = vals["jsonld"][:6]
    return InvestigationPage(investigation_id=inv_id, **vals)


def page_from_row(row: InvestigationPage) -> dict[str, Any]:
    d = {k: getattr(row, k) for k in PAGE_COLUMNS}
    d["main_text"] = row.text_excerpt or ""
    d["text"] = row.text_excerpt or ""
    d["rendered"] = row.rendered or {}
    return d


async def run(r: AgentReporter, s: SharedState, cancelled) -> AgentOutput:
    inv = s.inv
    max_pages = {"quick": settings.crawl_max_pages_quick, "deep": settings.crawl_max_pages_deep}.get(
        inv.depth, settings.crawl_max_pages_standard)
    browse_queue: asyncio.Queue[str | None] = asyncio.Queue()
    queued_for_browser: set[str] = set()
    browser_max = 2 if inv.depth == "quick" else settings.browser_max_pages

    async def on_page(p: dict[str, Any]) -> None:
        async with SessionLocal() as db:
            db.add(page_row(inv.id, p))
            await db.commit()
        await r.emitter.emit("crawler.page_fetched", KEY, url=p["url"], status=p.get("status_code"), title=p.get("title"),
                             words=p.get("word_count"), depth=p.get("depth"), response_ms=p.get("response_ms"))
        if (p.get("status_code") == 200 and p.get("title") is not None and p.get("depth", 0) > 0
                and BROWSE_PRIORITY.search(p["url"]) and len(queued_for_browser) < browser_max - 1):
            queued_for_browser.add(p["url"])
            browse_queue.put_nowait(p["url"])

    async def on_log(kind: str, data: dict) -> None:
        if kind == "fetch_error":
            await r.emitter.emit("crawler.fetch_failed", KEY, **data)

    await r.status("working", f"Crawling up to {max_pages} pages from {inv.url} (robots.txt and sitemaps respected)")
    crawler = SiteCrawler(inv.url, max_pages=max_pages, on_page=on_page, on_log=on_log, cancelled=cancelled)

    async def do_crawl():
        async with r.tool("http_crawler", f"bounded crawl, {max_pages} pages max") as t:
            res = await crawler.run()
            t["summary"] = f"{len(res.pages)} pages crawled, {res.sitemap.get('url_count', 0)} sitemap URLs"
        await browse_queue.put(None)
        return res

    async def do_browse() -> dict[str, Any]:
        results: dict[str, Any] = {}
        if not settings.browser_enabled:
            s.mark("browser", "disabled", "Browser worker disabled by configuration")
            while await browse_queue.get() is not None:
                pass
            return results
        b = InvestigationBrowser(inv.id, r.emitter, KEY)
        try:
            async with r.tool("chromium_browser", "live navigation, screenshots and recording") as t:
                await b.start()
                s.mark("browser", "available", "Playwright Chromium with CDP screencast and video recording")
                results["home"] = await b.inspect(inv.url, "Homepage")
                visited = 1
                while True:
                    try:
                        url = await asyncio.wait_for(browse_queue.get(), timeout=180)
                    except asyncio.TimeoutError:
                        break
                    if url is None:
                        break
                    if visited >= browser_max or (cancelled and await cancelled()):
                        continue
                    results[url] = await b.inspect(url, "Key page")
                    visited += 1
                if inv.depth != "quick" and not (cancelled and await cancelled()):
                    results["mobile"] = await b.mobile_check(results["home"].get("final_url") or inv.url)
                t["summary"] = f"Inspected {visited} pages + mobile pass; {b.screenshot_count} screenshots"
        except Exception as e:
            log.exception("browser failed")
            s.mark("browser", "unavailable", f"Browser session failed: {str(e)[:200]}")
            await r.warn(f"Live browser unavailable ({str(e)[:120]}); continuing with HTTP crawl data.")
            while True:
                try:
                    if browse_queue.get_nowait() is None:
                        break
                except asyncio.QueueEmpty:
                    break
        finally:
            rec = await b.close()
            if rec:
                results["_recording"] = rec
        return results

    crawl_res, browse_res = await asyncio.gather(do_crawl(), do_browse())

    # merge rendered browser data into crawled pages
    async with SessionLocal() as db:
        for key, b in browse_res.items():
            if key.startswith("_") or key == "mobile" or not isinstance(b, dict):
                continue
            target = b.get("url")
            if not target:
                continue
            payload = {k: v for k, v in b.items() if k in ("rendered", "lab_vitals", "screenshot_id", "status", "title", "nav_ms")}
            await db.execute(update(InvestigationPage).where(InvestigationPage.investigation_id == inv.id,
                                                             InvestigationPage.url == target).values(rendered=payload))
        await db.commit()

    s.pages = crawl_res.pages
    s.known_urls = crawl_res.known_urls
    for p in s.pages:
        p.pop("_headers", None)
    s.browser = browse_res
    s.crawl = {"final_root_url": crawl_res.final_root_url, "robots": crawl_res.robots, "sitemap": crawl_res.sitemap,
               "link_checks": crawl_res.link_checks, "site_checks": crawl_res.site_checks, "errors": crawl_res.errors,
               "discovered_not_crawled": crawl_res.discovered_not_crawled}
    html_n = len(s.html_pages())
    return AgentOutput(
        summary=f"Crawled {len(s.pages)} URLs ({html_n} HTML), browser inspected {len([k for k in browse_res if not k.startswith('_')])} views.",
        data={**s.crawl, "browser": browse_res},
        pages_checked=len(s.pages),
    )
