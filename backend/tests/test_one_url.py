"""One-URL start: POST /investigations with only a URL, business details inferred from the site, and a full offline
audit run (fake crawl, no LLM, fake Google results) that completes with SERP data available or unavailable."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.agents import competitor as competitor_agent
from app.agents import crawler_agent, local as local_agent, technical
from app.agents import serp as serp_agent
from app.agents.base import AgentOutput, AgentReporter, SharedState, domain_placeholder
from app.agents.orchestrator import Orchestrator, _inv_input, site_details
from app.api.routes import investigations as inv_routes
from app.core.db import SessionLocal
from app.models import AgentRun, Client, Competitor, Finding, Investigation, InvestigationEvent
from tests.conftest import Agent
from tests.test_serp_agents import FakeEmitter, FakeSerp, owner, page  # noqa: F401  (owner: module-private tenant)

SITE = "https://example.com/"


@pytest.fixture
def no_enqueue(monkeypatch):
    jobs = []

    async def fake_enqueue(kind, ref_id, ws=None, max_attempts=2):
        jobs.append((kind, ref_id))
        return uuid.uuid4().hex
    monkeypatch.setattr(inv_routes, "enqueue", fake_enqueue)
    return jobs


# ---------------------------------------------------------------- creation
def test_domain_placeholder():
    assert domain_placeholder("https://www.Example.com/path?q=1") == "example.com"
    assert domain_placeholder("http://shop.example.co.in:8080/") == "shop.example.co.in"


async def test_create_with_only_a_url(owner: Agent, no_enqueue):
    r = await owner.c.post("/investigations", json={"url": "example.com"})
    assert r.status_code == 200, r.text
    inv = r.json()
    assert inv["business_name"] == "example.com" and inv["url"] == SITE
    assert inv["language"] is None and inv["depth"] == "standard"
    assert set(inv["modules"]) >= {"serp", "keywords", "competitors", "local_seo"}
    assert no_enqueue == [("investigation", inv["id"])]
    async with SessionLocal() as db:
        cl = await db.get(Client, inv["client_id"])
    assert cl and cl.name == "example.com" and cl.workspace_id == owner.ws


async def test_existing_callers_and_blank_names_still_work(owner: Agent, no_enqueue):
    r = await owner.c.post("/investigations", json={"url": "https://example.org/", "business_name": "Example Org",
                                                     "language": "English", "city": "Pune"})
    assert r.status_code == 200 and r.json()["business_name"] == "Example Org" and r.json()["language"] == "English"
    r = await owner.c.post("/investigations", json={"url": "https://www.iana.org/", "business_name": "   "})
    assert r.status_code == 200 and r.json()["business_name"] == "iana.org"
    assert (await owner.c.post("/investigations", json={"business_name": "No URL"})).status_code == 422


async def test_one_url_reuses_the_client_for_the_same_site(owner: Agent, no_enqueue):
    cid = (await owner.c.post("/clients", json={"name": "Example Net Ltd", "website": "https://www.example.net/"})).json()["id"]
    r = await owner.c.post("/investigations", json={"url": "https://example.net/"})
    assert r.status_code == 200 and r.json()["client_id"] == cid
    async with SessionLocal() as db:
        assert (await db.get(Client, cid)).name == "Example Net Ltd"


# ---------------------------------------------------------------- inference
def test_site_details_read_from_markup_and_lang():
    s = SharedState(inv=_inv_input(Investigation(id="i", workspace_id="w", url=SITE, business_name="example.com",
                                                 service_areas=[], services=[], products=[], competitors=[], modules=[])))
    s.pages = [page(SITE)]
    d = site_details(s)
    assert d["name"] == ("Acme Plumbing", "schema.org Organization name")
    assert d["city"][0] == "Pune" and d["country"][0] == "India" and d["language"][0] == "English"


async def test_orchestrator_infers_and_persists_business_details(owner: Agent, no_enqueue):
    inv_id = (await owner.c.post("/investigations", json={"url": SITE})).json()["id"]
    o = Orchestrator(inv_id)
    async with SessionLocal() as db:
        inv = await db.get(Investigation, inv_id)
        o.state = SharedState(inv=_inv_input(inv))
    o.emitter = FakeEmitter()
    o.state.pages = [page(SITE)]
    o.state.business_context = {"summary": "Plumbers.", "offerings": ["Plumbing", "Drain cleaning"], "industry": "Plumbing",
                                "business_name": "Acme (AI guess)", "city": "Mumbai", "language": "Hindi"}
    await o.infer_details(AgentReporter("orchestrator", o.emitter, o.state))
    async with SessionLocal() as db:
        inv = await db.get(Investigation, inv_id)
        cl = await db.get(Client, inv.client_id)
    # markup wins over the AI guess; the AI context fills what the markup does not state
    assert (inv.business_name, inv.city, inv.country, inv.language, inv.industry) == \
        ("Acme Plumbing", "Pune", "India", "English", "Plumbing")
    assert inv.services == ["Plumbing", "Drain cleaning"]
    assert cl.name == "Acme Plumbing" and cl.city == "Pune"
    assert o.state.inv.business_name == "Acme Plumbing"
    ev = [p for t, a, p in o.emitter.events if t == "investigation.details_inferred"]
    assert ev and ev[0]["text"] == "Inferred business details from the site"
    assert ev[0]["fields"]["business_name"]["source"] == "schema.org Organization name"
    assert o.state.business_context["inferred"]["industry"]["source"] == "AI business context"


async def test_provided_details_are_never_overwritten(owner: Agent, no_enqueue):
    inv_id = (await owner.c.post("/investigations", json={"url": SITE, "business_name": "Given Name", "city": "Delhi",
                                                          "language": "English", "industry": "Trades"})).json()["id"]
    o = Orchestrator(inv_id)
    async with SessionLocal() as db:
        o.state = SharedState(inv=_inv_input(await db.get(Investigation, inv_id)))
    o.emitter = FakeEmitter()
    o.state.pages = [page(SITE)]
    o.state.business_context = {"offerings": [], "industry": "Plumbing"}
    await o.infer_details(AgentReporter("orchestrator", o.emitter, o.state))
    async with SessionLocal() as db:
        inv = await db.get(Investigation, inv_id)
    assert (inv.business_name, inv.city, inv.industry, inv.language, inv.country) == ("Given Name", "Delhi", "Trades", "English", "India")


# ---------------------------------------------------------------- full offline audit run
def offline(monkeypatch, serp: FakeSerp | None):
    """Patch every external dependency of an audit: crawl, LLMs, PageSpeed, geocoding, Places, competitor crawls,
    PDF rendering and Google results. Returns nothing; the run is fully deterministic and offline."""
    import app.integrations.grounded_search as gs
    import app.llm.router as router
    import app.reports.service as reports
    from app.integrations.pagespeed import ProviderUnavailable
    from app.integrations.places import PlacesNotConfigured
    from app.llm.router import LLMUnavailable

    async def fake_crawl(r, s, cancelled):
        await r.status("working", "fake crawl")
        s.pages = [page(SITE), page(SITE + "drain-cleaning", depth=1)]
        s.known_urls = [p["url"] for p in s.pages]
        s.crawl = {"final_root_url": SITE, "robots": {"exists": True, "ai_crawlers": {}}, "sitemap": {"url_count": 2},
                   "link_checks": [], "site_checks": {}, "errors": [], "discovered_not_crawled": 0}
        return AgentOutput(summary="2 pages", data=dict(s.crawl), pages_checked=2)

    async def no_llm(*a, **k):
        raise LLMUnavailable("offline test")

    async def no_psi(*a, **k):
        raise ProviderUnavailable("offline test")

    async def no_geo(q):
        return None

    async def no_places(*a, **k):
        raise PlacesNotConfigured("offline test")

    class NoCrawl:
        def __init__(self, *a, **k):
            pass

        async def run(self):
            raise RuntimeError("offline test")

    async def no_pdf(rep_id):
        return {"pages": 0, "bytes": 0}

    monkeypatch.setattr(crawler_agent, "run", fake_crawl)
    monkeypatch.setattr(router, "complete", no_llm)
    monkeypatch.setattr(gs, "complete", no_llm)
    monkeypatch.setattr(technical, "run_pagespeed", no_psi)
    monkeypatch.setattr(local_agent, "geocode", no_geo)
    monkeypatch.setattr(local_agent, "places_text_search", no_places)
    monkeypatch.setattr(competitor_agent, "SiteCrawler", NoCrawl)
    monkeypatch.setattr(reports, "render_report_pdf", no_pdf)
    monkeypatch.setattr(serp_agent, "serp_enabled", lambda: serp is not None)
    monkeypatch.setattr(serp_agent, "audit_cap", lambda d: 3)
    if serp is not None:
        monkeypatch.setattr(serp_agent, "serp_search", serp)


async def _run(owner: Agent, body: dict) -> tuple[Investigation, dict[str, AgentRun]]:
    r = await owner.c.post("/investigations", json=body)
    assert r.status_code == 200, r.text
    inv_id = r.json()["id"]
    status = await Orchestrator(inv_id).run()
    async with SessionLocal() as db:
        inv = await db.get(Investigation, inv_id)
        runs = {x.agent_key: x for x in (await db.scalars(select(AgentRun).where(AgentRun.investigation_id == inv_id))).all()}
    assert status in ("completed", "partially_completed"), (status, inv.error)
    return inv, runs


async def test_audit_completes_when_serp_is_unavailable(owner: Agent, no_enqueue, monkeypatch):
    offline(monkeypatch, None)
    inv, runs = await _run(owner, {"url": SITE})
    serp = runs["serp"].output["data"]
    assert runs["serp"].status == "completed" and serp["status"] == "unavailable" and "not configured" in serp["reason"]
    assert runs["keywords"].output["data"]["status"] == "unavailable"
    assert all(runs[k].status == "completed" for k in ("technical", "content", "local", "competitor", "aeo", "geo", "strategist"))
    assert inv.data_availability["serp"]["status"] == "unavailable"
    assert inv.business_name == "Acme Plumbing" and inv.city == "Pune"  # inferred from the site during the run
    async with SessionLocal() as db:
        warned = (await db.scalars(select(InvestigationEvent).where(InvestigationEvent.investigation_id == inv.id,
                                                                   InvestigationEvent.type == "agent.warning",
                                                                   InvestigationEvent.agent == "serp"))).all()
        inferred = await db.scalar(select(InvestigationEvent).where(InvestigationEvent.investigation_id == inv.id,
                                                                   InvestigationEvent.type == "investigation.details_inferred"))
    assert warned and inferred


async def test_audit_with_fake_google_results_end_to_end(owner: Agent, no_enqueue, monkeypatch):
    fake = FakeSerp()
    offline(monkeypatch, fake)
    inv, runs = await _run(owner, {"url": SITE, "services": ["Plumbing", "Drain cleaning"]})
    serp = runs["serp"].output["data"]
    assert serp["status"] == "available" and len(serp["queries"]) == 3 == len(fake.calls)
    assert [q["query"] for q in serp["queries"]][:2] == ["Plumbing in Pune", "Acme Plumbing"]  # city + name inferred first
    kw = runs["keywords"].output["data"]
    assert kw["status"] == "available" and kw["keywords"] and all(k["volume"] is None for k in kw["keywords"])
    assert runs["strategist"].output["data"]["search_visibility"]["status"] == "available"
    assert runs["local"].output["data"]["local_pack"]["status"] == "available"
    async with SessionLocal() as db:
        comps = (await db.scalars(select(Competitor).where(Competitor.investigation_id == inv.id))).all()
        fs = (await db.scalars(select(Finding).where(Finding.investigation_id == inv.id, Finding.agent_key == "keywords"))).all()
    assert comps and all(c.source == "serp" for c in comps)
    assert fs and all(f.evidence_type == "provider_measurement" for f in fs)
    body = (await owner.c.get(f"/investigations/{inv.id}/serp")).json()
    assert body["serp"]["status"] == "available" and body["keywords"]["status"] == "available"
    detail = (await owner.c.get(f"/investigations/{inv.id}")).json()
    assert {"serp", "keywords"} <= {a["agent_key"] for a in detail["agents"]}
