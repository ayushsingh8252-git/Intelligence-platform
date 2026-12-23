"""Bounded, SSRF-safe site crawler (robots.txt + sitemap aware)."""

from __future__ import annotations

import asyncio
import re
import secrets
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from app.core.config import settings
from app.crawler.parse import SKIP_EXT, canonical_host, parse_page, same_site
from app.crawler.safe_http import FetchError, FetchResult, SafeHttpClient, UnsafeURLError, normalize_url

AI_CRAWLERS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "Google-Extended", "PerplexityBot",
               "CCBot", "Applebot-Extended", "Bytespider", "Amazonbot", "meta-externalagent"]

OnPage = Callable[[dict[str, Any]], Awaitable[None]]

EXCLUDE_PATH = re.compile(
    r"(/feed/?$|/comments/feed|/wp-json|/xmlrpc\.php|/wp-admin|/wp-login|/cart/?$|/checkout|/my-account|"
    r"/page/\d+/?$|replytocom=|/trackback/?$|/amp/?$|\?s=|/embed/?$)",
    re.I,
)
LOW_VALUE_PATH = re.compile(r"(/tag/|/author/|/category/|/\d{4}/\d{2}/|/blog/.+|/news/.+|/portfolio/.+|/gallery)", re.I)
HIGH_VALUE_PATH = re.compile(r"(service|solution|about|contact|pricing|price|package|location|seo|marketing|"
                             r"development|design|product|faq|team|case-stud|testimonial|review|industr)", re.I)


def url_priority(url: str, depth: int, from_home: bool) -> int:
    path = urlsplit(url).path.lower()
    score = depth * 10 + path.count("/")
    if from_home:
        score -= 6
    if HIGH_VALUE_PATH.search(path):
        score -= 5
    if LOW_VALUE_PATH.search(path):
        score += 12
    return score


@dataclass
class CrawlResult:
    root_url: str
    final_root_url: str | None = None
    pages: list[dict[str, Any]] = field(default_factory=list)
    robots: dict[str, Any] = field(default_factory=dict)
    sitemap: dict[str, Any] = field(default_factory=dict)
    link_checks: list[dict[str, Any]] = field(default_factory=list)
    site_checks: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    discovered_not_crawled: int = 0
    known_urls: list[str] = field(default_factory=list)  # sitemap + discovered internal URLs (not persisted in full)


