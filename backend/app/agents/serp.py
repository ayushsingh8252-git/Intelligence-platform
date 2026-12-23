"""SERP Intelligence agent: real Google results (via SerpApi) for the business's own services, brand and places.

Plans a prioritised, de-duplicated query set from site evidence (services mapped by the content agent, offerings in
the business context, the brief's services, brand and city / service areas), caps it to the per-audit budget, runs
the searches concurrently and shares the normalized snapshots with the competitor, keyword, local and AEO agents.
When SerpApi is not configured, over budget or failing, the agent reports an honest "unavailable" state and every
other agent continues without SERP evidence.
"""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState, domain_placeholder
from app.core.db import SessionLocal
from app.integrations.serpapi import (
    SerpBudgetExceeded, SerpContext, SerpError, SerpNotConfigured, audit_cap, domain_of, serp_enabled, serp_search,
)

KEY = "serp"
SOURCE = "SerpApi · Google"
CONCURRENCY = 3
UNAVAILABLE_NOTE = "No SERP data was collected for this audit; search visibility, SERP competitors and discovered keywords are not reported."

COUNTRY_GL = {
    "india": "in", "united states": "us", "usa": "us", "us": "us", "united kingdom": "uk", "uk": "uk", "england": "uk",
    "australia": "au", "canada": "ca", "new zealand": "nz", "ireland": "ie", "singapore": "sg", "united arab emirates": "ae",
    "uae": "ae", "south africa": "za", "germany": "de", "france": "fr", "spain": "es", "italy": "it", "netherlands": "nl",
    "malaysia": "my", "philippines": "ph", "indonesia": "id", "pakistan": "pk", "bangladesh": "bd", "sri lanka": "lk",
    "nepal": "np", "saudi arabia": "sa", "qatar": "qa", "kenya": "ke", "nigeria": "ng", "brazil": "br", "mexico": "mx",
}
LANGUAGE_HL = {"english": "en", "hindi": "hi", "spanish": "es", "french": "fr", "german": "de", "italian": "it",
               "portuguese": "pt", "dutch": "nl", "arabic": "ar", "marathi": "mr", "tamil": "ta", "telugu": "te",
               "bengali": "bn", "gujarati": "gu", "kannada": "kn", "malayalam": "ml", "punjabi": "pa", "urdu": "ur"}
GENERIC = re.compile(r"^(home|homepage|services?|products?|solutions?|about( us)?|contact( us)?|blog|news|faq|other|more|"
                     r"all services|our services|pricing|careers?|portfolio|gallery|testimonials?)$", re.I)


def norm_query(q: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s&+-]", " ", (q or "").lower())).strip()


def gl_for(country: str | None) -> str | None:
    c = (country or "").strip().lower()
    if not c:
        return None
    if len(c) == 2 and c.isalpha():
        return "uk" if c == "gb" else c
    return COUNTRY_GL.get(c)


def hl_for(language: str | None) -> str | None:
    lang = (language or "").strip().lower()
    if not lang:
        return None
    if len(lang) == 2 and lang.isalpha():
        return lang
    if re.match(r"^[a-z]{2}[-_]", lang):
        return lang[:2]
    return LANGUAGE_HL.get(lang)


def _clean_service(sv: str) -> str | None:
    t = re.sub(r"\s+", " ", re.sub(r"[|•·:;()\[\]\"“”]+", " ", sv or "")).strip(" -–,.")
    if not t or len(t) < 3 or len(t) > 60 or len(t.split()) > 6 or GENERIC.match(t):
        return None
    return t


def services_from_evidence(s: SharedState) -> list[str]:
    """Services in priority order: mapped by the content agent (with a page first), the business context, the brief."""
    mapped = (s.outputs.get("content") or {}).get("data", {}).get("services", []) or []
    with_page = [m.get("service") for m in mapped if m.get("url")]
    without = [m.get("service") for m in mapped if not m.get("url")]
    ordered = [*s.inv.services, *with_page, *(s.business_context or {}).get("offerings", []), *without]
    out, seen = [], set()
    for sv in ordered:
        c = _clean_service(sv if isinstance(sv, str) else "")
        if c and norm_query(c) not in seen:
            seen.add(norm_query(c))
            out.append(c)
    return out[:8]


