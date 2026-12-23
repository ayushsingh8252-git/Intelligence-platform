"""Technical SEO agent: deterministic checks only (no LLM). Every finding is a verified check with evidence."""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from urllib.parse import urlsplit

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.integrations.pagespeed import ProviderUnavailable, run_pagespeed

KEY = "technical"
EXEMPT_THIN = re.compile(r"(contact|gallery|career|login|cart|thank|privacy|terms|sitemap)", re.I)


def _is_indexable(p: dict) -> bool:
    rm = (p.get("robots_meta") or "").lower() + " " + (p.get("x_robots_tag") or "").lower()
    return "noindex" not in rm


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    tasks: list[asyncio.Task] = []
    try:
        return await _run(r, s, tasks)
    finally:  # never leave a PageSpeed request running after a timeout / retry
        for t in tasks:
            if not t.done():
                t.cancel()


async def _run(r: AgentReporter, s: SharedState, tasks: list[asyncio.Task]) -> AgentOutput:
    pages = s.pages
    html = s.html_pages()
    root = s.crawl.get("final_root_url") or s.inv.url
    await r.status("working", f"Running deterministic checks across {len(pages)} crawled URLs")

    # PageSpeed Insights is the slow step (a remote Lighthouse run): start it now, check everything else meanwhile.
    async def pagespeed() -> dict | None:
        async with r.tool("pagespeed_insights", f"mobile performance for {root}") as t:
            try:
                data = await run_pagespeed(root, "mobile")
                t["summary"] = f"Performance score {data['performance_score']}/100"
                s.mark("pagespeed", "available", "Google PageSpeed Insights API")
                return data
            except (ProviderUnavailable, Exception) as e:
                t["summary"] = f"Unavailable: {str(e)[:120]}"
                s.mark("pagespeed", "unavailable", str(e)[:200])
                await r.warn(f"PageSpeed Insights unavailable: {str(e)[:150]}")
                return None

    psi_task = asyncio.create_task(pagespeed())
    tasks.append(psi_task)

    # ---------- site-level
    async with r.tool("robots_parser", "robots.txt and AI crawler directives") as t:
        robots = s.crawl.get("robots", {})
        t["summary"] = "robots.txt found" if robots.get("exists") else "robots.txt missing"
    if not robots.get("exists"):
        await r.finding(FindingDraft(
            check_id="robots_missing", category="technical_seo", title="robots.txt not found",
            description="No robots.txt file was returned at the site root.", severity="low", confidence=0.95,
            affected_url=robots.get("url"), evidence={"type": "http_check", "description": f"GET {robots.get('url')} returned {robots.get('status')}", "source_url": robots.get("url")},
            business_impact="Crawlers fall back to defaults and cannot discover sitemap locations from robots.txt.",
            recommended_action="Publish a robots.txt that references the XML sitemap.", effort="low"))
    elif robots.get("disallow_all"):
        await r.finding(FindingDraft(
            check_id="robots_disallow_all", category="technical_seo", title="robots.txt blocks all crawlers",
            description="A 'Disallow: /' rule applies to all user-agents.", severity="critical", confidence=0.9,
            affected_url=robots.get("url"), evidence={"type": "robots_txt", "description": "Disallow: / under User-agent: *", "snippet": (robots.get("excerpt") or "")[:500], "source_url": robots.get("url")},
            business_impact="Search engines may stop crawling the entire site.",
            recommended_action="Remove the blanket disallow rule unless the site is intentionally private.", effort="low"))
    elif not robots.get("sitemaps"):
        await r.finding(FindingDraft(
            check_id="robots_no_sitemap", category="technical_seo", title="robots.txt does not reference a sitemap",
            severity="low", confidence=0.95, affected_url=robots.get("url"),
            evidence={"type": "robots_txt", "description": "No 'Sitemap:' directive found.", "snippet": (robots.get("excerpt") or "")[:400], "source_url": robots.get("url")},
            business_impact="Minor: makes sitemap discovery depend on other mechanisms.",
            recommended_action="Add a 'Sitemap: https://…/sitemap.xml' line to robots.txt.", effort="low"))

    async with r.tool("sitemap_parser", "XML sitemaps") as t:
        sm = s.crawl.get("sitemap", {})
        t["summary"] = f"{sm.get('url_count', 0)} URLs in {len(sm.get('locations', []))} sitemap files"
    if not sm.get("locations"):
        await r.finding(FindingDraft(
            check_id="sitemap_missing", category="technical_seo", title="No XML sitemap found",
            description="Checked robots.txt directives, /sitemap.xml, /sitemap_index.xml and /wp-sitemap.xml.",
            severity="medium", confidence=0.85, affected_url=root,
            evidence={"type": "http_check", "description": "No parseable sitemap at standard locations."},
            business_impact="New and deep pages may be discovered more slowly.",
            recommended_action="Generate an XML sitemap and submit it in Google Search Console.", effort="low"))
    for err in sm.get("errors", []):
        await r.finding(FindingDraft(check_id="sitemap_invalid", category="technical_seo", title="Sitemap XML could not be parsed",
                                     severity="medium", confidence=0.9, description=err,
                                     evidence={"type": "xml_parse", "description": err},
                                     business_impact="Search engines may ignore an invalid sitemap.",
                                     recommended_action="Validate and regenerate the sitemap.", effort="low"))
    if sm.get("locations") and len([x for x in sm.get("locations", []) if "sitemap" in x]) > 1:
        roots = [x for x in sm["locations"] if x.rstrip("/").endswith(("sitemap.xml", "sitemap_index.xml", "wp-sitemap.xml"))]
        if len(roots) > 1:
            await r.finding(FindingDraft(
                check_id="sitemap_multiple_roots", category="technical_seo", kind="issue",
                title="Multiple competing sitemap indexes are published", severity="low", confidence=0.85,
                description="More than one root sitemap responded, which often means two plugins generate sitemaps.",
                affected_urls=roots, affected_url=roots[0],
                evidence={"type": "http_check", "description": "Each URL returned a valid sitemap XML document.", "data": {"sitemaps": roots}},
                business_impact="Duplicate or conflicting sitemaps can send mixed signals about which URLs matter.",
                recommended_action="Keep one sitemap generator and reference only its index in robots.txt.", effort="low"))

    sc = s.crawl.get("site_checks", {})
    h2s = sc.get("http_to_https") or {}
    if h2s and not h2s.get("redirects_to_https"):
        await r.finding(FindingDraft(
            check_id="no_https_redirect", category="technical_seo", title="HTTP does not redirect to HTTPS",
            severity="high", confidence=0.95, affected_url=f"http://{urlsplit(root).hostname}/",
            evidence={"type": "redirect_check", "description": f"Final URL: {h2s.get('final_url')}", "data": h2s},
            business_impact="Visitors and crawlers may land on an insecure version of the site.",
            recommended_action="Force a single 301 redirect from HTTP to HTTPS.", effort="low"))
    elif h2s and len(h2s.get("chain") or []) > 1:
        await r.finding(FindingDraft(
            check_id="https_redirect_chain", category="technical_seo", title="HTTP→HTTPS uses a redirect chain",
            severity="low", confidence=0.95, affected_url=f"http://{urlsplit(root).hostname}/",
            evidence={"type": "redirect_check", "description": f"{len(h2s['chain'])} hops before the final URL.", "data": h2s},
            business_impact="Each hop adds latency and dilutes crawl efficiency.",
            recommended_action="Redirect HTTP straight to the canonical HTTPS host in one hop.", effort="low"))
    hv = sc.get("host_variant") or {}
    if hv and hv.get("status") == 200 and not hv.get("consolidates"):
        await r.finding(FindingDraft(
            check_id="host_not_consolidated", category="technical_seo", title="www and non-www versions both resolve separately",
            severity="medium", confidence=0.9, affected_url=hv.get("final_url"),
            evidence={"type": "redirect_check", "description": f"{hv.get('variant')} served {hv.get('final_url')} without redirecting to the primary host.", "data": hv},
            business_impact="Duplicate hosts can split signals between two versions of every page.",
            recommended_action="301-redirect the alternate host to the primary host.", effort="low"))
    nf = sc.get("not_found_handling") or {}
    if nf and nf.get("status") == 200:
        await r.finding(FindingDraft(
            check_id="soft_404", category="technical_seo", title="Missing pages return HTTP 200 (soft 404)",
            severity="medium", confidence=0.9, affected_url=nf.get("probe_url"),
            evidence={"type": "http_check", "description": "A random non-existent URL returned 200.", "data": nf},
            business_impact="Search engines may index empty or error pages.",
            recommended_action="Return HTTP 404/410 for URLs that do not exist.", effort="low"))
    sec = sc.get("security_headers") or {}
    if sec and not sec.get("strict-transport-security") and root.startswith("https"):
        await r.finding(FindingDraft(
            check_id="no_hsts", category="security", title="HSTS header not set", severity="low", confidence=0.95,
            affected_url=root, evidence={"type": "http_header", "description": "No Strict-Transport-Security header on the homepage response.", "data": sec},
            business_impact="Browsers can still attempt insecure first connections.",
            recommended_action="Add 'Strict-Transport-Security: max-age=31536000; includeSubDomains'.", effort="low"))
    if sec and sec.get("x-powered-by"):
        await r.finding(FindingDraft(
            check_id="x_powered_by", category="security", title="Server discloses its software version",
            severity="low", confidence=0.95, affected_url=root,
            evidence={"type": "http_header", "description": f"X-Powered-By: {sec.get('x-powered-by')}", "data": {"x-powered-by": sec.get("x-powered-by")}},
            business_impact="Version disclosure helps attackers target known vulnerabilities.",
            recommended_action="Remove the X-Powered-By header at the server or PHP level.", effort="low"))

    # ---------- page-level
    async with r.tool("html_parser", f"{len(html)} HTML pages") as t:
        t["summary"] = f"Parsed metadata, headings, links and structured data on {len(html)} pages"

    errors = [p for p in pages if p.get("status_code") and p["status_code"] >= 400]
    for p in errors[:10]:
        await r.finding(FindingDraft(
            check_id="page_error_status", category="technical_seo",
            title=f"Crawled URL returns HTTP {p['status_code']}", severity="high" if p["status_code"] >= 500 else "medium",
            confidence=0.95, affected_url=p["url"],
            evidence={"type": "http_status", "description": f"GET returned {p['status_code']}", "source_url": p["url"]},
            business_impact="Linked URLs that fail waste crawl budget and frustrate visitors.",
            recommended_action="Fix the page, or update internal links / redirect to a relevant page.", effort="low"))

    titles: dict[str, list[str]] = defaultdict(list)
    descs: dict[str, list[str]] = defaultdict(list)
    no_title, long_title, short_title, no_desc, long_desc, no_h1, multi_h1, no_canon, canon_other = [], [], [], [], [], [], [], [], []
    noindex, no_viewport, no_lang, mixed, skip_levels, no_og, slow, heavy, ugly_urls, jsonld_err = [], [], [], [], [], [], [], [], [], []
    alt_missing_total = 0
    alt_unique: set[str] = set()
    alt_pages = []
    for p in html:
        u = p["url"]
        t = (p.get("title") or "").strip()
        if not t:
            no_title.append(u)
        else:
            titles[t.lower()].append(u)
            if len(t) > 65:
                long_title.append((u, t))
            elif len(t) < 20:
                short_title.append((u, t))
        d = (p.get("meta_description") or "").strip()
        if not d:
            no_desc.append(u)
        else:
            descs[d.lower()].append(u)
            if len(d) > 165:
                long_desc.append((u, len(d)))
        h1 = p.get("h1") or []
        if not h1:
            no_h1.append(u)
        elif len(h1) > 1:
            multi_h1.append((u, h1))
        c = p.get("canonical")
        if not c:
            no_canon.append(u)
        else:
            fu = (p.get("final_url") or u).rstrip("/").lower()
            if c.rstrip("/").lower() != fu:
                canon_other.append((u, c))
        if not _is_indexable(p):
            noindex.append((u, p.get("robots_meta") or p.get("x_robots_tag")))
        if not p.get("viewport"):
            no_viewport.append(u)
        if not p.get("lang"):
            no_lang.append(u)
        if (p.get("signals") or {}).get("mixed_content"):
            mixed.append((u, p["signals"]["mixed_content"][:5]))
        levels = [h["level"] for h in p.get("headings") or []]
        for a, b in zip(levels, levels[1:]):
            if b - a > 1:
                skip_levels.append((u, f"h{a} → h{b}"))
                break
        if not (p.get("open_graph") or {}).get("og:title"):
            no_og.append(u)
        if (p.get("response_ms") or 0) > 2000:
            slow.append((u, p["response_ms"]))
        if (p.get("bytes") or 0) > 1_500_000:
            heavy.append((u, p["bytes"]))
        path = urlsplit(u).path
        if re.search(r"[A-Z_]", path) or len(u) > 115:
            ugly_urls.append(u)
        if (p.get("signals") or {}).get("jsonld_parse_errors"):
            jsonld_err.append(u)
        miss = p.get("images_missing_alt") or []
        n_miss = (p.get("signals") or {}).get("images_missing_alt_count", len(miss))
        if n_miss:
            alt_missing_total += n_miss
            alt_unique.update(miss)
            alt_pages.append((u, n_miss, p.get("images_total", 0), miss[:3]))

    def ev(desc: str, urls: list, data: dict | None = None, etype: str = "html_check") -> dict:
        return {"type": etype, "description": desc, "source_url": urls[0] if urls else None, "data": data or {}}

    if no_title:
        await r.finding(FindingDraft(check_id="title_missing", category="onpage_seo", title=f"Missing <title> on {len(no_title)} page(s)",
            severity="high", confidence=0.98, affected_url=no_title[0], affected_urls=no_title,
            evidence=ev("No <title> element found in the HTML.", no_title), business_impact="Pages without titles rank and click poorly.",
            recommended_action="Write a unique, descriptive title for every page.", effort="low"))
    dup_t = {t: us for t, us in titles.items() if len(us) > 1}
    for t, us in list(dup_t.items())[:5]:
        await r.finding(FindingDraft(check_id="title_duplicate", category="onpage_seo", title=f"Duplicate title used on {len(us)} pages",
            severity="medium", confidence=0.98, affected_url=us[0], affected_urls=us,
            evidence=ev(f"Identical title: “{t[:120]}”", us, {"title": t}), business_impact="Search engines struggle to tell which page should rank for a query.",
            recommended_action="Give each page a title that reflects its specific topic.", effort="low"))
    if long_title:
        await r.finding(FindingDraft(check_id="title_long", category="onpage_seo", title=f"{len(long_title)} title(s) longer than ~65 characters",
            severity="low", confidence=0.9, affected_url=long_title[0][0], affected_urls=[u for u, _ in long_title],
            evidence=ev("Titles over ~65 characters are frequently truncated in results.", [long_title[0][0]], {"examples": [{"url": u, "title": t, "length": len(t)} for u, t in long_title[:5]]}),
            business_impact="Truncated titles can hide the value proposition in search results.",
            recommended_action="Front-load the main keyword and brand; trim to roughly 50–60 characters.", effort="low"))
    if no_desc:
        await r.finding(FindingDraft(check_id="meta_description_missing", category="onpage_seo", title=f"Missing meta description on {len(no_desc)} page(s)",
            severity="medium", confidence=0.98, affected_url=no_desc[0], affected_urls=no_desc,
            evidence=ev("No <meta name='description'> tag was found.", no_desc), business_impact="Search snippets may be less descriptive and less clickable.",
            recommended_action="Write a unique, relevant meta description (about 140–160 characters).", effort="low"))
    dup_d = {d: us for d, us in descs.items() if len(us) > 1}
    for d, us in list(dup_d.items())[:3]:
        await r.finding(FindingDraft(check_id="meta_description_duplicate", category="onpage_seo", title=f"Duplicate meta description on {len(us)} pages",
            severity="low", confidence=0.98, affected_url=us[0], affected_urls=us,
            evidence=ev(f"Identical description: “{d[:140]}”", us), business_impact="Duplicate snippets make pages look interchangeable.",
            recommended_action="Write page-specific descriptions.", effort="low"))
    if long_desc:
        await r.finding(FindingDraft(check_id="meta_description_long", category="onpage_seo", title=f"{len(long_desc)} meta description(s) exceed ~165 characters",
            severity="info", confidence=0.85, affected_url=long_desc[0][0], affected_urls=[u for u, _ in long_desc],
            evidence=ev("Long descriptions are usually truncated.", [long_desc[0][0]], {"examples": [{"url": u, "length": n} for u, n in long_desc[:5]]}),
            business_impact="The end of the message may not be shown.", recommended_action="Keep descriptions concise.", effort="low"))
    if no_h1:
        await r.finding(FindingDraft(check_id="h1_missing", category="onpage_seo", title=f"No H1 heading on {len(no_h1)} page(s)",
            severity="medium", confidence=0.95, affected_url=no_h1[0], affected_urls=no_h1,
            evidence=ev("No <h1> element in the server-rendered HTML.", no_h1), business_impact="The primary topic of the page is less explicit to crawlers and readers.",
            recommended_action="Add one descriptive H1 per page.", effort="low"))
    if multi_h1:
        await r.finding(FindingDraft(check_id="h1_multiple", category="onpage_seo", title=f"Multiple H1 headings on {len(multi_h1)} page(s)",
            severity="low", confidence=0.95, affected_url=multi_h1[0][0], affected_urls=[u for u, _ in multi_h1],
            evidence=ev("More than one <h1> element was found.", [multi_h1[0][0]], {"examples": [{"url": u, "h1": h} for u, h in multi_h1[:5]]}),
            business_impact="Competing H1s dilute the main topic signal.", recommended_action="Keep a single H1 and demote the others to H2.", effort="low"))
    if skip_levels:
        await r.finding(FindingDraft(check_id="heading_skip", category="onpage_seo", title=f"Heading levels skip on {len(skip_levels)} page(s)",
            severity="info", confidence=0.9, affected_url=skip_levels[0][0], affected_urls=[u for u, _ in skip_levels],
            evidence=ev("Heading hierarchy jumps more than one level.", [skip_levels[0][0]], {"examples": [{"url": u, "jump": j} for u, j in skip_levels[:5]]}),
            business_impact="Weaker document outline for assistive tech and answer extraction.", recommended_action="Use sequential heading levels.", effort="low"))
    if no_canon:
        await r.finding(FindingDraft(check_id="canonical_missing", category="technical_seo", title=f"No canonical tag on {len(no_canon)} page(s)",
            severity="low", confidence=0.95, affected_url=no_canon[0], affected_urls=no_canon,
            evidence=ev("No <link rel='canonical'> found.", no_canon), business_impact="Duplicate URL variants (parameters, trailing slashes) can compete.",
            recommended_action="Add a self-referencing canonical to every indexable page.", effort="low"))
    if canon_other:
        await r.finding(FindingDraft(check_id="canonical_mismatch", category="technical_seo", title=f"Canonical points to a different URL on {len(canon_other)} page(s)",
            severity="medium", confidence=0.85, affected_url=canon_other[0][0], affected_urls=[u for u, _ in canon_other],
            evidence=ev("The canonical URL differs from the fetched URL.", [canon_other[0][0]], {"examples": [{"url": u, "canonical": c} for u, c in canon_other[:8]]}),
            business_impact="If unintentional, these pages ask search engines to index a different URL instead.",
            recommended_action="Confirm each non-self canonical is intentional; otherwise make it self-referencing.", effort="low"))
    if noindex:
        await r.finding(FindingDraft(check_id="noindex", category="technical_seo", title=f"{len(noindex)} crawled page(s) carry a noindex directive",
            severity="high" if any(urlsplit(u).path in ("", "/") for u, _ in noindex) else "medium", confidence=0.95,
            affected_url=noindex[0][0], affected_urls=[u for u, _ in noindex],
            evidence=ev("robots meta / X-Robots-Tag contains 'noindex'.", [noindex[0][0]], {"examples": [{"url": u, "directive": d} for u, d in noindex[:8]]}),
            business_impact="These pages ask not to be indexed. This audit does not determine actual index status (needs Search Console).",
            recommended_action="Remove noindex from pages that should appear in search.", effort="low"))
    if no_viewport:
        await r.finding(FindingDraft(check_id="viewport_missing", category="technical_seo", title=f"Missing mobile viewport tag on {len(no_viewport)} page(s)",
            severity="high", confidence=0.95, affected_url=no_viewport[0], affected_urls=no_viewport,
            evidence=ev("No <meta name='viewport'> tag.", no_viewport), business_impact="Pages may render as desktop layouts on phones.",
            recommended_action="Add <meta name='viewport' content='width=device-width, initial-scale=1'>.", effort="low"))
    if no_lang:
        await r.finding(FindingDraft(check_id="lang_missing", category="technical_seo", title=f"Missing html lang attribute on {len(no_lang)} page(s)",
            severity="info", confidence=0.95, affected_url=no_lang[0], affected_urls=no_lang,
            evidence=ev("<html> has no lang attribute.", no_lang), business_impact="Language is less explicit to browsers and assistive technology.",
            recommended_action="Set <html lang='en'> (or the correct language).", effort="low"))
    if mixed:
        await r.finding(FindingDraft(check_id="mixed_content", category="security", title=f"Mixed (HTTP) resources on {len(mixed)} HTTPS page(s)",
            severity="medium", confidence=0.9, affected_url=mixed[0][0], affected_urls=[u for u, _ in mixed],
            evidence=ev("HTTPS pages reference http:// resources.", [mixed[0][0]], {"examples": [{"url": u, "resources": r_} for u, r_ in mixed[:5]]}),
            business_impact="Browsers may block these resources or show security warnings.", recommended_action="Serve every resource over HTTPS.", effort="low"))
    if alt_pages:
        await r.finding(FindingDraft(check_id="img_alt_missing", category="onpage_seo", title=f"{len(alt_unique)} distinct images without alt text across {len(alt_pages)} page(s)",
            severity="low", confidence=0.95, affected_url=alt_pages[0][0], affected_urls=[u for u, *_ in alt_pages],
            evidence=ev(f"<img> elements with empty or missing alt attributes: {len(alt_unique)} distinct image sources, "
                        f"{alt_missing_total} placements counting images repeated in shared headers/footers.", [alt_pages[0][0]],
                        {"distinct_images": len(alt_unique), "placements": alt_missing_total, "pages": [{"url": u, "missing": m, "total": tot, "examples": ex} for u, m, tot, ex in alt_pages[:8]]}),
            business_impact="Weaker image search relevance and accessibility.", recommended_action="Add descriptive alt text to meaningful images.", effort="low"))
    if no_og:
        await r.finding(FindingDraft(check_id="og_missing", category="onpage_seo", title=f"Open Graph tags missing on {len(no_og)} page(s)",
            severity="info", confidence=0.95, affected_url=no_og[0], affected_urls=no_og,
            evidence=ev("No og:title meta property.", no_og), business_impact="Shared links render without a controlled preview.",
            recommended_action="Add og:title, og:description and og:image.", effort="low"))
    if slow:
        await r.finding(FindingDraft(check_id="slow_html_response", category="performance", title=f"Slow HTML responses on {len(slow)} page(s)",
            severity="medium", confidence=0.7, affected_url=slow[0][0], affected_urls=[u for u, _ in slow],
            evidence=ev("Server response time above 2 s measured by the investigation crawler (single location, single sample).", [slow[0][0]], {"samples": [{"url": u, "ms": ms} for u, ms in slow[:8]]}, "crawler_measurement"),
            business_impact="Slow server responses delay every page view.", recommended_action="Review hosting, caching and server-side rendering time.", effort="medium"))
    if heavy:
        await r.finding(FindingDraft(check_id="heavy_html", category="performance", title=f"Very large HTML documents on {len(heavy)} page(s)",
            severity="low", confidence=0.9, affected_url=heavy[0][0], affected_urls=[u for u, _ in heavy],
            evidence=ev("HTML payload above 1.5 MB.", [heavy[0][0]], {"samples": [{"url": u, "bytes": b} for u, b in heavy[:5]]}),
            business_impact="Large documents are slower to download and parse on mobile.", recommended_action="Remove inline bloat and unused markup.", effort="medium"))
    if jsonld_err:
        await r.finding(FindingDraft(check_id="jsonld_invalid", category="technical_seo", title=f"Invalid JSON-LD on {len(jsonld_err)} page(s)",
            severity="medium", confidence=0.95, affected_url=jsonld_err[0], affected_urls=jsonld_err,
            evidence=ev("A <script type='application/ld+json'> block could not be parsed as JSON.", jsonld_err),
            business_impact="Search engines ignore structured data they cannot parse.", recommended_action="Fix the JSON syntax and validate with the Rich Results Test.", effort="low"))
    if ugly_urls:
        await r.finding(FindingDraft(check_id="url_structure", category="technical_seo", title=f"{len(ugly_urls)} URL(s) use uppercase, underscores or excessive length",
            severity="info", confidence=0.9, affected_url=ugly_urls[0], affected_urls=ugly_urls,
            evidence=ev("Path contains uppercase/underscore characters or URL length exceeds 115 characters.", ugly_urls),
            business_impact="Minor readability and duplicate-URL risk.", recommended_action="Prefer short, lowercase, hyphenated URLs for new pages.", effort="low"))

    # redirecting URLs reached via internal links / the sitemap (e.g. non-www -> www)
    final_host = (urlsplit(root).hostname or "").lower()
    redirected = [p for p in pages if p.get("redirect_chain") and p.get("depth", 0) > 0]
    if redirected:
        host_mismatch = [p for p in redirected if (urlsplit(p["url"]).hostname or "").lower() != final_host]
        sm_sample = s.crawl.get("sitemap", {}).get("sample") or []
        sm_off_host = [u for u in sm_sample if (urlsplit(u).hostname or "").lower() != final_host]
        await r.finding(FindingDraft(check_id="internal_urls_redirect", category="technical_seo",
            title=f"{len(redirected)} crawled internal URL(s) redirect before resolving" + (" (non-canonical host)" if host_mismatch else ""),
            severity="medium" if len(redirected) > 3 else "low", confidence=0.95, affected_url=redirected[0]["url"],
            affected_urls=[p["url"] for p in redirected][:30],
            evidence={"type": "redirect_check", "description": f"URLs discovered via links/sitemap returned 3xx before the final page. Canonical host is {final_host}.",
                      "data": {"examples": [{"url": p["url"], "chain": p["redirect_chain"], "final": p.get("final_url")} for p in redirected[:6]],
                               "sitemap_urls_on_other_host": len(sm_off_host), "sitemap_sample_size": len(sm_sample)}},
            business_impact="Every redirect hop wastes crawl budget and slows users; sitemap URLs should be final, canonical URLs.",
            recommended_action=f"Update internal links and sitemap entries to point directly at https://{final_host}/… URLs.", effort="low"))

    # duplicate content
    by_hash: dict[str, list[str]] = defaultdict(list)
    for p in html:
        if p.get("content_hash") and (p.get("word_count") or 0) > 50:
            by_hash[p["content_hash"]].append(p["url"])
    for h, us in by_hash.items():
        if len(us) > 1:
            await r.finding(FindingDraft(check_id="duplicate_content", category="technical_seo", title=f"{len(us)} URLs serve identical main content",
                severity="medium", confidence=0.9, affected_url=us[0], affected_urls=us,
                evidence=ev("SHA-256 of the extracted main content is identical.", us, {"hash": h[:16]}),
                business_impact="Duplicate pages compete with each other.", recommended_action="Consolidate with redirects or canonical tags.", effort="low"))

    # links
    async with r.tool("link_checker", "internal & external link status") as t:
        lc = s.crawl.get("link_checks", [])
        broken_int = [l for l in lc if l["internal"] and (l["status"] is None or l["status"] in (404, 410) or (l["status"] or 0) >= 500)]
        broken_ext = [l for l in lc if not l["internal"] and l["status"] in (404, 410)]
        blocked_ext = [l for l in lc if not l["internal"] and l["status"] in (401, 403, 429, 999)]
        t["summary"] = f"Checked {len(lc)} links: {len(broken_int)} broken internal, {len(broken_ext)} broken external, {len(blocked_ext)} inconclusive"
    if broken_int:
        await r.finding(FindingDraft(check_id="broken_internal_links", category="technical_seo", title=f"{len(broken_int)} broken internal link target(s)",
            severity="high", confidence=0.9, affected_url=(broken_int[0]["found_on"] or [None])[0], affected_urls=[l["url"] for l in broken_int],
            evidence={"type": "link_check", "description": "Internal link targets returned 404/410/5xx or were unreachable.", "data": {"links": broken_int[:15]}},
            business_impact="Broken links waste crawl budget and lose visitors mid-journey.", recommended_action="Fix or redirect the targets and update the linking pages.", effort="low"))
    if broken_ext:
        await r.finding(FindingDraft(check_id="broken_external_links", category="technical_seo", title=f"{len(broken_ext)} broken outbound link(s)",
            severity="low", confidence=0.9, affected_url=(broken_ext[0]["found_on"] or [None])[0], affected_urls=[l["url"] for l in broken_ext],
            evidence={"type": "link_check", "description": "External link targets returned 404/410.", "data": {"links": broken_ext[:15]}},
            business_impact="Outdated references reduce trust.", recommended_action="Update or remove dead outbound links.", effort="low"))

    # tel: link hygiene (seen in the wild: malformed international prefixes)
    bad_tel = sorted({t for p in html for t in (p.get("signals") or {}).get("tel_links", []) if t.startswith("+00") or len(re.sub(r"\D", "", t)) < 8})
    if bad_tel:
        pages_with = [p["url"] for p in html if set((p.get("signals") or {}).get("tel_links", [])) & set(bad_tel)]
        await r.finding(FindingDraft(check_id="malformed_tel_link", category="conversion", title="Malformed click-to-call link(s)",
            severity="medium", confidence=0.9, affected_url=pages_with[0] if pages_with else None, affected_urls=pages_with[:10],
            evidence={"type": "html_check", "description": "tel: links with an invalid international prefix or too few digits.", "data": {"tel_links": bad_tel}},
            business_impact="Tapping the number on a phone may fail to dial, losing an enquiry.",
            recommended_action="Use E.164 format, e.g. tel:+15032779827 (no '00' after '+').", effort="low"))

    # ---------- performance: PSI (provider) with honest fallback to browser lab metrics
    psi_data = await psi_task
    if psi_data:
        lab = psi_data["lab"]
        fld = psi_data["field"]
        lcp_field = (fld.get("LARGEST_CONTENTFUL_PAINT_MS") or {})
        if lcp_field.get("percentile"):
            cat = lcp_field.get("category")
            if cat in ("AVERAGE", "SLOW"):
                await r.finding(FindingDraft(check_id="cwv_lcp_field", category="performance",
                    title=f"Real-user LCP is {cat.lower().replace('average', 'needs improvement')} ({lcp_field['percentile']} ms, p75)",
                    severity="high" if cat == "SLOW" else "medium", confidence=0.95, affected_url=root, evidence_type="provider_measurement",
                    evidence={"type": "pagespeed_field", "description": "Chrome UX Report field data via PageSpeed Insights (p75, mobile).", "source_url": root, "data": {"field": fld, "origin_fallback": psi_data["field_origin_fallback"]}},
                    business_impact="Slow main-content rendering for real mobile visitors increases abandonment.",
                    recommended_action="; ".join(o["title"] for o in psi_data["opportunities"][:3]) or "Optimise the largest above-the-fold element.", effort="medium"))
        if psi_data["performance_score"] < 50 or (lab.get("lcp_ms") or 0) > 4000:
            await r.finding(FindingDraft(check_id="psi_lab_slow", category="performance",
                title=f"Mobile lab performance score {psi_data['performance_score']}/100 (LCP {round((lab.get('lcp_ms') or 0)/1000, 1)} s)",
                severity="high" if psi_data["performance_score"] < 30 else "medium", confidence=0.85, affected_url=root,
                evidence_type="provider_measurement",
                evidence={"type": "pagespeed_lab", "description": "Lighthouse lab test via PageSpeed Insights (simulated mobile).", "source_url": root, "data": psi_data},
                business_impact="Slow mobile rendering hurts user experience and can weaken search performance.",
                recommended_action="Top opportunities: " + "; ".join(f"{o['title']}" for o in psi_data["opportunities"][:4]), effort="medium"))
    else:
        home_b = s.browser.get("home") or {}
        vit = home_b.get("lab_vitals") or {}
        if vit.get("lcp_ms") and vit["lcp_ms"] > 4000:
            await r.finding(FindingDraft(check_id="browser_lcp_slow", category="performance",
                title=f"Homepage LCP of {round(vit['lcp_ms']/1000, 1)} s in the investigation browser",
                severity="medium", confidence=0.6, affected_url=root, evidence_type="verified_check",
                evidence={"type": "browser_lab", "description": "Single desktop-viewport run in the investigation's Chromium session (not field data; PageSpeed unavailable).", "data": vit},
                business_impact="Indicates the main content may render slowly.", recommended_action="Run PageSpeed Insights with an API key for a full diagnosis.", effort="medium"))

    return AgentOutput(
        summary=f"Checked {len(html)} HTML pages, robots.txt, {sm.get('url_count', 0)} sitemap URLs and {len(s.crawl.get('link_checks', []))} links.",
        data={"pagespeed": psi_data, "pages_checked": len(html), "sitemap_url_count": sm.get("url_count", 0),
              "robots": {k: v for k, v in robots.items() if k != "excerpt"}, "site_checks": sc,
              "schema_types_sitewide": sorted({t for p in html for t in p.get("schema_types") or []})},
        pages_checked=len(html),
    )
