"""Competitor Intelligence agent: discovery (user + grounded search), real crawls, comparison matrix."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.common import GROUNDING_RULES, business_brief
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
    discovered = []
    async with r.tool("grounded_web_search", "competitor discovery") as t:
        try:
            discovered = await _discover(r, s, own)
            t["summary"] = f"{len(discovered)} candidate competitors returned"
            s.mark("competitor_discovery", "available", "Gemini + Google Search grounding")
        except LLMUnavailable as e:
            t["summary"] = f"Unavailable: {str(e)[:120]}"
            s.mark("competitor_discovery", "unavailable", str(e)[:200])
            await r.warn("Automatic competitor discovery unavailable; using user-supplied competitors only.")
    for d in discovered:
        candidates.append({**d, "source": "grounded_search",
                           "reason": f"Returned by a web-grounded search for businesses competing for the same services{' in ' + inv.city if inv.city else ''}."})
    # dedupe + filter
    seen, final = set(), []
    for c in candidates:
        try:
            url = normalize_url(c["website"])
        except UnsafeURLError:
            continue
        host = canonical_host(urlsplit(url).hostname or "")
        if not host or host == own or host in seen or DIRECTORY_DOMAINS.search(host):
            continue
        seen.add(host)
        final.append({**c, "website": f"https://{urlsplit(url).hostname}/", "host": host})
    final = final[:6]
    await r.message("orchestrator", f"Competitor set: {len(final)} ({sum(1 for c in final if c['source'] == 'user_supplied')} user-supplied, "
                    f"{sum(1 for c in final if c['source'] == 'grounded_search')} from grounded search). Crawling each for comparison.")

    async def crawl_one(c: dict) -> dict:
        await r.emitter.emit("agent.tool_started", KEY, tool="competitor_crawl", detail=c["website"])
        try:
            res = await asyncio.wait_for(SiteCrawler(c["website"], max_pages=4, max_depth=1).run(), timeout=90)
            prof = profile_from_crawl(res)
        except Exception as e:
            prof = {"reachable": False, "error": str(e)[:200]}
        await r.emitter.emit("agent.tool_completed", KEY, tool="competitor_crawl", ok=prof.get("reachable", False),
                             summary=f"{c['host']}: {'profiled ' + str(prof.get('pages_sampled')) + ' pages' if prof.get('reachable') else 'unreachable'}")
        if not c.get("name"):
            c["name"] = (prof.get("title") or c["host"]).split("|")[0].split(" - ")[0].strip()[:120]
        return {**c, "profile": prof}

    sem = asyncio.Semaphore(3)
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
            row = Competitor(investigation_id=inv.id, workspace_id=inv.workspace_id, name=c["name"] or c["host"],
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
        data={"competitors": [{"id": r_.id, "name": r_.name, "website": r_.website, "source": r_.source} for r_ in rows],
              "target_profile": target, "positioning_summary": analysis.positioning_summary if analysis else None,
              "method": "User-supplied competitors plus web-grounded discovery; each competitor's site crawled (4 pages)."},
        pages_checked=sum(c["profile"].get("pages_sampled") or 0 for c in results), partial=analysis is None and bool(reachable),
    )