def brand_name(s: SharedState) -> str | None:
    name = (s.inv.business_name or "").strip()
    if not name or name == domain_placeholder(s.inv.url):
        return None
    return name


def plan_queries(s: SharedState, cap: int) -> list[dict[str, Any]]:
    """Prioritised, de-duplicated query plan from site evidence, capped to `cap` searches."""
    services = services_from_evidence(s)
    city = (s.inv.city or "").strip()
    areas = [a.strip() for a in s.inv.service_areas if a and a.strip() and a.strip().lower() != city.lower()][:3]
    brand = brand_name(s)
    own = domain_of(s.crawl.get("final_root_url") or s.inv.url)
    cand: list[dict[str, Any]] = []

    def add(q: str, kind: str, location: str | None = None, service: str | None = None) -> None:
        cand.append({"query": re.sub(r"\s+", " ", q).strip(), "kind": kind, "location": location, "service": service})

    first, rest = services[:1], services[1:]
    # 1. the main service where the business operates (or nationally without a city)
    for sv in first:
        if city:
            add(f"{sv} in {city}", "local", city, sv)
        else:
            add(sv, "service", None, sv)
    # 2. the brand itself (navigational: does the site own its name?)
    add(brand or own, "brand", city or None)
    # 3. the other services, local first
    for sv in rest[:3]:
        if city:
            add(f"{sv} in {city}", "local", city, sv)
        else:
            add(sv, "service", None, sv)
    # 4. commercial "company" variant of the main service, and the main service in each service area
    for sv in first:
        add(f"{sv} company {city}" if city else f"best {sv} company", "service", city or None, sv)
        for a in areas:
            add(f"{sv} in {a}", "local", a, sv)
    # 5. remaining services, their company variants, a question query
    for sv in rest[3:]:
        add(f"{sv} in {city}" if city else sv, "local" if city else "service", city or None, sv)
    for sv in rest[:3]:
        add(f"{sv} company {city}" if city else f"best {sv} company", "service", city or None, sv)
    for sv in first:
        add(f"how much does {sv} cost" + (f" in {city}" if city else ""), "question", city or None, sv)
    if not services and s.inv.industry:
        add(f"{s.inv.industry} in {city}" if city else s.inv.industry, "local" if city else "service", city or None, s.inv.industry)

    out, seen = [], set()
    for c in cand:
        k = norm_query(c["query"])
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(c)
    return out[:max(0, cap)]


def as_dict(res: Any) -> dict[str, Any]:
    if hasattr(res, "model_dump"):
        return res.model_dump(mode="json")
    return dict(res)


def is_own(domain: str | None, own: str) -> bool:
    d = (domain or "").lower().removeprefix("www.")
    return bool(d and own and (d == own or d.endswith("." + own)))


def own_rank(result: dict[str, Any], own: str) -> tuple[int | None, str | None]:
    for o in result.get("organic") or []:
        if is_own(o.get("domain") or domain_of(o.get("link") or ""), own):
            return o.get("position"), o.get("link")
    return None, None


def own_in_pack(result: dict[str, Any], own: str, brand: str | None) -> bool:
    b = norm_query(brand or "")
    for p in result.get("local_pack") or []:
        if p.get("website") and is_own(domain_of(p["website"]), own):
            return True
        if b and len(b) > 3 and b in norm_query(p.get("title") or ""):
            return True
    return False


def query_row(item: dict[str, Any], own: str) -> dict[str, Any]:
    res = item["result"]
    pos, url = own_rank(res, own)
    return {"query": item["query"], "kind": item["kind"], "location": item.get("location"), "service": item.get("service"),
            "fetched_at": res.get("fetched_at"), "cached": bool(res.get("cached")), "snapshot_id": res.get("snapshot_id"),
            "own_position": pos, "own_url": url, "organic_count": len(res.get("organic") or []),
            "features": list(res.get("features") or [])}


def local_summary(items: list[dict[str, Any]], own: str, brand: str | None) -> dict[str, Any]:
    local = [x for x in items if x["kind"] == "local"]
    with_pack = [x for x in local if x["result"].get("local_pack")]
    return {"queries": [x["query"] for x in local], "pack_present": bool(with_pack),
            "own_in_pack": (any(own_in_pack(x["result"], own, brand) for x in with_pack) if with_pack else None)}


