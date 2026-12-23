"""Keyword Research agent: keywords discovered in this audit's real Google results, with intent and observed competition.

Sources are only what Google showed: People-also-ask questions, related searches, titles of ranking competitor pages
and the site's own services (paired with the searches that were run for them). No search-volume or difficulty data
is connected, so none is reported: every keyword carries `volume: None` and a note saying why.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.competitor import DIRECTORY_DOMAINS, LISTICLE, is_non_competitor, semantic_match, topic_terms
from app.agents.serp import SOURCE, brand_name, is_own, norm_query, services_from_evidence
from app.llm.router import LLMUnavailable, structured

KEY = "keywords"
VOLUME_NOTE = "No search-volume data source connected"
MAX_KEYWORDS = 40
MAX_OPPORTUNITIES = 8
INTENTS = ("commercial", "informational", "navigational", "transactional", "local")

QUESTION = re.compile(r"^(what|how|why|when|where|which|who|whom|whose|is|are|can|could|does|do|did|should|will|would|"
                      r"was|were|has|have)\b|\?$", re.I)
INFO = re.compile(r"\b(guide|tips|ideas|meaning|definition|examples?|tutorial|learn|course|checklist|benefits|types of|"
                  r"difference between|vs\.?|versus|explained)\b", re.I)
TRANSACTIONAL = re.compile(r"\b(buy|hire|book|booking|order|price|prices|pricing|cost|costs|quote|quotation|cheap|"
                           r"affordable|rates?|fees?|charges|package|packages|subscription|free trial|discount)\b", re.I)
COMMERCIAL = re.compile(r"\b(best|top|company|companies|agency|agencies|firm|firms|services?|providers?|consultants?|"
                        r"experts?|specialists?|contractors?|reviews?|compare|comparison|alternatives?|vs)\b", re.I)
NEAR = re.compile(r"\bnear( me|by)?\b", re.I)
NAV = re.compile(r"\b(login|log in|sign in|official site|website|contact number|phone number|customer care|address)\b", re.I)


class _IntentItem(BaseModel):
    keyword: str
    intent: Literal["commercial", "informational", "navigational", "transactional", "local"]


class _IntentBatch(BaseModel):
    items: list[_IntentItem]


def classify_intent(kw: str, *, places: list[str], brands: list[str]) -> str | None:
    """Rule-based search intent. Returns None when no rule applies (ambiguous)."""
    k = kw.lower().strip()
    if any(b and len(b) > 2 and b.lower() in k for b in brands) or NAV.search(k):
        return "navigational"
    if NEAR.search(k) or any(p and re.search(rf"\b{re.escape(p.lower())}\b", k) for p in places):
        return "local"
    if TRANSACTIONAL.search(k):
        return "transactional"
    if QUESTION.search(k) or INFO.search(k):
        return "informational"
    if COMMERCIAL.search(k):
        return "commercial"
    return None


def title_phrase(title: str) -> str | None:
    """The leading descriptive segment of a result title (never page body text)."""
    seg = re.split(r"\s+[|\-–—:·]\s+|\s*\|\s*", title or "")[0].strip(" .")
    words = seg.split()
    if not (2 <= len(words) <= 8) or LISTICLE.search(seg) or len(seg) > 70:
        return None
    return re.sub(r"\s+", " ", seg.lower())


def observed(result: dict[str, Any], own: str) -> dict[str, Any]:
    organic = result.get("organic") or []
    pos = next((o.get("position") for o in organic if is_own(o.get("domain"), own)), None)
    return {"ranking_domains": [o.get("domain") for o in organic[:5] if o.get("domain")],
            "directories": sum(1 for o in organic[:10] if o.get("domain") and is_non_competitor(o["domain"])
                               and not is_own(o["domain"], own)),
            "own_position": pos, "features": list(result.get("features") or [])}


def score_opportunity(kw: dict[str, Any], relevant: bool) -> tuple[str, str]:
    ob = kw["observed"]
    pos = ob["own_position"]
    reasons, pts = [], 0
    if not relevant:
        return "low", "Not clearly tied to the services found on the site"
    if pos is None:
        pts += 2
        reasons.append("site not in Google's top results for the originating search")
    elif pos > 3:
        pts += 1
        reasons.append(f"site ranks #{pos}, below the top 3")
    else:
        return "low", f"Site already ranks #{pos} for the originating search"
    if ob["directories"] >= 3:
        pts += 1
        reasons.append(f"{ob['directories']} of the top results are directories or platforms, a sign a focused page can compete")
    if kw["intent"] in ("commercial", "transactional", "local"):
        pts += 1
        reasons.append(f"{kw['intent']} intent")
    if kw["source"] == "site_service":
        pts += 1
        reasons.append("a service the business offers")
    if kw["source"] in ("people_also_ask", "related_search"):
        reasons.append("Google itself suggested this " + ("question" if kw["source"] == "people_also_ask" else "search"))
        pts += 1 if kw["source"] == "people_also_ask" else 0
    level = "high" if pts >= 4 else "medium" if pts >= 2 else "low"
    text = "; ".join(reasons)
    return level, text[:1].upper() + text[1:]


def extract_keywords(s: SharedState) -> list[dict[str, Any]]:
    """Every keyword with its source and originating query (deduplicated, original order = priority)."""
    own = s.serp.get("own_domain") or ""
    results = s.serp_results()
    services = services_from_evidence(s)
    city = s.inv.city or ""
    raw: list[tuple[str, str, dict[str, Any]]] = []  # (keyword, source, serp item)
    by_service = {}
    for x in results:
        if x.get("service"):
            by_service.setdefault(norm_query(x["service"]), x)
    for sv in services:  # the site's own services, observed through the search run for them
        item = by_service.get(norm_query(sv)) or next((x for x in results if norm_query(sv) in norm_query(x["query"])), None)
        if item:
            raw.append((item["query"] if item["kind"] in ("local", "service") else sv, "site_service", item))
    for x in results:
        if x["kind"] == "brand":
            continue
        for q in x["result"].get("people_also_ask") or []:
            if q.get("question"):
                raw.append((q["question"], "people_also_ask", x))
        for rs in x["result"].get("related_searches") or []:
            raw.append((rs if isinstance(rs, str) else (rs.get("query") or ""), "related_search", x))
    for x in results:
        if x["kind"] == "brand":
            continue
        for o in (x["result"].get("organic") or [])[:6]:
            d = o.get("domain") or ""
            if not d or is_own(d, own) or is_non_competitor(d) or DIRECTORY_DOMAINS.search(d):
                continue
            ph = title_phrase(o.get("title") or "")
            if ph:
                raw.append((ph, "serp_title", x))
    out, seen = [], set()
    terms = topic_terms(services + [x["query"] for x in results if x["kind"] != "brand"], exclude=[city, brand_name(s) or ""])
    for kw, src, item in raw:
        k = re.sub(r"\s+", " ", (kw or "").strip()).strip(" ?.") + ("?" if (kw or "").strip().endswith("?") else "")
        n = norm_query(k)
        if not n or n in seen or len(n) < 3 or len(k) > 120:
            continue
        seen.add(n)
        rec = {"keyword": k, "intent": None, "source": src, "query": item["query"], "long_tail": len(n.split()) >= 4,
               "observed": observed(item["result"], own), "opportunity": "low", "opportunity_reason": "",
               "volume": None, "volume_note": VOLUME_NOTE, "_relevant": src == "site_service" or semantic_match(k, terms)}
        out.append(rec)
    return out[:MAX_KEYWORDS]


def content_opportunities(s: SharedState) -> list[dict[str, Any]]:
    own = s.serp.get("own_domain") or ""
    results = [x for x in s.serp_results() if x["kind"] != "brand"]
    city = s.inv.city or ""
    mapped = {norm_query(m.get("service") or ""): m.get("url") for m in
              (s.outputs.get("content") or {}).get("data", {}).get("services", []) or []}
    opps: list[dict[str, Any]] = []

    def ev(type_: str, text: str, query: str, url: str | None = None) -> dict[str, Any]:
        return {"type": type_, "text": (text or "")[:300], "query": query, "url": url}

    def comp_titles(x: dict, n: int = 3) -> list[dict]:
        return [ev("competitor_title", o.get("title") or "", x["query"], o.get("link"))
                for o in (x["result"].get("organic") or [])[:8]
                if o.get("domain") and not is_own(o["domain"], own) and not is_non_competitor(o["domain"]) and o.get("title")][:n]

    # 1. FAQ blocks from People-also-ask, grouped by the service search they came from
    for x in results:
        paa = [q for q in x["result"].get("people_also_ask") or [] if q.get("question")]
        if len(paa) >= 2:
            topic = x.get("service") or x["query"]
            opps.append({"title": f"Answer the questions Google shows for “{x['query']}”", "format": "faq",
                         "rationale": f"Google lists {len(paa)} People-also-ask questions for this search; a concise FAQ on the "
                                      f"{topic} page answers them directly.",
                         "evidence": [ev("people_also_ask", q["question"], x["query"], q.get("link")) for q in paa[:6]]})
    # 2. featured snippets held by another site
    for x in results:
        fs = x["result"].get("featured_snippet")
        if fs and fs.get("domain") and not is_own(fs["domain"], own):
            opps.append({"title": f"Compete for the featured answer on “{x['query']}”", "format": "guide",
                         "rationale": f"Google shows a featured {fs.get('type') or 'snippet'} from {fs['domain']}; a clear, "
                                      "well-structured answer on the site can compete for it.",
                         "evidence": [ev("featured_snippet", fs.get("title") or fs.get("snippet") or "", x["query"], fs.get("link"))]})
    # 3. location pages for local searches where the site is absent
    for x in results:
        if x["kind"] == "local" and not any(is_own(o.get("domain"), own) for o in x["result"].get("organic") or []):
            loc = x.get("location") or city
            svc = x.get("service") or x["query"]
            titles = comp_titles(x)
            if titles:
                opps.append({"title": f"{svc.title()} in {loc} page" if loc else f"{svc.title()} page", "format": "location_page",
                             "rationale": f"The site is not in Google's top results for “{x['query']}” while these pages are; "
                                          "a genuinely local page (clients, areas, specifics) gives the search a match.",
                             "evidence": titles})
    # 4. comparison content from related searches
    for x in results:
        comp = [rs for rs in x["result"].get("related_searches") or [] if isinstance(rs, str) and re.search(r"\b(vs|versus|best|compare|alternatives?)\b", rs, re.I)]
        if comp:
            opps.append({"title": f"Comparison guide: {comp[0]}", "format": "comparison",
                         "rationale": "Google suggests comparison searches around this service; a fair comparison page answers them.",
                         "evidence": [ev("related_search", rs, x["query"]) for rs in comp[:4]]})
    # 5. service pages missing for services Google was searched for
    for x in results:
        svc = x.get("service")
        if svc and not mapped.get(norm_query(svc)) and norm_query(svc) in mapped and not any(is_own(o.get("domain"), own) for o in x["result"].get("organic") or []):
            titles = comp_titles(x)
            if titles:
                opps.append({"title": f"Dedicated {svc} service page", "format": "service_page",
                             "rationale": f"The site has no dedicated page for {svc} and does not appear for “{x['query']}”; "
                                          "ranking competitors each have one.", "evidence": titles})
    out, seen = [], set()
    order = {"service_page": 0, "location_page": 1, "faq": 2, "guide": 3, "comparison": 4}
    for o in sorted(opps, key=lambda o: order.get(o["format"], 9)):
        k = norm_query(o["title"])
        if k not in seen:
            seen.add(k)
            out.append(o)
    return out[:MAX_OPPORTUNITIES]


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    if s.serp.get("status") != "available":
        reason = s.serp.get("reason") or "SERP Intelligence did not run for this audit"
        await r.warn(f"Keyword research needs this audit's Google results; none are available ({reason[:160]}).")
        return AgentOutput(summary=f"Keyword research unavailable: {reason[:200]}",
                           data={"status": "unavailable", "reason": reason, "keywords": [], "content_opportunities": []})
    inv = s.inv
    own = s.serp.get("own_domain") or ""
    collected = s.serp.get("collected_at")
    results = s.serp_results()
    await r.status("working", f"Extracting keywords from {len(results)} Google result pages (People also ask, related searches, "
                              "competitor titles, site services)")
    async with r.tool("serp_keyword_extraction", "People also ask, related searches, competitor titles, site services") as t:
        kws = extract_keywords(s)
        t["summary"] = f"{len(kws)} keywords discovered " + json.dumps({src: sum(1 for k in kws if k["source"] == src) for src in
                                                                        ("site_service", "people_also_ask", "related_search", "serp_title")})
    places = [p for p in [inv.city, *inv.service_areas] if p]
    brands = [b for b in [brand_name(s), own.split(".")[0] if own else None] if b]
    for k in kws:
        k["intent"] = classify_intent(k["keyword"], places=places, brands=brands)
    ambiguous = [k for k in kws if k["intent"] is None]
    if ambiguous:
        async with r.tool("llm_intent_classification", f"{len(ambiguous)} keywords no rule could classify") as t:
            try:
                batch, res = await structured(
                    _IntentBatch, "Classify the search intent of each keyword as one of: commercial, informational, "
                    "navigational, transactional, local. Return every keyword exactly as given.",
                    json.dumps([k["keyword"] for k in ambiguous]), tier="fast", ctx=r.llm, purpose="keyword intent", max_tokens=1500)
                got = {norm_query(i.keyword): i.intent for i in batch.items}
                for k in ambiguous:
                    k["intent"] = got.get(norm_query(k["keyword"]))
                t["summary"] = f"{sum(1 for k in ambiguous if k['intent'])} classified ({res.provider}:{res.model})"
            except LLMUnavailable as e:
                t["summary"] = f"LLM unavailable: {str(e)[:100]}; defaulting to commercial"
    for k in kws:
        k["intent"] = k["intent"] or "commercial"
        k["opportunity"], k["opportunity_reason"] = score_opportunity(k, k.pop("_relevant"))
    rank = {"high": 0, "medium": 1, "low": 2}
    kws.sort(key=lambda k: rank[k["opportunity"]])
    opps = content_opportunities(s)

    # findings: not ranking for the business's own service searches (provider measurement, SERP as evidence)
    missing = [x for x in results if x["kind"] in ("local", "service") and
               not any(is_own(o.get("domain"), own) for o in x["result"].get("organic") or [])]
    for x in missing[:5]:
        res = x["result"]
        svc_url = s.find_known_page(x["service"]) if x.get("service") else None
        await r.finding(FindingDraft(
            check_id=f"serp_not_top10_{norm_query(x['query']).replace(' ', '_')[:60]}",
            category="local_seo" if x["kind"] == "local" else "content", kind="opportunity",
            title=f"Not ranking in Google's first-page results for “{x['query']}”",
            severity="medium" if x is missing[0] else "low", confidence=0.85,
            affected_url=svc_url or s.crawl.get("final_root_url") or inv.url, evidence_type="provider_measurement",
            evidence={"type": "serp", "source": SOURCE, "collected_at": res.get("fetched_at") or collected,
                      "description": f"Google organic results for “{x['query']}” collected via {SOURCE} on "
                                     f"{(res.get('fetched_at') or collected or '')[:10]}; {own} is not among them.",
                      "data": {"query": x["query"], "own_position": None, "snapshot_id": res.get("snapshot_id"),
                               "local_pack": bool(res.get("local_pack")), "features": res.get("features") or [],
                               "top_results": [{"position": o.get("position"), "domain": o.get("domain"), "title": o.get("title"),
                                                "link": o.get("link")} for o in (res.get("organic") or [])[:5]]}},
            business_impact="People searching for this service do not find the business in Google's first page of results.",
            recommended_action=(f"Strengthen {svc_url} for this search (title, H1, local specifics, proof, FAQs)" if svc_url else
                                "Create a focused page for this service and location with real specifics, proof and FAQs")
                               + "; link to it from the homepage and related pages.", effort="medium"))
    paa_total = sum(1 for k in kws if k["source"] == "people_also_ask")
    high = [k for k in kws if k["opportunity"] == "high"]
    await r.message("strategist", f"{len(kws)} keywords discovered from Google ({len(high)} high opportunity), "
                    f"{len(opps)} content opportunities; not in the top results for {len(missing)} of "
                    f"{len([x for x in results if x['kind'] in ('local', 'service')])} service searches.", kind="handoff",
                    data={"high": [k["keyword"] for k in high[:8]]})
    return AgentOutput(
        summary=(f"{len(kws)} keywords discovered ({len(high)} high opportunity, {paa_total} from People also ask), "
                 f"{len(opps)} content opportunities."),
        data={"status": "available", "reason": None, "source": SOURCE, "collected_at": collected, "keywords": kws,
              "content_opportunities": opps,
              "note": "Discovered from Google results for this audit's searches. Search volume and difficulty are not "
                      "measured (no keyword-volume provider connected)."},
    )
