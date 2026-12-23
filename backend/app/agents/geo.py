"""GEO (Generative Engine Optimization) readiness agent."""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.common import GROUNDING_RULES, AIFinding, business_brief, digest_pages, save_ai_findings
from app.crawler.parse import canonical_host
from app.integrations.grounded_search import grounded_search
from app.llm.router import LLMUnavailable, structured

KEY = "geo"
ORG_TYPES = {"Organization", "LocalBusiness", "ProfessionalService", "Corporation", "MarketingAgency",
             "OnlineBusiness", "Store", "HomeAndConstructionBusiness"}
ORG_FIELDS = ["name", "url", "logo", "description", "sameAs", "address", "telephone", "contactPoint", "foundingDate"]


def _org_nodes(node: Any, out: list[dict]) -> None:
    if isinstance(node, dict):
        t = node.get("@type")
        ts = {t} if isinstance(t, str) else set(t or [])
        if ts & ORG_TYPES:
            out.append(node)
        for v in node.values():
            _org_nodes(v, out)
    elif isinstance(node, list):
        for v in node:
            _org_nodes(v, out)


class GEOAnalysis(BaseModel):
    entity_description_consistent: bool = Field(description="Whether the site describes the business consistently")
    one_line_entity_summary: str = Field(description="How the site itself describes the business, in one sentence, from evidence only")
    findings: list[AIFinding] = Field(description="3-6 GEO readiness findings: entity clarity, expertise, original content, citation-worthiness")
    citation_opportunities: list[str] = Field(description="Up to 6 types of third-party sources worth earning mentions on (directories, publications) — no invented specific stats")


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    html = s.html_pages()
    inv = s.inv
    await r.status("working", "Checking entity markup, brand consistency and AI-crawler accessibility")
    tech = (s.outputs.get("technical") or {}).get("data", {})
    if tech:
        await r.message("technical", f"Using Technical SEO's sitewide schema inventory ({len(tech.get('schema_types_sitewide', []))} types).", kind="ack")

    # ---- Organization entity markup
    orgs: list[dict] = []
    for p in html[:10]:
        _org_nodes(p.get("jsonld") or [], orgs)
    merged: dict[str, Any] = {}
    for o in orgs:
        for k in ORG_FIELDS:
            if o.get(k) and k not in merged:
                merged[k] = o[k]
    missing_fields = [f for f in ORG_FIELDS if f not in merged]
    same_as = merged.get("sameAs") or []
    if isinstance(same_as, str):
        same_as = [same_as]
    if not orgs:
        await r.finding(FindingDraft(check_id="no_org_schema", category="geo", title="No Organization/LocalBusiness entity markup",
            severity="medium", confidence=0.9, affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "schema_check", "description": f"No Organization-type JSON-LD on {min(10, len(html))} key pages."},
            business_impact="Machines get no explicit, structured statement of who the business is.",
            recommended_action="Publish Organization (or LocalBusiness) JSON-LD with name, url, logo, sameAs, address and contact.", effort="low"))
    elif missing_fields:
        await r.finding(FindingDraft(check_id="org_schema_incomplete", category="geo", title=f"Organization markup lacks {len(missing_fields)} key properties",
            severity="low", confidence=0.9, affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "schema_check", "description": "Properties missing from the merged Organization entity: " + ", ".join(missing_fields), "data": {"present": sorted(merged.keys())}},
            business_impact="Incomplete entity data makes it harder to connect the brand to its profiles and location.",
            recommended_action="Add: " + ", ".join(missing_fields), effort="low"))
    if orgs and len(same_as) < 3:
        await r.finding(FindingDraft(check_id="few_sameas", category="geo", kind="opportunity", title=f"Entity markup links only {len(same_as)} external profile(s) via sameAs",
            severity="low", confidence=0.85, affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "schema_check", "description": "sameAs values found.", "data": {"sameAs": same_as}},
            business_impact="sameAs helps disambiguate the brand across the web.", recommended_action="List official profiles (LinkedIn, Google Business Profile, Clutch, social) in sameAs.", effort="low"))

    # ---- brand name consistency (in titles + headings)
    compact = re.sub(r"[^a-z0-9]", "", inv.business_name.lower())
    core = compact.replace("solutions", "").replace("pvtltd", "").replace("private", "").replace("limited", "")[:20]
    variants: Counter = Counter()
    if len(core) >= 5:
        rx = re.compile(r"\b(" + r"[\s\-]?".join(re.escape(ch) for ch in core) + r")\b", re.I)
        for p in html:
            for m in rx.finditer((p.get("title") or "") + " | " + " ".join(h["text"] for h in (p.get("headings") or [])[:10])):
                variants[m.group(1)] += 1
    if len(variants) > 1:
        await r.finding(FindingDraft(check_id="brand_name_inconsistent", category="geo", title=f"Brand name written {len(variants)} different ways",
            severity="low", confidence=0.9, affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "text_scan", "description": "Distinct spellings/capitalisations of the brand in page titles and headings.", "data": {"variants": dict(variants.most_common(8))}},
            business_impact="Inconsistent naming weakens entity recognition across search and AI systems.",
            recommended_action=f"Standardise on one form (e.g. “{variants.most_common(1)[0][0]}”) in titles, schema and profiles.", effort="low"))

    # ---- AI crawler access & llms.txt
    robots = s.crawl.get("robots", {})
    blocked = [b for b, v in (robots.get("ai_crawlers") or {}).items() if v == "blocked"]
    if blocked:
        await r.finding(FindingDraft(check_id="ai_crawlers_blocked", category="geo", title=f"robots.txt blocks {len(blocked)} AI crawler user-agent(s)",
            severity="medium", confidence=0.9, affected_url=robots.get("url"),
            evidence={"type": "robots_txt", "description": "User-agents disallowed from the homepage.", "data": {"blocked": blocked}},
            business_impact="Blocked crawlers cannot fetch content for their AI products. This may be intentional.",
            recommended_action="Confirm the policy; allow search-oriented AI crawlers if visibility in AI answers is a goal.", effort="low"))
    llms = (s.crawl.get("site_checks") or {}).get("llms_txt", {})
    # JS-dependence: rendered words vs server HTML words on inspected pages
    js_dep = []
    for key, b in s.browser.items():
        if key == "mobile":
            continue
        rendered = (b.get("rendered") or {}).get("rendered_words") or 0
        page = s.page_by_url(b.get("url"))
        raw = (page or {}).get("word_count") or 0
        if rendered > 200 and raw < rendered * 0.3:
            js_dep.append({"url": b.get("url"), "server_words": raw, "rendered_words": rendered})
    if js_dep:
        await r.finding(FindingDraft(check_id="js_dependent_content", category="geo", title=f"Content on {len(js_dep)} page(s) appears only after JavaScript runs",
            severity="medium", confidence=0.75, affected_url=js_dep[0]["url"],
            evidence={"type": "render_comparison", "description": "Server HTML word count vs rendered DOM word count from the investigation browser.", "data": {"pages": js_dep}},
            business_impact="Crawlers that do not execute JavaScript may see little content.", recommended_action="Server-render core content.", effort="high"))
    about = [p["url"] for p in html if re.search(r"about|team|company", p["url"], re.I)]
    if not about:
        await r.finding(FindingDraft(check_id="no_about_page", category="geo", title="No About / Team page among crawled pages",
            severity="low", confidence=0.7, affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "url_scan", "description": "No crawled URL matched about/team/company."},
            business_impact="Fewer explicit expertise and identity signals.", recommended_action="Publish an About page with team, history and credentials.", effort="low"))

    # ---- external mentions via grounded search (real provider measurement) and the AI entity analysis are
    # independent, so both remote calls run at the same time.
    own = canonical_host(urlsplit(s.crawl.get("final_root_url") or inv.url).hostname or "")

    async def mentions_search() -> list[dict]:
        async with r.tool("grounded_web_search", f"third-party sources mentioning {inv.business_name}") as t:
            try:
                res, cites = await grounded_search(
                    f"What independent third-party websites (directories, review sites, news, listings) mention the business "
                    f"'{inv.business_name}' ({own}){' in ' + inv.city if inv.city else ''}? List the sources.",
                    r.llm, "geo third-party mentions")
                found = [c for c in cites if own not in c["domain"]]
                t["summary"] = f"{len(cites)} grounded sources, {len(found)} third-party ({res.provider}:{res.model})"
                s.mark("grounded_search", "available", f"{res.provider}:{res.model} with Google Search grounding")
                return found
            except LLMUnavailable as e:
                t["summary"] = f"Unavailable: {str(e)[:120]}"
                s.mark("grounded_search", "unavailable", str(e)[:200])
                await r.warn("Grounded web search unavailable; third-party mention check skipped.")
                return []

    async def entity_analysis():
        async with r.tool("llm_entity_analysis", "entity clarity and citation-worthiness") as t:
            try:
                out, res = await structured(
                    GEOAnalysis, GROUNDING_RULES + " You are the GEO (Generative Engine Optimization) specialist. A website audit "
                    "cannot establish whether AI assistants recommend a brand; do not claim it.",
                    f"BUSINESS\n{business_brief(s)}\n\nORGANIZATION MARKUP\n{str(merged)[:1500]}\n\nPAGES\n{digest_pages(s, 8, 700, prefer='about|team|home|service')}",
                    tier="fast", ctx=r.llm, purpose="geo analysis", max_tokens=4000)
                t["summary"] = f"{len(out.findings)} findings ({res.provider}:{res.model})"
                return out, f"{res.provider}:{res.model}"
            except LLMUnavailable as e:
                t["summary"] = f"LLM unavailable: {str(e)[:120]}"
                await r.warn("AI entity analysis skipped: no model available.")
                return None, None

    mentions, (analysis, model) = await asyncio.gather(mentions_search(), entity_analysis())
    if "grounded_search" in s.availability and s.availability["grounded_search"]["status"] == "available":
        await r.finding(FindingDraft(check_id="third_party_mentions", category="geo",
            kind="opportunity" if len(mentions) < 5 else "issue",
            title=f"{len(mentions)} third-party source(s) surfaced by grounded search for the brand",
            severity="medium" if len(mentions) < 3 else "info", confidence=0.6,
            affected_url=s.crawl.get("final_root_url"), evidence_type="provider_measurement",
            evidence={"type": "grounded_search", "description": "Sources attached by Google Search grounding to a single query at investigation time. Not exhaustive and varies between runs.", "data": {"sources": mentions[:12]}},
            business_impact="Generative engines lean on third-party sources; few independent mentions limits citation potential.",
            recommended_action="Build consistent profiles and earn mentions on reputable directories and industry publications.", effort="medium"))

    if analysis:
        await save_ai_findings(r, s, analysis.findings, "geo", "geo_ai", model or "")

    return AgentOutput(
        summary=f"Entity markup {'found' if orgs else 'missing'}; {len(variants)} brand spellings; {len(mentions)} third-party sources.",
        data={"organization_markup": {k: (v if not isinstance(v, (dict, list)) else str(v)[:300]) for k, v in merged.items()},
              "missing_org_fields": missing_fields, "same_as": same_as, "brand_variants": dict(variants),
              "ai_crawlers": robots.get("ai_crawlers"), "llms_txt": llms, "third_party_sources": mentions[:15],
              "entity_summary": analysis.one_line_entity_summary if analysis else None,
              "citation_opportunities": analysis.citation_opportunities if analysis else [],
              "limitation": "Readiness signals only. Actual AI-assistant visibility is measured separately in the AI Visibility module."},
        pages_checked=len(html), partial=analysis is None,
    )