def unavailable(reason: str, gl: str | None, hl: str | None, location: str | None) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason, "source": SOURCE, "collected_at": None, "credits_used": 0,
            "cache_hits": 0, "gl": gl or "", "hl": hl or "", "location": location, "queries": [],
            "local": {"queries": [], "pack_present": False, "own_in_pack": None}, "note": UNAVAILABLE_NOTE}


async def restore(s: SharedState, data: dict[str, Any]) -> None:
    """Rebuild the shared SERP state from persisted snapshots after a checkpoint restore."""
    if data.get("status") != "available":
        s.serp = {"status": data.get("status", "unavailable"), "reason": data.get("reason"), "results": []}
        return
    from app.models import SerpSnapshot
    ids = [q["snapshot_id"] for q in data.get("queries", []) if q.get("snapshot_id")]
    rows = {}
    if ids:
        async with SessionLocal() as db:
            rows = {x.id: x for x in (await db.scalars(select(SerpSnapshot).where(SerpSnapshot.id.in_(ids),
                                                                                  SerpSnapshot.workspace_id == s.inv.workspace_id))).all()}
    results = [{"query": q["query"], "kind": q["kind"], "location": q.get("location"), "service": q.get("service"),
                "result": rows[q["snapshot_id"]].result}
               for q in data.get("queries", []) if q.get("snapshot_id") in rows]
    s.serp = {"status": "available" if results else "unavailable", "reason": data.get("reason") if results else
              "SERP snapshots from the interrupted run could not be restored", "own_domain": domain_of(s.crawl.get("final_root_url") or s.inv.url),
              "collected_at": data.get("collected_at"), "results": results}


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    inv = s.inv
    own = domain_of(s.crawl.get("final_root_url") or inv.url)
    gl, hl = gl_for(inv.country), hl_for(inv.language)
    market = ", ".join(x for x in [inv.city, inv.country] if x) or None
    brand = brand_name(s)

    def give_up(reason: str) -> AgentOutput:
        s.serp = {"status": "unavailable", "reason": reason, "own_domain": own, "results": []}
        s.mark("serp", "unavailable", reason)
        return AgentOutput(summary=f"SERP data unavailable: {reason}", data=unavailable(reason, gl, hl, market))

    if not serp_enabled():
        reason = "SerpApi is not configured (no API key, or SERP collection is switched off in settings)."
        await r.warn(f"Google SERP data unavailable — {reason} Other agents continue without it.")
        return give_up(reason)

    cap = audit_cap(inv.depth)
    plan = plan_queries(s, cap)
    if not plan:
        reason = "No services, brand or industry could be read from the site to build search queries."
        await r.warn(reason)
        return give_up(reason)
    await r.status("working", f"Searching Google for {len(plan)} queries built from the site's services"
                   + (f" and {inv.city}" if inv.city else "") + f" (budget {cap} per {inv.depth} audit)")
    await r.message("orchestrator", "Query plan: " + "; ".join(f"“{q['query']}” ({q['kind']})" for q in plan), kind="plan",
                    data={"queries": [{"query": q["query"], "kind": q["kind"]} for q in plan], "cap": cap})

    sem = asyncio.Semaphore(CONCURRENCY)
    stop: dict[str, str] = {}

    async def one(q: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            if stop:
                return {**q, "error": stop["reason"], "skipped": True}
            if "serpapi_google" not in r.tools_used:
                r.tools_used.append("serpapi_google")
            await r.emitter.emit("agent.tool_started", KEY, tool="serpapi_google", detail=f"“{q['query']}”",
                                 query=q["query"], location=q.get("location"), kind=q["kind"])
            t0 = time.perf_counter()
            try:
                res = as_dict(await serp_search(q["query"], gl=gl, hl=hl, ctx=SerpContext(
                    workspace_id=inv.workspace_id, investigation_id=inv.id, agent_key=KEY, purpose=f"audit {q['kind']} query")))
            except SerpError as e:
                if isinstance(e, (SerpNotConfigured, SerpBudgetExceeded)):
                    stop.setdefault("reason", str(e))
                await r.emitter.emit("agent.tool_completed", KEY, tool="serpapi_google", ok=False, error=str(e)[:300],
                                     elapsed_ms=int((time.perf_counter() - t0) * 1000), query=q["query"])
                return {**q, "error": str(e)}
            pos, url = own_rank(res, own)
            organic = len(res.get("organic") or [])
            await r.emitter.emit(
                "agent.tool_completed", KEY, tool="serpapi_google", ok=True, elapsed_ms=int((time.perf_counter() - t0) * 1000),
                summary=(f"“{q['query']}”: {organic} organic results, " + (f"site at #{pos}" if pos else "site not in results")
                         + (", local pack shown" if res.get("local_pack") else "") + (" (cached)" if res.get("cached") else "")),
                query=q["query"], location=q.get("location"), cached=bool(res.get("cached")), organic_count=organic,
                own_position=pos, features=list(res.get("features") or []))
            return {**q, "result": res}

    done = await asyncio.gather(*(one(q) for q in plan))
    items = [x for x in done if "result" in x]
    failed = [{"query": x["query"], "reason": x["error"]} for x in done if "error" in x]
    if not items:
        reason = (stop.get("reason") or (failed[0]["reason"] if failed else "No results returned"))
        await r.warn(f"Google SERP data unavailable — {reason}. Other agents continue without it.")
        return give_up(reason)
    if failed:
        await r.warn(f"{len(failed)} of {len(plan)} searches did not complete ({failed[0]['reason'][:120]}); "
                     f"results from the other {len(items)} are used.")

    rows = [query_row(x, own) for x in items]
    collected = max((x["fetched_at"] for x in rows if x.get("fetched_at")), default=datetime.now(timezone.utc).isoformat())
    hits = sum(1 for x in rows if x["cached"])
    s.serp = {"status": "available", "reason": None, "own_domain": own, "collected_at": collected, "results": items}
    s.mark("serp", "available", f"{SOURCE}: {len(items)} searches ({len(items) - hits} live, {hits} from cache)")

    # brand search: the site should own its name
    brand_rows = [x for x in rows if x["kind"] == "brand"]
    if brand and brand_rows and (brand_rows[0]["own_position"] or 99) > 1:
        b = brand_rows[0]
        res = next(x["result"] for x in items if x["query"] == b["query"])
        await r.finding(FindingDraft(
            check_id="serp_brand_not_first", category="geo",
            title=(f"Google does not show the site first for its own name “{b['query']}”" +
                   (f" (position {b['own_position']})" if b["own_position"] else " (not in the top results)")),
            severity="medium" if not b["own_position"] else "low", confidence=0.85,
            affected_url=s.crawl.get("final_root_url") or inv.url, evidence_type="provider_measurement",
            evidence={"type": "serp", "description": f"Google results for the brand query, collected via {SOURCE} on {collected[:10]}.",
                      "source": SOURCE, "collected_at": b["fetched_at"],
                      "data": {"query": b["query"], "own_position": b["own_position"], "snapshot_id": b["snapshot_id"],
                               "top_results": [{"position": o.get("position"), "domain": o.get("domain"), "title": o.get("title"),
                                                "link": o.get("link")} for o in (res.get("organic") or [])[:5]]}},
            business_impact="People searching for the business by name may land on other sites first.",
            recommended_action="Strengthen the brand entity: consistent name in titles and Organization markup, "
                               "a clear About page and consistent profiles that link to the site.", effort="medium"))

    ranked = [x for x in rows if x["own_position"] and x["kind"] != "brand"]
    data = {"status": "available", "reason": (f"Stopped early: {stop['reason']}" if stop else None), "source": SOURCE,
            "collected_at": collected, "credits_used": len(items) - hits, "cache_hits": hits, "gl": gl or "", "hl": hl or "",
            "location": market, "queries": rows, "local": local_summary(items, own, brand)}
    if failed:
        data["failed_queries"] = failed
    try:  # authoritative live-call count from the usage ledger, when the provider exposes it
        from app.integrations.serpapi import credits_used as _credits
        data["credits_used"] = int(await _credits(inv.id))
    except Exception:
        pass
    return AgentOutput(
        summary=(f"{len(items)} Google searches ({hits} cached): site ranks in the top results for {len(ranked)} of "
                 f"{len([x for x in rows if x['kind'] != 'brand'])} service searches."),
        data=data, partial=bool(failed),
    )
