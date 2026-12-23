"""On-page SEO & Content agent: deterministic content checks + one LLM interpretation pass."""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel, Field

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.common import GROUNDING_RULES, AIFinding, business_brief, digest_pages, save_ai_findings
from app.llm.router import LLMUnavailable, structured

KEY = "content"
def known_paths(s: SharedState, limit: int = 160) -> str:
    crawled = {(p.get("url") or "").rstrip("/").lower() for p in s.pages}
    rest = [u for u in s.known_urls if u.rstrip("/").lower() not in crawled]
    rest.sort(key=lambda u: (0 if re.search(r"service|solution|seo|marketing|develop|design|ads|ppc", u, re.I) else 1, len(u)))
    return "\n".join(re.sub(r"https?://[^/]+", "", u) for u in rest[:limit]) or "(none)"


MISSING_PAGE = re.compile(r"(?:missing|no|lack of|absent)\s+(?:an?\s+)?(?:[\w-]+\s+){0,2}pages?\s+(?:for|about|on|targeting)\s+(?P<topic>.+)$", re.I)
EXEMPT = re.compile(r"(contact|gallery|career|login|cart|thank|privacy|terms|sitemap|team|testimonial)", re.I)


class ServicePage(BaseModel):
    service: str
    url: str | None = Field(None, description="URL of the dedicated page, or null if none was found")


class KeywordIdea(BaseModel):
    phrase: str
    intent: str = Field(description="informational | commercial | transactional | local")
    target_url: str | None = Field(None, description="Existing page to optimise, or null if a new page is needed")
    reason: str


