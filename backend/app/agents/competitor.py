"""Competitor Intelligence agent: discovery (user + Google SERP, grounded search as fallback), real crawls, comparison."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.common import GROUNDING_RULES, business_brief
from app.agents.serp import SOURCE as SERP_SOURCE, brand_name, is_own, norm_query, services_from_evidence
from app.core.db import SessionLocal
from app.crawler.crawler import SiteCrawler
from app.crawler.parse import canonical_host
from app.crawler.safe_http import UnsafeURLError, normalize_url
from app.integrations.grounded_search import grounded_search
from app.llm.router import LLMUnavailable, structured
from app.models import Competitor

KEY = "competitor"
DIRECTORY_DOMAINS = re.compile(r"(justdial|sulekha|clutch|goodfirms|designrush|indiamart|yelp|facebook|linkedin|instagram|"
                               r"youtube|wikipedia|glassdoor|ambitionbox|quora|reddit|google|upwork|fiverr|tradeindia|"
                               r"yellowpages|crunchbase|zaubacorp|tofler|medium|top10|topseos|sortlist|agencyvista|"
                               r"techbehemoths|themanifest|semrush|ahrefs|hubspot|forbes|economictimes|vertexaisearch)", re.I)
# Non-competitor sites matched on whole host labels (so "angi" never matches "sangita.com"): directories, review and
# listing sites, social / video / Q&A, marketplaces, media and reference, search and big platforms.
NON_COMPETITOR_SITES = {
    "yellowpages", "yell", "thumbtack", "angi", "angieslist", "houzz", "bark", "trustpilot", "tripadvisor", "zomato", "swiggy",
    "practo", "lybrate", "urbancompany", "housing", "magicbricks", "99acres", "nobroker", "foursquare", "mapquest", "manta",
    "bbb", "chamberofcommerce", "hotfrog", "cylex", "brownbook", "expertise", "threebestrated", "bestfirms", "g2", "capterra",
    "getapp", "trustradius", "justia", "avvo", "findlaw", "healthgrades", "zocdoc", "webmd", "glassdoor", "indeed", "naukri",
    "twitter", "x", "tiktok", "pinterest", "threads", "tumblr", "vimeo", "dailymotion", "whatsapp", "telegram", "behance",
    "dribbble", "github", "stackoverflow", "slideshare", "scribd", "issuu", "facebook", "instagram", "linkedin", "youtube",
    "quora", "reddit", "medium", "amazon", "flipkart", "ebay", "etsy", "alibaba", "aliexpress", "meesho", "snapdeal", "olx",
    "craigslist", "freelancer", "peopleperhour", "toptal", "guru", "upwork", "fiverr", "wikipedia", "wikimedia", "wikihow",
    "fandom", "britannica", "timesofindia", "indiatimes", "hindustantimes", "ndtv", "thehindu", "indianexpress", "livemint",
    "moneycontrol", "business-standard", "financialexpress", "bbc", "cnn", "nytimes", "theguardian", "reuters", "bloomberg",
    "businessinsider", "entrepreneur", "inc", "techcrunch", "yourstory", "inc42", "substack", "wordpress", "blogspot", "wix",
    "weebly", "canva", "bing", "yahoo", "duckduckgo", "apple", "microsoft", "google", "goo", "gstatic",
}
# government, education and other institutional hosts are never business competitors
INSTITUTIONAL = re.compile(r"(\.gov(\.[a-z]{2})?$|\.gov\.|\.nic\.in$|\.mil$|\.edu(\.[a-z]{2})?$|\.ac\.[a-z]{2}$|"
                           r"\.int$|\.museum$)", re.I)
LISTICLE = re.compile(r"\b(top\s*\d+|\d+\+?\s+best|best\s+\d+|list of|directory|compare\s+\d+|\d+\+?\s+(?:top|leading))\b", re.I)
STOP = {"and", "the", "for", "with", "from", "best", "top", "company", "companies", "agency", "agencies", "services",
        "service", "solutions", "near", "me", "in", "of", "a", "an", "to", "our", "your", "how", "much", "does", "cost",
        "what", "is", "are", "on", "at", "by", "online", "professional", "expert", "experts", "provider", "providers"}
POSITION_WEIGHT = {1: 1.0, 2: 0.9, 3: 0.8, 4: 0.7, 5: 0.6, 6: 0.5, 7: 0.45, 8: 0.4, 9: 0.35, 10: 0.3}
MAX_COMPETITORS = 6
CRAWL_CONCURRENCY = 6  # every competitor crawled at once (each crawl is itself bounded: 4 pages, depth 1)
CRAWL_TIMEOUT = 75


def is_non_competitor(host: str) -> bool:
    """Directories, social networks, marketplaces, media, government, education and reference sites."""
    h = (host or "").lower().removeprefix("www.")
    if not h or DIRECTORY_DOMAINS.search(h) or INSTITUTIONAL.search(h):
        return True
    labels = h.split(".")
    return any(lbl in NON_COMPETITOR_SITES for lbl in labels[:-1]) or h.startswith(("maps.", "sites.", "support.", "help."))


def _stem(w: str) -> str:
    w = w.lower()
    for suf in ("ing", "ers", "er", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def topic_terms(texts: list[str], exclude: list[str] | None = None) -> set[str]:
    ex = {_stem(w) for x in (exclude or []) for w in re.findall(r"[a-z0-9]+", (x or "").lower())}
    return {_stem(w) for t in texts for w in re.findall(r"[a-z0-9]+", (t or "").lower())
            if len(w) > 2 and w not in STOP and _stem(w) not in ex}


def semantic_match(text: str, terms: set[str]) -> bool:
    words = {_stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower())}
    return bool(words & terms)


def _name_from(domain: str, titles: list[str]) -> str:
    label = re.sub(r"[^a-z0-9]", "", domain.split(".")[0].lower())
    for t in titles:
        for seg in re.split(r"\s+[|\-–—:·]\s+", t or ""):
            seg_n = re.sub(r"[^a-z0-9]", "", seg.lower())
            if seg_n and label and (label in seg_n or seg_n in label) and len(seg) <= 60:
                return seg.strip()
    return domain.split(".")[0].replace("-", " ").title()


def serp_candidates(results: list[dict[str, Any]], own: str, services: list[str], brand: str | None = None,
                    city: str | None = None, limit: int = MAX_COMPETITORS) -> list[dict[str, Any]]:
    """Businesses that recur in Google's organic results for the audit's service / local queries.

    Excludes the audited domain (and its subdomains), directories, social networks, marketplaces, media, government,
    education and reference sites, listicles, and results whose title/snippet do not match the business's services.
    Relevance = shared visibility: position-weighted share of the plan's non-brand queries where the domain ranks.
    """
    queries = [x for x in results if x.get("kind") != "brand"]
    if not queries:
        return []
    terms = topic_terms(services + [x["query"] for x in queries], exclude=[city or "", brand or ""])
    agg: dict[str, dict[str, Any]] = {}
    for x in queries:
        seen_here: set[str] = set()
        for o in x["result"].get("organic") or []:
            dom = (o.get("domain") or "").lower().removeprefix("www.")
            pos = o.get("position") or 99
            if not dom or dom in seen_here or is_own(dom, own) or is_non_competitor(dom):
                continue
            text = f"{o.get('title') or ''} {o.get('snippet') or ''}"
            if LISTICLE.search(o.get("title") or ""):
                continue  # "Top 10 ... companies" pages are aggregators, not competitors
            seen_here.add(dom)
            a = agg.setdefault(dom, {"domain": dom, "shared_queries": [], "titles": [], "matches": 0, "seen": 0})
            a["seen"] += 1
            a["matches"] += 1 if semantic_match(text, terms) else 0
            a["titles"].append(o.get("title") or "")
            a["shared_queries"].append({"query": x["query"], "position": pos, "url": o.get("link")})
    n = len(queries)
    out = []
    for a in agg.values():
        shared = len(a["shared_queries"])
        semantic = a["matches"] / max(1, a["seen"])
        relevance = round(min(1.0, sum(POSITION_WEIGHT.get(q["position"], 0.2) for q in a["shared_queries"]) / n), 3)
        best = min(q["position"] for q in a["shared_queries"])
        if semantic == 0:
            continue  # its results are not about the business's services
        if n >= 2 and shared < 2 and not (best <= 3 and semantic >= 0.5):
            continue  # a one-off result is not evidence of competition
        if n == 1 and best > 5:
            continue
        confidence = round(min(1.0, 0.6 * relevance + 0.4 * semantic + (0.1 if shared >= 3 else 0)), 3)
        direct = semantic >= 0.5 and (shared >= 2 or best <= 3) and relevance >= 0.15
        out.append({
            "domain": a["domain"], "name": _name_from(a["domain"], a["titles"]), "relevance": relevance,
            "confidence": confidence, "classification": "direct" if direct else "indirect",
            "shared_queries": sorted(a["shared_queries"], key=lambda q: q["position"]),
            "reason": (f"Ranks in Google's top results for {shared} of {n} searches for the business's services"
                       f" (best position {best}); results describe matching services."),
        })
    out.sort(key=lambda c: (-c["relevance"], -c["confidence"], c["domain"]))
    return out[:limit]


class CompAnalysis(BaseModel):
    class Item(BaseModel):
        website: str
        strengths: list[str] = Field(description="Observed strengths, each tied to a profile field")
        gaps: list[str] = Field(description="Observed gaps vs the investigated business")
        opportunities: list[str] = Field(description="Opportunities for the investigated business")

    competitors: list[Item]
    positioning_summary: str = Field(description="2-3 sentences comparing positioning, from evidence only")


def profile_from_crawl(res) -> dict[str, Any]:
    pages = [p for p in res.pages if p.get("status_code") == 200 and p.get("title") is not None]
    if not pages:
        return {"reachable": False}
    home = pages[0]
    allsig = [p.get("signals") or {} for p in pages]
    nav = []
    for l in home.get("links_internal") or []:
        a = (l.get("anchor") or "").strip()
        if 2 < len(a) < 40 and a.lower() not in [x.lower() for x in nav]:
            nav.append(a)
    def any_sig(fn) -> bool:
        return any(fn(s) for s in allsig)
    schema = sorted({t for p in pages for t in p.get("schema_types") or []})
    return {
        "reachable": True,
        "title": home.get("title"),
        "meta_description": home.get("meta_description"),
        "h1": (home.get("h1") or [None])[0],
        "nav_labels": nav[:30],
        "sitemap_urls": res.sitemap.get("url_count", 0),
        "pages_sampled": len(pages),
        "avg_words": int(sum(p.get("word_count") or 0 for p in pages) / max(1, len(pages))),
        "schema_types": schema,
        "has_localbusiness_schema": any(t in schema for t in ("LocalBusiness", "ProfessionalService", "MarketingAgency")),
        "has_faq": any("FAQPage" in (p.get("schema_types") or []) or (p.get("signals") or {}).get("question_headings") for p in pages),
        "has_blog": any(re.search(r"/blog|/insights|/articles|/news", l["url"]) for l in (home.get("links_internal") or [])),
        "testimonials": any_sig(lambda s: (s.get("trust") or {}).get("testimonials")),
        "case_studies": any_sig(lambda s: (s.get("trust") or {}).get("case_studies")),
        "certifications": any_sig(lambda s: (s.get("trust") or {}).get("certifications")),
        "whatsapp": any_sig(lambda s: s.get("whatsapp_links")),
        "chat_widget": sorted({w for s in allsig for w in s.get("chat_widgets", [])}),
        "booking": sorted({w for s in allsig for w in s.get("booking_tools", [])}),
        "phone_links": any_sig(lambda s: s.get("tel_links")),
        "forms": max((len(s.get("forms", [])) for s in allsig), default=0),
        "social": sorted({k for s in allsig for k in (s.get("social_profiles") or {})}),
        "https": res.final_root_url.startswith("https") if res.final_root_url else None,
        "ai_crawlers_blocked": [b for b, v in (res.robots.get("ai_crawlers") or {}).items() if v == "blocked"],
        "llms_txt": (res.site_checks.get("llms_txt") or {}).get("exists"),
        "address": None,
    }


def _target_profile(s: SharedState) -> dict[str, Any]:
    class R:  # adapt SharedState to profile_from_crawl
        pages = s.pages
        sitemap = s.crawl.get("sitemap", {})
        final_root_url = s.crawl.get("final_root_url") or s.inv.url
        robots = s.crawl.get("robots", {})
        site_checks = s.crawl.get("site_checks", {})
    return profile_from_crawl(R)


async def _discover(r: AgentReporter, s: SharedState, own: str) -> list[dict]:
    inv = s.inv
    services = (s.outputs.get("content") or {}).get("data", {}).get("services", [])
    svc = ", ".join(x["service"] for x in services[:5]) or ", ".join(inv.services[:5]) or (inv.industry or "")
    q = (f"Which businesses compete with {inv.business_name} ({own}) for {svc} clients"
         f"{' in ' + inv.city if inv.city else ''}{', ' + inv.country if inv.country else ''}? "
         "List up to 6 competing companies (not directories) with each company's official website domain, one per line as: Name | domain")
    res, cites = await grounded_search(q, r.llm, "competitor discovery",
                                       system="Use Google Search. Only list real companies you found in search results. Format: Name | domain")
    found: list[dict] = []
    for line in res.text.splitlines():
        m = re.match(r"^\s*(?:[-*\d.)\s]+)?\**([^|*]{2,80}?)\**\s*\|\s*\**\s*((?:https?://)?[a-z0-9.-]+\.[a-z]{2,}[^\s*]*)", line, re.I)
        if m:
            name, dom = m.group(1).strip(), m.group(2).strip().rstrip(".,)")
            found.append({"name": name, "website": dom, "evidence": {"type": "grounded_search", "query": q,
                          "model": f"{res.provider}:{res.model}", "sources": cites[:6]}})
    return found


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    inv = s.inv
    own = canonical_host(urlsplit(s.crawl.get("final_root_url") or inv.url).hostname or "")
    await r.status("working", "Assembling competitor set")
    candidates: list[dict] = []
    for c in inv.competitors:
        if c.strip():
            candidates.append({"name": None, "website": c.strip(), "source": "user_supplied",
                               "reason": "Provided by the agency in the investigation brief.",
                               "evidence": {"type": "user_supplied"}})
    serp_status = s.serp.get("status")
    serp_found: list[dict] = []
    if serp_status == "available":
        results = s.serp_results()
        async with r.tool("serp_competitor_discovery", f"domains recurring across {len(results)} Google result pages") as t:
            services = services_from_evidence(s)
            serp_found = serp_candidates(results, own, services, brand_name(s), inv.city)
            organic_domains = {(o.get("domain") or "") for x in results if x["kind"] != "brand" for o in x["result"].get("organic") or []}
            t["summary"] = (f"{len(serp_found)} competitors qualified out of {len(organic_domains)} ranking domains "
                            f"(own site, directories, social, marketplaces, media and off-topic results excluded)")
        collected = s.serp.get("collected_at")
        for c in serp_found:
            candidates.append({
                "name": c["name"], "website": f"https://{c['domain']}/", "source": "serp", "reason": c["reason"],
                "evidence": {"type": "serp", "relevance": c["relevance"], "confidence": c["confidence"],
                             "classification": c["classification"], "reason": c["reason"],
                             "shared_queries": c["shared_queries"][:10], "source": SERP_SOURCE, "collected_at": collected}})
        s.mark("competitor_discovery", "available", f"{SERP_SOURCE} organic results for the audit's service searches")
        if serp_found:
            await r.message("serp", f"Using {len(serp_found)} competitors that recur in your Google results: "
                            + ", ".join(f"{c['domain']} ({len(c['shared_queries'])} searches)" for c in serp_found), kind="ack")
    else:
        why = s.serp.get("reason") or "SERP Intelligence did not run"
        discovered = []
        async with r.tool("grounded_web_search", "competitor discovery (fallback: Google SERP data unavailable)") as t:
            try:
                discovered = await _discover(r, s, own)
                t["summary"] = f"{len(discovered)} candidate competitors returned"
                s.mark("competitor_discovery", "available", f"Gemini + Google Search grounding (SERP data unavailable: {why[:120]})")
            except LLMUnavailable as e:
                t["summary"] = f"Unavailable: {str(e)[:120]}"
                s.mark("competitor_discovery", "unavailable", str(e)[:200])
                await r.warn("Automatic competitor discovery unavailable; using user-supplied competitors only.")
        for d in discovered:
            candidates.append({**d, "source": "grounded_search",
                               "reason": f"Returned by a web-grounded search for businesses competing for the same services{' in ' + inv.city if inv.city else ''}."})
    # dedupe + filter
    seen: dict[str, dict] = {}
    final = []
    for c in candidates:
        try:
            url = normalize_url(c["website"])
        except UnsafeURLError:
            continue
        host = canonical_host(urlsplit(url).hostname or "")
        if host in seen and c["source"] == "serp" and seen[host]["source"] == "user_supplied":
            # a competitor the agency named also shows up in Google: keep it as theirs, attach the SERP evidence
            seen[host]["evidence"] = {**c["evidence"], "user_supplied": True}
            continue
        if not host or host == own or host in seen or (c["source"] != "user_supplied" and is_non_competitor(host)):
            continue
        item = {**c, "website": f"https://{urlsplit(url).hostname}/", "host": host}
        seen[host] = item
        final.append(item)
    final = final[:MAX_COMPETITORS]
    by_src = {k: sum(1 for c in final if c["source"] == k) for k in ("user_supplied", "serp", "grounded_search")}
    await r.message("orchestrator", f"Competitor set: {len(final)} ({by_src['user_supplied']} user-supplied, {by_src['serp']} from Google results, "
                    f"{by_src['grounded_search']} from grounded search). Crawling each for comparison.")

    async def crawl_one(c: dict) -> dict:
        await r.emitter.emit("agent.tool_started", KEY, tool="competitor_crawl", detail=c["website"])
        try:
            res = await asyncio.wait_for(SiteCrawler(c["website"], max_pages=4, max_depth=1).run(), timeout=CRAWL_TIMEOUT)
            prof = profile_from_crawl(res)
        except Exception as e:
            prof = {"reachable": False, "error": str(e)[:200]}
        await r.emitter.emit("agent.tool_completed", KEY, tool="competitor_crawl", ok=prof.get("reachable", False),
                             summary=f"{c['host']}: {'profiled ' + str(prof.get('pages_sampled')) + ' pages' if prof.get('reachable') else 'unreachable'}")
        if not c.get("name"):
            c["name"] = (prof.get("title") or c["host"]).split("|")[0].split(" - ")[0].strip()[:120]
        return {**c, "profile": prof}

    sem = asyncio.Semaphore(CRAWL_CONCURRENCY)

    async def guarded(c):
        async with sem:
            return await crawl_one(c)
    results = await asyncio.gather(*(guarded(c) for c in final))
    target = _target_profile(s)

    analysis = None
    model = None
    reachable = [c for c in results if c["profile"].get("reachable")]
    if reachable:
        async with r.tool("llm_competitor_analysis", f"{len(reachable)} profiles") as t:
            try:
                payload = {"target": {"name": inv.business_name, **target},
                           "competitors": [{"name": c["name"], "website": c["website"], **c["profile"]} for c in reachable]}
                analysis, res = await structured(
                    CompAnalysis, GROUNDING_RULES + " You are the Competitor Intelligence specialist. Compare only the observed "
                    "profile fields. Never claim a competitor ranks higher or has more traffic.",
                    f"BUSINESS\n{business_brief(s)}\n\nPROFILES (observed from crawling each site)\n{json.dumps(payload, default=str)[:12000]}",
                    tier="fast", ctx=r.llm, purpose="competitor analysis", max_tokens=4000)
                model = f"{res.provider}:{res.model}"
                t["summary"] = f"Compared {len(analysis.competitors)} competitors ({model})"
            except LLMUnavailable as e:
                t["summary"] = f"LLM unavailable: {str(e)[:120]}"
                await r.warn("AI competitor comparison skipped; profiles and matrix still available.")
    by_site = {canonical_host(urlsplit(normalize_url(a.website)).hostname or ""): a for a in (analysis.competitors if analysis else []) if a.website}

    rows = []
    async with SessionLocal() as db:
        for c in results:
            a = by_site.get(c["host"])
            row = Competitor(investigation_id=inv.id, workspace_id=inv.workspace_id, name=(c["name"] or c["host"])[:300],
                             website=c["website"], source=c["source"], reason=c["reason"], evidence=c.get("evidence") or {},
                             profile=c["profile"], strengths=a.strengths if a else [], gaps=a.gaps if a else [],
                             opportunities=a.opportunities if a else [],
                             crawl_status="profiled" if c["profile"].get("reachable") else "unreachable")
            db.add(row)
            rows.append(row)
        await db.commit()

    # deterministic comparative findings
    if reachable:
        feats = [("has_faq", "FAQ / question content"), ("case_studies", "case studies"), ("testimonials", "testimonials"),
                 ("has_localbusiness_schema", "LocalBusiness markup"), ("whatsapp", "WhatsApp contact"), ("has_blog", "a blog")]
        for key, label in feats:
            with_it = [c["name"] for c in reachable if c["profile"].get(key)]
            if not target.get(key) and len(with_it) >= max(1, len(reachable) // 2):
                await r.finding(FindingDraft(check_id=f"competitor_gap_{key}", category="competitor", kind="opportunity",
                    title=f"{len(with_it)} of {len(reachable)} competitors show {label}; {inv.business_name} does not (in crawled pages)",
                    severity="medium" if key in ("case_studies", "testimonials", "has_faq") else "low", confidence=0.7,
                    affected_url=s.crawl.get("final_root_url"),
                    evidence={"type": "competitor_crawl", "description": "Feature detected on competitor pages sampled by the crawler.", "data": {"competitors_with_feature": with_it}},
                    business_impact="Prospects comparing options will see this gap.", recommended_action=f"Add {label} to key pages.", effort="medium"))
    return AgentOutput(
        summary=f"{len(results)} competitors ({len(reachable)} profiled).",
        data={"competitors": [{"id": r_.id, "name": r_.name, "website": r_.website, "source": r_.source,
                               **({k: (r_.evidence or {}).get(k) for k in ("relevance", "confidence", "classification")}
                                  if r_.source == "serp" else {})} for r_ in rows],
              "target_profile": target, "positioning_summary": analysis.positioning_summary if analysis else None,
              "discovery": "serp" if serp_status == "available" else "grounded_search",
              "method": ("User-supplied competitors plus businesses that recur in Google's organic results for the audit's "
                         "service searches (SerpApi), ranked by shared visibility; each competitor's site crawled (4 pages)."
                         if serp_status == "available" else
                         "User-supplied competitors plus web-grounded discovery (Google SERP data unavailable); each "
                         "competitor's site crawled (4 pages).")},
        pages_checked=sum(c["profile"].get("pages_sampled") or 0 for c in results), partial=analysis is None and bool(reachable),
    )
