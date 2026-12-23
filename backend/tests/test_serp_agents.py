"""SERP Intelligence, SERP-based competitor discovery, keyword research, local pack and the /serp endpoint.

Every Google result here comes from a deterministic fake `serp_search`; no SerpApi call is ever made.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.agents import competitor as competitor_agent
from app.agents import keywords as keywords_agent
from app.agents import local as local_agent
from app.agents import serp as serp_agent
from app.agents.base import AgentReporter, InvestigationInput, SharedState
from app.core.db import SessionLocal
from app.crawler.parse import parse_page
from app.integrations import serpapi
from app.integrations.serpapi import SerpBudgetExceeded, SerpResult, SerpUnavailable
from app.models import AgentRun, Competitor, Finding, Investigation, SerpSnapshot
from tests.conftest import Agent, register

OWN = "acmeplumbing.in"
FETCHED = "2026-12-20T09:30:00+00:00"


# ---------------------------------------------------------------- tenants
async def _drop_tenant(a: Agent) -> None:
    from sqlalchemy import delete

    from app.models import User, Workspace, WorkspaceMember
    async with SessionLocal() as db:
        uid = a.me["user"]["id"]
        await db.execute(delete(Workspace).where(Workspace.created_by == uid))
        await db.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id == uid))
        await db.execute(delete(User).where(User.id == uid))
        await db.commit()


@pytest.fixture
async def owner() -> Agent:
    """A tenant private to this module. Its address is outside the shared session clean-up pattern, so a parallel
    test session finishing cannot delete it mid-test; it is removed here instead."""
    a = await register("SERP Owner", email=f"serp-{uuid.uuid4().hex[:12]}@example.com")
    yield a
    await a.c.aclose()
    await _drop_tenant(a)


@pytest.fixture
async def other_owner() -> Agent:
    a = await register("SERP Other", email=f"serp-{uuid.uuid4().hex[:12]}@example.com")
    yield a
    await a.c.aclose()
    await _drop_tenant(a)


# ---------------------------------------------------------------- fake Google
def organic(*rows: tuple[str, str, str]) -> list[dict]:
    return [{"position": i + 1, "domain": d, "title": t, "snippet": sn, "link": f"https://{d}/{uuid.uuid4().hex[:4]}",
             "displayed_link": None} for i, (d, t, sn) in enumerate(rows)]


def result(query: str, rows: list[dict], *, pack: list[dict] | None = None, paa: list[str] | None = None,
           related: list[str] | None = None, featured: dict | None = None, cached: bool = False) -> SerpResult:
    feats = [f for f, on in (("local_pack", pack), ("people_also_ask", paa), ("related_searches", related),
                             ("answer_box", featured)) if on]
    return SerpResult.model_validate({
        "query": query, "engine": "google", "gl": "in", "hl": "en", "location": None, "fetched_at": FETCHED,
        "cached": cached, "source": "SerpApi · Google", "snapshot_id": None, "organic": rows,
        "local_pack": [{"position": i + 1, **p} for i, p in enumerate(pack or [])],
        "featured_snippet": featured,
        "people_also_ask": [{"question": q, "snippet": None, "link": f"https://pipefix.in/faq#{i}", "domain": "pipefix.in"}
                            for i, q in enumerate(paa or [])],
        "related_searches": related or [], "features": feats, "total_results": 1000,
    })


def world(query: str) -> SerpResult:
    q = query.lower()
    if q == "acme plumbing":
        return result(query, organic(("facebook.com", "Acme Plumbing - Facebook", "Acme Plumbing Pune"),
                                     (OWN, "Acme Plumbing | Plumbers in Pune", "Plumbing services")))
    if q.startswith("plumbing in pune"):
        return result(query, organic(
            ("justdial.com", "Top 10 Plumbers in Pune - Justdial", "Find plumbers"),
            ("pipefix.in", "PipeFix Plumbing Services Pune | PipeFix", "Expert plumbing and pipe repair in Pune"),
            ("sulekha.com", "Plumbing services in Pune - Sulekha", "Hire plumbers"),
            ("quickplumb.co.in", "Quick Plumb - Plumbers in Pune", "Emergency plumbing team"),
            ("facebook.com", "Pune Plumbers group", "Plumbing community"),
            (OWN, "Acme Plumbing | Plumbers in Pune", "Leak repair"),
            ("pune.gov.in", "Pune Municipal Corporation plumbing licence", "Plumbing licence"),
            ("en.wikipedia.org", "Plumbing - Wikipedia", "Plumbing is any system"),
            ("bestlists.com", "10 Best Plumbers in Pune (2026)", "Our list of plumbing companies"),
            ("cakeshop.in", "Cake Shop Pune | Fresh cakes", "Birthday cakes delivered")),
            pack=[{"title": "Acme Plumbing", "website": f"https://www.{OWN}/", "rating": 4.6, "reviews": 31},
                  {"title": "PipeFix", "website": "https://pipefix.in/", "rating": 4.4, "reviews": 120}],
            paa=["How much does a plumber cost in Pune?", "What does a plumber do?"],
            related=["plumber near me", "best plumbing company in pune", "pipefix vs quick plumb"])
    if q.startswith("drain cleaning in pune"):
        return result(query, organic(
            ("drainpros.in", "Drain Cleaning Pune - DrainPros", "Drain cleaning and unblocking"),
            ("pipefix.in", "Drain cleaning | PipeFix", "Blocked drain service"),
            ("justdial.com", "Drain Cleaning Services in Pune", "Listings"),
            ("cakeshop.in", "Cakes for every occasion | Cake Shop", "Order cakes"),
            ("oneoff-site.com", "Drain cleaning tips", "Blog about drains"),
            ("quickplumb.co.in", "Drain unblocking - Quick Plumb", "Drain cleaning")),
            pack=[{"title": "DrainPros", "website": "https://drainpros.in/", "rating": 4.8, "reviews": 64},
                  {"title": "PipeFix", "website": "https://pipefix.in/", "rating": 4.4, "reviews": 120}],
            paa=["How do you clean a blocked drain?", "How much does drain cleaning cost?"],
            featured={"type": "paragraph", "title": "Drain cleaning", "link": "https://drainpros.in/how",
                      "domain": "drainpros.in", "snippet": "Drain cleaning removes blockages."})
    return result(query, organic(
        ("pipefix.in", f"{query.title()} | PipeFix", "Plumbing experts"),
        ("youtube.com", "How to fix a heater", "Video"),
        ("quickplumb.co.in", "Quick Plumb plumbing and repair", "Water heater repair and plumbing"),
        ("indiamart.com", "Water heater repair", "Suppliers"),
        ("heaterhub.in", "Water Heater Repair Pune - HeaterHub", "Geyser repair")))


class FakeSerp:
    def __init__(self, delay: float = 0.0, fail: dict[str, Exception] | None = None):
        self.calls: list[dict] = []
        self.active = 0
        self.max_active = 0
        self.delay = delay
        self.fail = fail or {}

    async def __call__(self, query: str, *, location=None, gl=None, hl=None, num=10, ctx=None):
        self.calls.append({"query": query, "gl": gl, "hl": hl, "ctx": ctx})
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delay)
            if query.lower() in self.fail:
                raise self.fail[query.lower()]
            return world(query)
        finally:
            self.active -= 1


class FakeEmitter:
    def __init__(self):
        self.events: list[tuple[str, str | None, dict]] = []

    async def emit(self, type_: str, agent: str | None = None, **payload: Any) -> dict:
        self.events.append((type_, agent, payload))
        return {}


@pytest.fixture
def fake_serp(monkeypatch):
    f = FakeSerp(delay=0.02)
    monkeypatch.setattr(serp_agent, "serp_search", f)
    monkeypatch.setattr(serp_agent, "serp_enabled", lambda: True)
    monkeypatch.setattr(serp_agent, "audit_cap", lambda depth: {"quick": 3, "standard": 8, "deep": 14}[depth])

    async def credits(inv_id):
        return len(f.calls)
    monkeypatch.setattr(serpapi, "credits_used", credits)
    return f


# ---------------------------------------------------------------- state helpers
HOME = """<!doctype html><html lang="en-IN"><head><title>Acme Plumbing | Plumbers in Pune</title>
<meta name="description" content="Plumbers in Pune.">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"LocalBusiness","name":"Acme Plumbing",
"telephone":"+91 98765 43210","address":{"@type":"PostalAddress","addressLocality":"Pune","addressCountry":"IN"}}</script>
</head><body><main><h1>Plumbing in Pune</h1><p>We fix leaks, drains and water heaters across Pune.</p>
<a href="/drain-cleaning">Drain cleaning</a></main></body></html>"""


def page(url: str, html: str = HOME, depth: int = 0) -> dict:
    return {"url": url, "depth": depth, "source": "crawler", "final_url": url, "status_code": 200, "content_type": "text/html",
            "response_ms": 120, "bytes": len(html), **parse_page(url, html, {})}


def make_state(inv_id: str = "x" * 32, ws: str = "w" * 32, **over) -> SharedState:
    base = dict(id=inv_id, workspace_id=ws, client_id=None, url=f"https://{OWN}/", business_name="Acme Plumbing",
                industry="Plumbing", business_type=None, country="India", city="Pune", service_areas=["Pimpri"],
                language="English", services=["Plumbing", "Drain cleaning", "Water heater repair"], products=[],
                target_audience=None, competitors=[], objective=None, conversion_goal=None, modules=[], depth="standard")
    base.update(over)
    s = SharedState(inv=InvestigationInput(**base))
    s.pages = [page(f"https://{OWN}/"), page(f"https://{OWN}/drain-cleaning", depth=1)]
    s.crawl = {"final_root_url": f"https://{OWN}/"}
    s.known_urls = [p["url"] for p in s.pages]
    s.outputs["content"] = {"data": {"services": [{"service": "Plumbing", "url": f"https://{OWN}/"},
                                                  {"service": "Drain cleaning", "url": f"https://{OWN}/drain-cleaning"},
                                                  {"service": "Water heater repair", "url": None}]}}
    return s


async def make_inv(owner: Agent, **fields) -> str:
    async with SessionLocal() as db:
        inv = Investigation(**{"workspace_id": owner.ws, "url": f"https://{OWN}/", "business_name": "Acme Plumbing",
                               "status": "running", "created_by": owner.me["user"]["id"], **fields})
        db.add(inv)
        await db.commit()
        return inv.id


def reporter(key: str, s: SharedState) -> tuple[AgentReporter, FakeEmitter]:
    em = FakeEmitter()
    return AgentReporter(key, em, s), em


# ---------------------------------------------------------------- query planning
def test_query_plan_is_prioritised_deduplicated_and_capped():
    s = make_state()
    plan = serp_agent.plan_queries(s, 8)
    qs = [p["query"] for p in plan]
    assert len(plan) == 8
    assert qs[0] == "Plumbing in Pune" and plan[0]["kind"] == "local"
    assert qs[1] == "Acme Plumbing" and plan[1]["kind"] == "brand"
    assert "Drain cleaning in Pune" in qs and "Water heater repair in Pune" in qs
    assert "Plumbing company Pune" in qs and "Plumbing in Pimpri" in qs
    norm = [serp_agent.norm_query(q) for q in qs]
    assert len(norm) == len(set(norm))
    assert [p["query"] for p in serp_agent.plan_queries(s, 3)] == qs[:3]
    assert serp_agent.plan_queries(s, 0) == []


def test_query_plan_dedupes_services_from_all_sources_and_skips_generic_labels():
    s = make_state(services=["plumbing ", "PLUMBING"], city=None, service_areas=[])
    s.business_context = {"offerings": ["Plumbing", "Home", "Services", "Bathroom fitting"]}
    s.outputs["content"] = {"data": {"services": [{"service": "Plumbing", "url": None}]}}
    assert serp_agent.services_from_evidence(s) == ["plumbing", "Bathroom fitting"]
    qs = [p["query"] for p in serp_agent.plan_queries(s, 14)]
    assert qs[:3] == ["plumbing", "Acme Plumbing", "Bathroom fitting"]
    assert all(p["kind"] != "local" for p in serp_agent.plan_queries(s, 14))


def test_brand_query_uses_domain_when_name_is_the_placeholder():
    s = make_state(business_name=OWN)
    plan = serp_agent.plan_queries(s, 8)
    assert next(p for p in plan if p["kind"] == "brand")["query"] == OWN


def test_country_and_language_codes():
    assert serp_agent.gl_for("India") == "in" and serp_agent.gl_for("GB") == "uk" and serp_agent.gl_for(None) is None
    assert serp_agent.hl_for("English") == "en" and serp_agent.hl_for("en-IN") == "en" and serp_agent.hl_for("") is None


# ---------------------------------------------------------------- SERP agent run
async def test_serp_agent_runs_queries_concurrently_and_reports_contract_shape(owner: Agent, fake_serp):
    inv_id = await make_inv(owner)
    s = make_state(inv_id, owner.ws)
    r, em = reporter("serp", s)
    out = await serp_agent.run(r, s)
    d = out.data
    assert d["status"] == "available" and d["reason"] is None and d["source"] == "SerpApi · Google"
    assert d["collected_at"] == FETCHED and d["gl"] == "in" and d["hl"] == "en" and d["location"] == "Pune, India"
    assert d["credits_used"] == 8 and d["cache_hits"] == 0
    assert len(d["queries"]) == 8 and fake_serp.max_active > 1, "queries must run concurrently"
    assert fake_serp.max_active <= serp_agent.CONCURRENCY
    q0 = d["queries"][0]
    assert set(q0) >= {"query", "kind", "location", "fetched_at", "cached", "snapshot_id", "own_position", "own_url",
                       "organic_count", "features"}
    assert q0["own_position"] == 6 and q0["own_url"].startswith(f"https://{OWN}/") and q0["organic_count"] == 10
    assert d["local"]["pack_present"] is True and d["local"]["own_in_pack"] is True
    assert "Plumbing in Pune" in d["local"]["queries"]
    # SerpContext carries the audit's tenant and agent
    ctx = fake_serp.calls[0]["ctx"]
    assert (ctx.workspace_id, ctx.investigation_id, ctx.agent_key) == (owner.ws, inv_id, "serp")
    # one real tool event pair per query, with the query details
    done = [p for t, a, p in em.events if t == "agent.tool_completed" and p.get("tool") == "serpapi_google"]
    assert len(done) == 8 and all("query" in p and "organic_count" in p and "cached" in p for p in done)
    assert done[0]["own_position"] in (6, None)
    # shared with the other agents
    assert s.serp["status"] == "available" and len(s.serp_results()) == 8 and s.serp["own_domain"] == OWN
    # brand query: facebook ranks above the site -> provider-measured finding with the SERP as evidence
    async with SessionLocal() as db:
        f = await db.scalar(select(Finding).where(Finding.investigation_id == inv_id, Finding.check_id == "serp_brand_not_first"))
    assert f and f.evidence_type == "provider_measurement" and f.validated
    assert f.evidence["source"] == "SerpApi · Google" and f.evidence["data"]["own_position"] == 2


async def test_serp_unavailable_when_not_configured(monkeypatch):
    called = []
    monkeypatch.setattr(serp_agent, "serp_enabled", lambda: False)
    monkeypatch.setattr(serp_agent, "serp_search", lambda *a, **k: called.append(a))
    s = make_state()
    r, em = reporter("serp", s)
    out = await serp_agent.run(r, s)
    assert out.data["status"] == "unavailable" and "not configured" in out.data["reason"]
    assert out.data["queries"] == [] and out.data["credits_used"] == 0 and out.data["local"]["pack_present"] is False
    assert not called and s.serp["status"] == "unavailable" and s.serp_results() == []
    assert any(t == "agent.warning" for t, _, _ in em.events)
    assert s.availability["serp"]["status"] == "unavailable"


async def test_serp_budget_exceeded_keeps_completed_results(owner: Agent, monkeypatch):
    f = FakeSerp(fail={"water heater repair in pune": SerpBudgetExceeded("Per-audit SerpApi cap reached (3)")})
    monkeypatch.setattr(serp_agent, "serp_search", f)
    monkeypatch.setattr(serp_agent, "serp_enabled", lambda: True)
    monkeypatch.setattr(serp_agent, "audit_cap", lambda d: 8)
    inv_id = await make_inv(owner)
    s = make_state(inv_id, owner.ws)
    out = await serp_agent.run(reporter("serp", s)[0], s)
    assert out.data["status"] == "available" and "cap reached" in out.data["reason"]
    assert out.partial and out.data["failed_queries"]
    assert "Water heater repair in Pune" not in [q["query"] for q in out.data["queries"]]


async def test_serp_all_queries_failing_is_unavailable_with_reason(monkeypatch):
    async def down(*a, **k):
        raise SerpUnavailable("SerpApi did not respond (timeout)")
    monkeypatch.setattr(serp_agent, "serp_search", down)
    monkeypatch.setattr(serp_agent, "serp_enabled", lambda: True)
    monkeypatch.setattr(serp_agent, "audit_cap", lambda d: 3)
    s = make_state()
    out = await serp_agent.run(reporter("serp", s)[0], s)
    assert out.data["status"] == "unavailable" and "timeout" in out.data["reason"]


# ---------------------------------------------------------------- competitor discovery
async def _serp_state(fake: FakeSerp, **over) -> SharedState:
    s = make_state(**over)
    items = []
    for q in serp_agent.plan_queries(s, 8):
        items.append({**q, "result": serp_agent.as_dict(await fake(q["query"]))})
    s.serp = {"status": "available", "own_domain": OWN, "collected_at": FETCHED, "results": items}
    return s


def test_non_competitor_sites_are_excluded_on_whole_labels():
    for host in ("justdial.com", "m.facebook.com", "en.wikipedia.org", "pune.gov.in", "iitb.ac.in", "mit.edu",
                 "www.youtube.com", "amazon.in", "timesofindia.indiatimes.com", "x.com", "maps.google.com"):
        assert competitor_agent.is_non_competitor(host), host
    for host in ("pipefix.in", "sangita-clinic.com", "boxplumbing.com", "pineapple-plumbing.com", "fedex-plumbers.in"):
        assert not competitor_agent.is_non_competitor(host), host


async def test_serp_competitors_filtered_ranked_and_capped():
    s = await _serp_state(FakeSerp())
    comps = competitor_agent.serp_candidates(s.serp_results(), OWN, serp_agent.services_from_evidence(s), "Acme Plumbing", "Pune")
    doms = [c["domain"] for c in comps]
    assert doms[0] == "pipefix.in", doms  # most shared visibility first
    assert "quickplumb.co.in" in doms
    excluded = {OWN, "justdial.com", "sulekha.com", "facebook.com", "pune.gov.in", "en.wikipedia.org", "youtube.com",
                "indiamart.com", "bestlists.com", "cakeshop.in", "oneoff-site.com"}
    assert not excluded & set(doms), set(doms) & excluded
    rel = [c["relevance"] for c in comps]
    assert rel == sorted(rel, reverse=True) and all(0 < x <= 1 for x in rel)
    all_domains = {o["domain"] for x in s.serp_results() if x["kind"] != "brand" for o in x["result"]["organic"]}
    assert len(comps) <= len(all_domains - {OWN}) // 3, "most ranking domains are not competitors"
    assert set(doms) == {"pipefix.in", "quickplumb.co.in", "heaterhub.in", "drainpros.in"}
    top = comps[0]
    assert top["classification"] == "direct" and 0 < top["confidence"] <= 1
    assert top["shared_queries"][0]["position"] <= top["shared_queries"][-1]["position"]
    assert all({"query", "position", "url"} <= set(q) for q in top["shared_queries"])
    assert len(competitor_agent.serp_candidates(s.serp_results(), OWN, ["plumbing"], limit=2)) == 2


async def test_competitor_agent_stores_serp_rows_keeps_user_supplied_and_skips_grounded(owner: Agent, monkeypatch):
    grounded = []

    async def no_grounded(*a, **k):
        grounded.append(1)
        return []

    class FakeCrawler:
        def __init__(self, url, **kw):
            self.url = url

        async def run(self):
            raise RuntimeError("offline")

    monkeypatch.setattr(competitor_agent, "_discover", no_grounded)
    monkeypatch.setattr(competitor_agent, "SiteCrawler", FakeCrawler)
    inv_id = await make_inv(owner)
    s = await _serp_state(FakeSerp(), id=inv_id, workspace_id=owner.ws, competitors=["https://quickplumb.co.in", "rival.example.com"])
    out = await competitor_agent.run(reporter("competitor", s)[0], s)
    assert not grounded, "grounded search is only a fallback when SERP data is unavailable"
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Competitor).where(Competitor.investigation_id == inv_id).order_by(Competitor.created_at))).all()
    by = {r.website: r for r in rows}
    assert by["https://quickplumb.co.in/"].source == "user_supplied"
    assert by["https://quickplumb.co.in/"].evidence["type"] == "serp"  # SERP evidence attached to the agency's competitor
    # rows saved in one transaction can share created_at, so order by the stored relevance, not insertion time
    serp_rows = sorted((r for r in rows if r.source == "serp"), key=lambda r: -(r.evidence or {}).get("relevance", 0))
    assert serp_rows and serp_rows[0].website == "https://pipefix.in/"
    ev = serp_rows[0].evidence
    assert ev["type"] == "serp" and ev["source"] == "SerpApi · Google" and ev["collected_at"] == FETCHED
    assert ev["classification"] in ("direct", "indirect") and 0 <= ev["relevance"] <= 1 and ev["shared_queries"]
    assert len(rows) <= competitor_agent.MAX_COMPETITORS
    assert out.data["discovery"] == "serp"


async def test_competitor_falls_back_to_grounded_search_when_serp_unavailable(owner: Agent, monkeypatch):
    grounded = []

    async def fake_grounded(r, s, own):
        grounded.append(own)
        return [{"name": "Rival", "website": "rival-plumbers.in", "evidence": {"type": "grounded_search"}}]

    class FakeCrawler:
        def __init__(self, url, **kw):
            pass

        async def run(self):
            raise RuntimeError("offline")

    monkeypatch.setattr(competitor_agent, "_discover", fake_grounded)
    monkeypatch.setattr(competitor_agent, "SiteCrawler", FakeCrawler)
    inv_id = await make_inv(owner)
    s = make_state(inv_id, owner.ws)
    s.serp = {"status": "unavailable", "reason": "SerpApi is not configured", "results": []}
    out = await competitor_agent.run(reporter("competitor", s)[0], s)
    assert grounded and out.data["discovery"] == "grounded_search"
    assert [c["source"] for c in out.data["competitors"]] == ["grounded_search"]


# ---------------------------------------------------------------- keywords
def test_intent_rules():
    places, brands = ["Pune"], ["Acme Plumbing", "acmeplumbing"]
    c = keywords_agent.classify_intent
    assert c("plumber near me", places=places, brands=brands) == "local"
    assert c("plumbing in pune", places=places, brands=brands) == "local"
    assert c("acme plumbing reviews", places=places, brands=brands) == "navigational"
    assert c("plumber cost per hour", places=places, brands=brands) == "transactional"
    assert c("what does a plumber do?", places=places, brands=brands) == "informational"
    assert c("best plumbing company", places=places, brands=brands) == "commercial"
    assert c("copper pipes", places=places, brands=brands) is None


async def test_keywords_from_paa_related_titles_and_services_with_opportunities(owner: Agent, monkeypatch):
    from app.llm.router import LLMUnavailable

    async def no_llm(*a, **k):
        raise LLMUnavailable("test")
    monkeypatch.setattr(keywords_agent, "structured", no_llm)
    inv_id = await make_inv(owner)
    s = await _serp_state(FakeSerp(), id=inv_id, workspace_id=owner.ws)
    out = await keywords_agent.run(reporter("keywords", s)[0], s)
    d = out.data
    assert d["status"] == "available" and d["reason"] is None
    kws = {k["keyword"]: k for k in d["keywords"]}
    assert kws["How much does a plumber cost in Pune?"]["source"] == "people_also_ask"
    assert kws["How much does a plumber cost in Pune?"]["intent"] == "local"
    assert kws["What does a plumber do?"]["intent"] == "informational"
    assert kws["plumber near me"]["source"] == "related_search" and kws["plumber near me"]["intent"] == "local"
    assert kws["pipefix plumbing services pune"]["source"] == "serp_title"
    assert kws["Drain cleaning in Pune"]["source"] == "site_service"
    assert not any("justdial" in k or "10 best" in k for k in kws), "directory / listicle titles are not keywords"
    for k in d["keywords"]:
        assert k["volume"] is None and k["volume_note"] == "No search-volume data source connected"
        assert k["intent"] in keywords_agent.INTENTS and k["opportunity"] in ("high", "medium", "low") and k["opportunity_reason"]
        assert set(k["observed"]) == {"ranking_domains", "directories", "own_position", "features"}
        assert k["long_tail"] == (len(k["keyword"].split()) >= 4)
    dc = kws["Drain cleaning in Pune"]
    assert dc["observed"]["own_position"] is None and dc["opportunity"] == "high"
    assert kws["Plumbing in Pune"]["observed"]["own_position"] == 6
    assert kws["Plumbing in Pune"]["observed"]["directories"] >= 3
    order = [k["opportunity"] for k in d["keywords"]]
    assert order == sorted(order, key={"high": 0, "medium": 1, "low": 2}.get)
    # content opportunities, each backed by evidence from the SERP (titles/snippets/questions only)
    fmts = {o["format"] for o in d["content_opportunities"]}
    assert {"faq", "guide", "comparison"} <= fmts
    for o in d["content_opportunities"]:
        assert o["evidence"] and all(e["type"] in ("people_also_ask", "related_search", "featured_snippet", "competitor_title")
                                     and e["query"] for e in o["evidence"])
    snip = next(o for o in d["content_opportunities"] if o["format"] == "guide")
    assert snip["evidence"][0]["type"] == "featured_snippet" and "drainpros.in" in snip["rationale"]
    # not ranking for a service search -> provider-measured finding with the SERP as evidence
    async with SessionLocal() as db:
        fs = (await db.scalars(select(Finding).where(Finding.investigation_id == inv_id, Finding.agent_key == "keywords"))).all()
    nr = [f for f in fs if f.check_id.startswith("serp_not_top10_")]
    assert nr and all(f.evidence_type == "provider_measurement" for f in nr)
    drain = next(f for f in nr if "Drain cleaning in Pune" in f.title)
    assert drain.category == "local_seo" and drain.affected_url == f"https://{OWN}/drain-cleaning"
    assert drain.evidence["data"]["top_results"][0]["domain"] == "drainpros.in" and drain.evidence["collected_at"] == FETCHED
    assert not any("Plumbing in Pune" in f.title for f in nr), "the site ranks #6 there"


async def test_keywords_unavailable_without_serp():
    s = make_state()
    s.serp = {"status": "unavailable", "reason": "SerpApi is not configured"}
    out = await keywords_agent.run(reporter("keywords", s)[0], s)
    assert out.data == {"status": "unavailable", "reason": "SerpApi is not configured", "keywords": [], "content_opportunities": []}


# ---------------------------------------------------------------- local pack
async def test_local_pack_summary_is_labelled_and_detects_presence():
    s = await _serp_state(FakeSerp())
    pack = local_agent.local_pack_summary(s)
    assert pack["status"] == "available" and "not Google Business Profile" in pack["label"]
    by = {q["query"]: q for q in pack["queries"]}
    assert by["Plumbing in Pune"]["own_in_pack"] is True
    assert by["Drain cleaning in Pune"]["pack_present"] and by["Drain cleaning in Pune"]["own_in_pack"] is False
    assert by["Drain cleaning in Pune"]["results"][0] == {"position": 1, "title": "DrainPros", "rating": 4.8, "reviews": 64,
                                                          "type": None, "address": None, "website_domain": "drainpros.in"}
    assert pack["pack_present"] is True and pack["own_in_pack"] is True
    s.serp = {"status": "unavailable", "reason": "off"}
    assert local_agent.local_pack_summary(s)["status"] == "unavailable"


async def test_local_agent_reports_missing_from_pack(owner: Agent, monkeypatch):
    from app.integrations.places import PlacesNotConfigured

    async def no_geo(q):
        return None

    async def no_places(*a, **k):
        raise PlacesNotConfigured("no key")
    monkeypatch.setattr(local_agent, "geocode", no_geo)
    monkeypatch.setattr(local_agent, "places_text_search", no_places)
    inv_id = await make_inv(owner)
    s = await _serp_state(FakeSerp(), id=inv_id, workspace_id=owner.ws)
    out = await local_agent.run(reporter("local", s)[0], s)
    assert out.data["local_pack"]["status"] == "available"
    async with SessionLocal() as db:
        f = await db.scalar(select(Finding).where(Finding.investigation_id == inv_id, Finding.check_id == "serp_not_in_local_pack"))
    assert f and "Drain cleaning in Pune" in f.title and f.evidence_type == "provider_measurement"
    assert "not Google Business Profile" in f.evidence["description"]


# ---------------------------------------------------------------- /investigations/{id}/serp
async def test_serp_endpoint_shape_and_tenant_isolation(owner: Agent, other_owner: Agent):
    inv_id = await make_inv(owner)
    async with SessionLocal() as db:
        db.add(AgentRun(investigation_id=inv_id, agent_key="serp", status="completed",
                        output={"summary": "x", "data": {"status": "available", "reason": None, "source": "SerpApi · Google",
                                                         "collected_at": FETCHED, "queries": []}}))
        db.add(AgentRun(investigation_id=inv_id, agent_key="keywords", status="skipped"))
        db.add(Competitor(investigation_id=inv_id, workspace_id=owner.ws, name="PipeFix", website="https://pipefix.in/", source="serp",
                          reason="Ranks", evidence={"type": "serp", "relevance": 0.8, "confidence": 0.7, "classification": "direct",
                                                    "shared_queries": [{"query": "plumbing in pune", "position": 2, "url": "https://pipefix.in/a"}],
                                                    "source": "SerpApi · Google", "collected_at": FETCHED}))
        db.add(Competitor(investigation_id=inv_id, workspace_id=owner.ws, name="Mine", website="https://www.mine.in/", source="user_supplied",
                          reason="Brief", evidence={"type": "user_supplied"}))
        res = serp_agent.as_dict(world("plumbing in pune")) | {"search_parameters": {"api_key": "SECRET"}}
        db.add(SerpSnapshot(workspace_id=owner.ws, investigation_id=inv_id, agent_key="serp", query="plumbing in pune",
                            gl="in", hl="en", location=None, result=res, cached=False))
        await db.commit()
    r = await owner.c.get(f"/investigations/{inv_id}/serp")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"serp", "keywords", "competitors", "snapshots"}
    assert body["serp"]["status"] == "available"
    assert body["keywords"]["status"] == "not_run"
    pf = next(c for c in body["competitors"] if c["domain"] == "pipefix.in")
    assert {k: pf[k] for k in ("source", "relevance", "confidence", "classification", "collected_at")} == \
        {"source": "serp", "relevance": 0.8, "confidence": 0.7, "classification": "direct", "collected_at": FETCHED}
    assert pf["shared_queries"][0]["position"] == 2 and set(pf) >= {"id", "name", "website", "reason"}
    mine = next(c for c in body["competitors"] if c["source"] == "user_supplied")
    assert mine["domain"] == "mine.in" and mine["shared_queries"] == [] and mine["relevance"] is None
    snap = body["snapshots"][0]
    assert set(snap) >= {"id", "query", "location", "fetched_at", "cached", "result"}
    assert snap["result"]["organic"][0]["domain"] == "justdial.com" and "SECRET" not in r.text
    # another tenant sees nothing
    assert (await other_owner.c.get(f"/investigations/{inv_id}/serp")).status_code == 404
    assert (await owner.c.get(f"/investigations/{uuid.uuid4().hex}/serp")).status_code == 404


async def test_serp_endpoint_not_run_state(owner: Agent):
    inv_id = await make_inv(owner)
    body = (await owner.c.get(f"/investigations/{inv_id}/serp")).json()
    assert body["serp"]["status"] == "not_run" and body["keywords"]["status"] == "not_run"
    assert body["competitors"] == [] and body["snapshots"] == []


# ---------------------------------------------------------------- report sections
async def test_report_renders_search_sections_with_source_and_unavailable_state(owner: Agent, fake_serp, monkeypatch):
    from app.reports import service as reports

    inv_id = await make_inv(owner, status="completed")
    s = make_state(inv_id, owner.ws)
    serp_out = await serp_agent.run(reporter("serp", s)[0], s)
    from app.llm.router import LLMUnavailable

    async def no_llm(*a, **k):
        raise LLMUnavailable("test")
    monkeypatch.setattr(keywords_agent, "structured", no_llm)
    kw_out = await keywords_agent.run(reporter("keywords", s)[0], s)
    async with SessionLocal() as db:
        db.add(AgentRun(investigation_id=inv_id, agent_key="serp", status="completed", output=serp_out.model_dump(mode="json")))
        db.add(AgentRun(investigation_id=inv_id, agent_key="keywords", status="completed", output=kw_out.model_dump(mode="json")))
        await db.commit()
    rep_id = await reports.create_report_record(inv_id)
    html = reports.env.get_template("report.html").render(**await reports.report_context(rep_id))
    assert "Google search visibility" in html and "Keyword &amp; content opportunities" in html
    assert "SerpApi · Google, collected 20 Dec 2026" in html
    assert "Drain cleaning in Pune" in html and "No search-volume data source connected" in html

    inv2 = await make_inv(owner, status="completed")
    async with SessionLocal() as db:
        un = serp_agent.unavailable("SerpApi is not configured", "in", "en", None)
        db.add(AgentRun(investigation_id=inv2, agent_key="serp", status="completed", output={"summary": "x", "data": un}))
        await db.commit()
    html2 = reports.env.get_template("report.html").render(**await reports.report_context(await reports.create_report_record(inv2)))
    assert "Google search visibility was not measured for this audit — SerpApi is not configured" in html2