class ContentAnalysis(BaseModel):
    services_detected: list[ServicePage] = Field(description="Services the site offers, with their dedicated page if any")
    findings: list[AIFinding] = Field(description="3-7 content findings: intent alignment, gaps, missing landing pages, weak service pages")
    keyword_opportunities: list[KeywordIdea] = Field(description="Up to 10 AI-suggested phrases (no search volumes)")
    internal_link_suggestions: list[str] = Field(default_factory=list, description="Up to 5 'from URL -> to URL: anchor' suggestions")


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    html = [p for p in s.html_pages() if "noindex" not in (p.get("robots_meta") or "").lower()]
    await r.status("working", f"Assessing content depth and service coverage on {len(html)} pages")

    # ---- deterministic: thin content
    thin = [(p["url"], p.get("word_count", 0)) for p in html
            if (p.get("word_count") or 0) < 250 and p.get("depth", 0) > 0 and not EXEMPT.search(p["url"])]
    if thin:
        await r.finding(FindingDraft(check_id="thin_content", category="content", title=f"{len(thin)} page(s) with thin main content (<250 words)",
            severity="medium" if len(thin) > 2 else "low", confidence=0.85, affected_url=thin[0][0], affected_urls=[u for u, _ in thin],
            evidence={"type": "word_count", "description": "Word count of the extracted main content area.", "data": {"pages": [{"url": u, "words": w} for u, w in thin[:10]]}},
            business_impact="Thin pages give search engines and answer engines little to understand or cite.",
            recommended_action="Expand with specifics: process, pricing approach, FAQs, examples, proof.", effort="medium"))

    # ---- deterministic: location mention on service pages
    city = (s.inv.city or "").strip()
    if city:
        svc_pages = [p for p in html if re.search(r"service|seo|marketing|design|development", p["url"], re.I)]
        missing_city = [p["url"] for p in svc_pages if city.lower() not in ((p.get("title") or "") + " " + (p.get("main_text") or "")).lower()]
        if svc_pages and missing_city:
            await r.finding(FindingDraft(check_id="service_no_location", category="content", kind="opportunity",
                title=f"{len(missing_city)} service page(s) never mention {city}", severity="low", confidence=0.85,
                affected_url=missing_city[0], affected_urls=missing_city,
                evidence={"type": "text_search", "description": f"'{city}' not found in the title or main text.", "data": {"checked": len(svc_pages)}},
                business_impact="Weaker relevance for location-qualified searches.", recommended_action=f"Add natural {city}-specific context (clients, areas served, office).", effort="low"))

    # ---- deterministic: inbound internal links among crawled pages (orphan-ish)
    inbound = Counter()
    crawled = {p["url"].rstrip("/") for p in html}
    for p in html:
        for l in p.get("links_internal") or []:
            u = l["url"].rstrip("/")
            if u in crawled and u != p["url"].rstrip("/"):
                inbound[u] += 1
    weak = [p["url"] for p in html if p.get("depth", 0) > 0 and inbound[p["url"].rstrip("/")] == 0]
    if weak:
        await r.finding(FindingDraft(check_id="weak_internal_linking", category="onpage_seo",
            title=f"{len(weak)} crawled page(s) receive no links from other crawled pages", severity="low", confidence=0.7,
            affected_url=weak[0], affected_urls=weak[:20],
            evidence={"type": "link_graph", "description": "Computed over the crawled subset only; pages may be linked from uncrawled pages.", "data": {"crawled_pages": len(html)}},
            business_impact="Pages discovered only via sitemap get less internal authority.", recommended_action="Link to these pages from relevant service and hub pages.", effort="low"))

    # ---- deterministic: stale blog
    dates = sorted([p["signals"].get("published_time") for p in html if (p.get("signals") or {}).get("published_time")], reverse=True)

    # ---- LLM interpretation
    analysis: ContentAnalysis | None = None
    model = None
    async with r.tool("llm_content_analysis", "intent, service coverage and gaps") as t:
        try:
            analysis, res = await structured(
                ContentAnalysis, GROUNDING_RULES + " You are the On-page SEO & Content specialist.",
                f"BUSINESS\n{business_brief(s)}\n\nCRAWLED PAGES\n{digest_pages(s, 14, 700, prefer='service|about|product')}\n\n"
                f"OTHER URLS THAT EXIST ON THE SITE (sitemap/links, not crawled; a service with a URL here HAS a page):\n{known_paths(s)}\n\n"
                "Identify the services offered and their dedicated pages, content gaps vs the stated services and location, "
                "missing landing pages, search-intent mismatches and weak service pages. Keyword ideas are suggestions only.",
                tier="smart", ctx=r.llm, purpose="content analysis", max_tokens=5000)
            model = f"{res.provider}:{res.model}"
            t["summary"] = f"{len(analysis.findings)} findings, {len(analysis.services_detected)} services mapped ({model})"
        except LLMUnavailable as e:
            t["summary"] = f"LLM unavailable: {str(e)[:120]}"
            await r.warn("AI content interpretation skipped: no model available. Deterministic checks completed.")
    if analysis:
        # Absence claims are checked against every URL the crawler knows about (sitemaps + links), not only the
        # pages that fit in the crawl budget, so an uncrawled-but-existing page is never reported as missing.
        kept, exists = [], []
        for f in analysis.findings:
            m = MISSING_PAGE.search(f.title)
            hit = s.find_known_page(m.group("topic")) if m else None
            if hit:
                exists.append({"claim": f.title, "found": hit})
            else:
                kept.append(f)
        for sp in analysis.services_detected:
            if not sp.url:
                hit = s.find_known_page(sp.service)
                if hit:
                    sp.url = hit
                    exists.append({"claim": f"No page for {sp.service}", "found": hit})
        if exists:
            await r.message("orchestrator", f"Withdrew {len(exists)} 'missing page' claim(s): matching URLs exist in the sitemap or links",
                            kind="validation", data={"verified_existing": exists[:10]})
        await save_ai_findings(r, s, kept, "content", "content_ai", model or "")
        missing = [sp.service for sp in analysis.services_detected if not sp.url]
        if missing:
            await r.finding(FindingDraft(check_id="missing_service_pages", category="content", kind="opportunity",
                title=f"No dedicated landing page found for {len(missing)} offered service(s)", severity="medium", confidence=0.6,
                affected_url=s.crawl.get("final_root_url"), evidence_type="ai_interpretation",
                evidence={"type": "ai_interpretation", "description": "Services mentioned on the site without a matching dedicated page in the crawled set.", "data": {"services": missing}, "model": model},
                business_impact="Each core service without its own page is harder to rank and to cite.",
                recommended_action="Create focused pages for: " + ", ".join(missing[:6]), effort="medium"))

    return AgentOutput(
        summary=f"Assessed {len(html)} pages; {len(thin)} thin pages; " + (f"{len(analysis.services_detected)} services mapped." if analysis else "AI interpretation unavailable."),
        data={
            "services": [sp.model_dump() for sp in analysis.services_detected] if analysis else [],
            "keyword_opportunities": [k.model_dump() for k in analysis.keyword_opportunities] if analysis else [],
            "keyword_note": "AI-suggested phrases. No search-volume data provider is connected; these are not measured demand.",
            "internal_link_suggestions": analysis.internal_link_suggestions if analysis else [],
            "latest_published": dates[0] if dates else None,
            "thin_pages": thin,
        },
        pages_checked=len(html), partial=analysis is None,
    )