def robots_disallows_all(text: str) -> bool:
    """True when the group for `User-agent: *` contains `Disallow: /`. Linear line scan (no backtracking regex)."""
    agents: list[str] = []
    in_rules = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        field, value = (x.strip() for x in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if in_rules:  # a new group starts
                agents, in_rules = [], False
            agents.append(value)
        elif field in ("disallow", "allow"):
            in_rules = True
            if field == "disallow" and value == "/" and "*" in agents:
                return True
    return False


def strip_tracking(url: str) -> str:
    p = urlsplit(url)
    q = "&".join(x for x in p.query.split("&") if x and not re.match(r"(utm_|fbclid|gclid|mc_)", x))
    path = p.path or "/"
    return urlunsplit((p.scheme, p.netloc.lower(), path, q, ""))


class SiteCrawler:
    def __init__(self, root_url: str, max_pages: int, max_depth: int | None = None,
                 on_page: OnPage | None = None, on_log: Callable[[str, dict], Awaitable[None]] | None = None,
                 cancelled: Callable[[], Awaitable[bool]] | None = None):
        self.root_url = normalize_url(root_url)
        self.max_pages = max_pages
        self.max_depth = settings.crawl_max_depth if max_depth is None else max_depth
        self.on_page = on_page
        self.on_log = on_log
        self.cancelled = cancelled
        self.http = SafeHttpClient()
        self.robots: RobotFileParser | None = None
        self.root_host = urlsplit(self.root_url).hostname or ""

    async def _log(self, kind: str, **data: Any) -> None:
        if self.on_log:
            await self.on_log(kind, data)

    async def _fetch(self, url: str, method: str = "GET") -> FetchResult | None:
        try:
            return await self.http.fetch(url, method=method)
        except (FetchError, UnsafeURLError) as e:
            await self._log("fetch_error", url=url, error=str(e))
            return None

    async def _robots(self, base: str, result: CrawlResult) -> None:
        url = base + "/robots.txt"
        res = await self._fetch(url)
        info: dict[str, Any] = {"url": url, "exists": False}
        if res and res.status_code == 200 and "html" not in res.content_type:
            text = res.text[:200000]
            rp = RobotFileParser()
            rp.parse(text.splitlines())
            self.robots = rp
            sitemaps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)
            disallow_all = robots_disallows_all(text)
            ai_rules = {}
            for bot in AI_CRAWLERS:
                ai_rules[bot] = "allowed" if rp.can_fetch(bot, base + "/") else "blocked"
            info.update(exists=True, status=res.status_code, sitemaps=sitemaps[:10], disallow_all=disallow_all,
                        ai_crawlers=ai_rules, excerpt=text[:1500], bytes=len(res.content))
        elif res:
            info.update(status=res.status_code)
        result.robots = info

    async def _sitemaps(self, base: str, result: CrawlResult) -> list[str]:
        candidates = list(result.robots.get("sitemaps") or []) + [base + "/sitemap.xml", base + "/sitemap_index.xml",
                                                                  base + "/wp-sitemap.xml"]
        seen: set[str] = set()
        urls: list[str] = []
        found_locations: list[str] = []
        errors: list[str] = []
        queue = list(dict.fromkeys(candidates))
        fetched = 0
        while queue and fetched < 12 and len(urls) < 3000:
            sm = queue.pop(0)
            if sm in seen:
                continue
            seen.add(sm)
            res = await self._fetch(sm)
            fetched += 1
            if not res or res.status_code != 200:
                continue
            try:
                root = ET.fromstring(res.content.lstrip())
            except ET.ParseError:
                if "xml" in res.content_type:
                    errors.append(f"Unparseable sitemap XML at {sm}")
                continue
            found_locations.append(res.final_url)
            ns = re.match(r"\{.*\}", root.tag)
            nsp = ns.group(0) if ns else ""
            if root.tag.endswith("sitemapindex"):
                for loc in root.iter(f"{nsp}loc"):
                    if loc.text:
                        queue.append(loc.text.strip())
            else:
                for loc in root.iter(f"{nsp}loc"):
                    if loc.text:
                        urls.append(loc.text.strip())
        result.sitemap = {"locations": found_locations, "url_count": len(urls), "sample": urls[:25], "errors": errors}
        return urls

    async def _site_checks(self, result: CrawlResult) -> None:
        p = urlsplit(result.final_root_url or self.root_url)
        host = p.hostname or ""
        checks: dict[str, Any] = {"final_scheme": p.scheme}
        # HTTP -> HTTPS
        r = await self._fetch(f"http://{host}/", method="GET")
        if r:
            checks["http_to_https"] = {
                "status": r.status_code, "final_url": r.final_url,
                "redirects_to_https": r.final_url.startswith("https://"), "chain": r.redirect_chain,
            }
        # www vs non-www consistency
        alt = host[4:] if host.startswith("www.") else "www." + host
        r2 = await self._fetch(f"{p.scheme}://{alt}/")
        if r2:
            checks["host_variant"] = {
                "variant": alt, "status": r2.status_code, "final_url": r2.final_url,
                "consolidates": canonical_host(urlsplit(r2.final_url).hostname or "") == canonical_host(host)
                and (urlsplit(r2.final_url).hostname or "") == host,
            }
        # soft-404 behaviour
        probe = f"{p.scheme}://{host}/gi-probe-{secrets.token_hex(4)}-not-a-page"
        r3 = await self._fetch(probe)
        if r3:
            checks["not_found_handling"] = {"probe_url": probe, "status": r3.status_code}
        # llms.txt (emerging convention; presence is informational only)
        r4 = await self._fetch(f"{p.scheme}://{host}/llms.txt")
        checks["llms_txt"] = {"exists": bool(r4 and r4.status_code == 200 and "html" not in r4.content_type)}
        # security headers on homepage
        if result.pages:
            hdrs = result.pages[0].get("_headers", {})
            checks["security_headers"] = {
                h: hdrs.get(h) for h in ("strict-transport-security", "content-security-policy", "x-frame-options",
                                         "x-content-type-options", "referrer-policy", "server", "x-powered-by")
            }
        result.site_checks = checks

    def _allowed(self, url: str) -> bool:
        if self.robots is None:
            return True
        return self.robots.can_fetch(settings.crawl_user_agent.split("/")[0], url)

    async def run(self) -> CrawlResult:
        result = CrawlResult(root_url=self.root_url)
        try:
            home = await self._fetch(self.root_url)
            if home is None:
                result.errors.append("Homepage could not be fetched")
                return result
            result.final_root_url = home.final_url
            fp = urlsplit(home.final_url)
            base = f"{fp.scheme}://{fp.netloc}"
            self.root_host = fp.hostname or self.root_host
            await self._robots(base, result)
            sitemap_urls = await self._sitemaps(base, result)

            seen: set[str] = set()
            queue: asyncio.PriorityQueue[tuple[int, int, str, int, FetchResult | None]] = asyncio.PriorityQueue()
            counter = iter(range(10**9))
            start = strip_tracking(home.final_url)
            seen.add(start)
            await queue.put((-100, next(counter), start, 0, home))
            sitemap_pending = True

            def norm_host(u: str) -> str:
                p_ = urlsplit(u)
                return urlunsplit((p_.scheme, canonical_host(p_.netloc), p_.path or "/", p_.query, ""))
            seen_norm: set[str] = {norm_host(start)}
            all_internal: dict[str, set[str]] = {}
            sem = asyncio.Semaphore(settings.crawl_concurrency)
            lock = asyncio.Lock()

            async def process(url: str, depth: int, pre: FetchResult | None) -> None:
                async with sem:
                    if self.cancelled and await self.cancelled():
                        return
                    if len(result.pages) >= self.max_pages:
                        return
                    if not self._allowed(url) and depth > 0:
                        await self._log("robots_skip", url=url)
                        return
                    await self._log("fetch_started", url=url, depth=depth)
                    res = pre or await self._fetch(url)
                    page: dict[str, Any] = {"url": url, "depth": depth, "source": "crawler"}
                    if res is None:
                        page["error"] = "fetch failed"
                        page["status_code"] = None
                    else:
                        page.update(final_url=res.final_url, status_code=res.status_code, content_type=res.content_type,
                                    response_ms=res.elapsed_ms, bytes=len(res.content), redirect_chain=res.redirect_chain,
                                    _headers=res.headers, truncated=res.truncated)
                        if res.status_code == 200 and "html" in res.content_type:
                            parsed = await asyncio.to_thread(parse_page, res.final_url, res.text, res.headers)
                            page.update(parsed)
                            async with lock:
                                for link in parsed["links_internal"]:
                                    lu = strip_tracking(link["url"])
                                    all_internal.setdefault(lu, set()).add(url)
                                    if (depth + 1 <= self.max_depth and lu not in seen and norm_host(lu) not in seen_norm
                                            and not SKIP_EXT.search(urlsplit(lu).path) and not EXCLUDE_PATH.search(lu)):
                                        seen.add(lu)
                                        seen_norm.add(norm_host(lu))
                                        queue.put_nowait((url_priority(lu, depth + 1, depth == 0), next(counter), lu, depth + 1, None))
                    async with lock:
                        if len(result.pages) < self.max_pages:
                            result.pages.append(page)
                            if self.on_page:
                                await self.on_page(page)

            workers: list[asyncio.Task] = []
            while True:
                while not queue.empty() and len(result.pages) + len([w for w in workers if not w.done()]) < self.max_pages:
                    _, _, u, d, pre = queue.get_nowait()
                    workers.append(asyncio.create_task(process(u, d, pre)))
                    if d == 0:
                        # homepage first so its navigation links seed the priority queue, then sitemap URLs
                        await workers[-1]
                        if sitemap_pending:
                            sitemap_pending = False
                            for u in sitemap_urls:
                                if same_site(u, self.root_host) and not SKIP_EXT.search(urlsplit(u).path) and not EXCLUDE_PATH.search(u):
                                    su = strip_tracking(u)
                                    if su not in seen and norm_host(su) not in seen_norm:
                                        seen.add(su)
                                        seen_norm.add(norm_host(su))
                                        queue.put_nowait((url_priority(su, 1, False) + 4, next(counter), su, 1, None))
                pending = [w for w in workers if not w.done()]
                if not pending:
                    if queue.empty() or len(result.pages) >= self.max_pages:
                        break
                    continue
                await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            result.discovered_not_crawled = max(0, len(seen) - len(result.pages))
            result.known_urls = sorted({*seen, *sitemap_urls})[:5000]

            # broken-link checks on discovered but not-crawled internal URLs (bounded)
            crawled = {strip_tracking(p.get("url", "")) for p in result.pages}
            to_check = [u for u in all_internal if u not in crawled and not SKIP_EXT.search(urlsplit(u).path)
                        and not EXCLUDE_PATH.search(u)][:25]
            ext: dict[str, str] = {}
            for p in result.pages:
                for link in p.get("links_external", []):
                    ext.setdefault(link["url"], p["url"])
            ext_check = [u for u in ext if not re.search(r"(facebook|instagram|linkedin|twitter|x\.com|youtube|wa\.me|whatsapp|google\.com/maps)", u)][:20]

            async def check(u: str, internal_link: bool) -> None:
                async with sem:
                    r = await self._fetch(u, method="HEAD")
                    if r is not None and r.status_code in (405, 403, 501):
                        r = await self._fetch(u)
                    result.link_checks.append({
                        "url": u, "internal": internal_link,
                        "status": r.status_code if r else None,
                        "error": None if r else "unreachable",
                        "found_on": sorted(all_internal.get(u, set()))[:3] if internal_link else [ext.get(u)],
                    })
            await asyncio.gather(*(check(u, True) for u in to_check), *(check(u, False) for u in ext_check))
            await self._site_checks(result)
        finally:
            await self.http.aclose()
        return result
