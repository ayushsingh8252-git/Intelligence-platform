"""Voice/text assistant: command parsing, company-name resolution and starting investigations.

No live SerpApi or LLM calls are made: the SerpApi provider, grounded search and the LLM router are replaced
for every test, and the job queue is stubbed so no worker picks anything up.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.api.routes import assistant as A
from app.core.db import SessionLocal
from app.models import Investigation
from tests.conftest import Agent, register


# ------------------------------------------------------------------------------------------- fakes
class FakeSerpError(Exception):
    pass


class FakeNotConfigured(FakeSerpError):
    pass


class FakeSerp:
    """Stands in for app.integrations.serpapi; records every call."""

    SerpError = FakeSerpError

    def __init__(self, organic: list[dict] | None = None, error: Exception | None = None):
        self.organic = organic or []
        self.error = error
        self.calls: list[dict] = []

    @staticmethod
    def SerpContext(workspace_id, investigation_id=None, agent_key=None, purpose=None, max_calls=None):  # noqa: N802
        return SimpleNamespace(workspace_id=workspace_id, investigation_id=investigation_id, agent_key=agent_key,
                               purpose=purpose)

    def serp_enabled(self) -> bool:
        return True

    async def serp_search(self, query, *, location=None, gl=None, hl=None, num=10, ctx=None):
        self.calls.append({"query": query, "ctx": ctx, "num": num})
        if self.error:
            raise self.error
        return SimpleNamespace(organic=[SimpleNamespace(**o) for o in self.organic])


def organic(*links: str) -> list[dict]:
    return [{"position": i + 1, "title": l, "link": l, "domain": A._host(l), "displayed_link": None, "snippet": None}
            for i, l in enumerate(links)]


@pytest.fixture
def queue(monkeypatch):
    jobs: list[tuple] = []

    async def fake_enqueue(kind, ref_id, workspace_id=None, max_attempts=2):
        jobs.append((kind, ref_id, workspace_id))
        return uuid.uuid4().hex

    monkeypatch.setattr("app.api.routes.investigations.enqueue", fake_enqueue)
    return jobs


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Default: SerpApi not configured, grounded search finds nothing, LLM unavailable. Tests override as needed."""
    from app.llm.router import LLMUnavailable

    state = SimpleNamespace(serp=FakeSerp(error=FakeNotConfigured("SerpApi is not configured")), grounded=[], llm=[])

    async def no_grounded(question, ctx, purpose, system=None):
        state.grounded.append(question)
        return SimpleNamespace(text="UNKNOWN", citations=[]), []

    async def no_llm(*a, **k):
        state.llm.append(a)
        raise LLMUnavailable("No LLM provider is configured for this task")

    monkeypatch.setattr(A, "_serp_module", lambda: state.serp)
    monkeypatch.setattr("app.integrations.grounded_search.grounded_search", no_grounded)
    monkeypatch.setattr("app.llm.router.structured", no_llm)
    return state


async def cmd(agent: Agent, text: str):
    return await agent.c.post("/assistant/command", json={"text": text})


# ------------------------------------------------------------------------------------------- parsing (pure)
@pytest.mark.parametrize("text,intent,target,url,depth", [
    ("hey Ayush do the research for XYZ company", "research", "XYZ", None, "standard"),
    ("Hey I ush, research Acme Dental in Pune please", "research", "Acme Dental in Pune", None, "standard"),
    ("hi a yush audit stripe.com", "research", None, "https://stripe.com", "standard"),
    ("ok ayush analyse notion dot so", "research", None, "https://notion.so", "standard"),
    ("research acme dot co dot in", "research", None, "https://acme.co.in", "standard"),
    ("investigate https://example.com/about", "research", None, "https://example.com/about", "standard"),
    ("do a quick audit of zomato", "research", "zomato", None, "quick"),
    ("run a deep seo audit for Tata Motors", "research", "Tata Motors", None, "deep"),
    ("can you look into the company called Blue Bottle Coffee", "research", "Blue Bottle Coffee", None, "standard"),
    ("Ayush, could you check out freshworks website", "research", "freshworks", None, "standard"),
    ("example.com", "research", None, "https://example.com", "standard"),
    ("show me the last investigation", "open", "last", None, "standard"),
    ("open acme investigation", "open", "acme", None, "standard"),
    ("open", "open", "last", None, "standard"),
    ("status", "status", None, None, "standard"),
    ("hey ayush what's running", "status", None, None, "standard"),
    ("check status", "status", None, None, "standard"),
    ("hello there", "unknown", None, None, "standard"),
    ("e.g. this", "unknown", None, None, "standard"),
    ("", "unknown", None, None, "standard"),
])
def test_parse_command(text, intent, target, url, depth):
    p = A.parse_command(text)
    assert (p.intent, p.target, p.url, p.depth) == (intent, target, url, depth)


def test_wake_word_variants_are_stripped():
    for t in ("hey ayush research x", "Hey, Ayush! research x", "ok ayush research x", "hi a yush research x",
              "hey I ush research x", "a yush research x", "Aayush research x"):
        assert A.strip_wake(t) == "research x", t


def test_pick_official_skips_directories_and_prefers_the_brand():
    cands = [(A._host(l), l) for l in ("https://www.justdial.com/acme", "https://en.wikipedia.org/wiki/Acme",
                                       "https://www.linkedin.com/company/acme", "https://acmedental.in/", "https://other.com")]
    assert A.pick_official("Acme Dental", cands) == "https://acmedental.in/"
    # no brand match: the first non-directory organic result wins
    assert A.pick_official("Zeta", [(A._host(l), l) for l in ("https://yelp.com/z", "https://first.com", "https://second.com")]) \
        == "https://first.com/"
    assert A.pick_official("Acme", [("justdial.com", "x"), ("facebook.com", "y")]) is None


# ------------------------------------------------------------------------------------------- API
async def test_url_command_starts_an_investigation_through_the_normal_path(owner: Agent, queue, offline):
    r = await cmd(owner, "hey Ayush, audit example.com")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["action"] == "start_investigation" and d["investigation_id"] and d["needs"] is None
    assert d["url"].startswith("https://example.com")
    assert offline.serp.calls == [] and offline.llm == []  # a URL needs no search and no LLM
    assert queue == [("investigation", d["investigation_id"], owner.ws)]
    async with SessionLocal() as db:
        inv = await db.get(Investigation, d["investigation_id"])
        assert inv.workspace_id == owner.ws and inv.status == "queued" and inv.client_id  # client auto-created/reused
    # same site again while it runs: the existing run is opened, not duplicated
    again = (await cmd(owner, "research example.com")).json()
    assert again["action"] == "open" and again["investigation_id"] == d["investigation_id"]
    assert len(queue) == 1


async def test_company_name_resolves_via_serpapi(owner: Agent, queue, offline):
    offline.serp = FakeSerp(organic=organic("https://www.justdial.com/example-co", "https://en.wikipedia.org/wiki/Example",
                                            "https://www.example.com/", "https://example.org/"))
    d = (await cmd(owner, "Hey Ayush do the research for Example company")).json()
    assert d["action"] == "start_investigation", d
    assert d["url"].startswith("https://example.com") and d["business_name"] == "Example"
    assert d.get("resolved_via") == "serpapi"
    assert len(offline.serp.calls) == 1
    call = offline.serp.calls[0]
    assert call["query"] == "Example official website"
    assert (call["ctx"].workspace_id, call["ctx"].investigation_id, call["ctx"].agent_key) == (owner.ws, None, "assistant")
    assert offline.grounded == []
    async with SessionLocal() as db:
        inv = await db.get(Investigation, d["investigation_id"])
        assert inv.business_name == "Example" and inv.depth == "standard"


async def test_falls_back_to_grounded_search_when_serpapi_is_unavailable(owner: Agent, queue, offline, monkeypatch):
    async def grounded(question, ctx, purpose, system=None):
        offline.grounded.append(question)
        assert ctx.workspace_id == owner.ws and ctx.agent_key == "assistant"
        return SimpleNamespace(text="example.net", citations=[]), [{"url": "https://www.crunchbase.com/x", "domain": "crunchbase.com"}]

    monkeypatch.setattr("app.integrations.grounded_search.grounded_search", grounded)
    d = (await cmd(owner, "quick audit of Example Net")).json()
    assert d["action"] == "start_investigation", d
    assert d["url"].startswith("https://example.net") and d["resolved_via"] == "grounded"
    assert len(offline.serp.calls) == 1 and len(offline.grounded) == 1
    async with SessionLocal() as db:
        assert (await db.get(Investigation, d["investigation_id"])).depth == "quick"


async def test_unknown_website_asks_which_website(owner: Agent, queue, offline):
    offline.serp = FakeSerp(organic=organic("https://www.justdial.com/nope", "https://www.facebook.com/nope"))
    d = (await cmd(owner, "research Nonexistent Widgets")).json()
    assert d["action"] == "none" and d["needs"] == "Which website?" and "investigation_id" not in d
    assert queue == []
    async with SessionLocal() as db:
        assert (await db.scalars(select(Investigation).where(Investigation.workspace_id == owner.ws))).all() == []


async def test_ssrf_and_bad_urls_never_start(owner: Agent, queue, offline):
    for text in ("audit http://127.0.0.1:8000/", "audit localhost.localdomain", f"research no-such-{uuid.uuid4().hex[:8]}.invalid"):
        d = (await cmd(owner, text)).json()
        assert d["action"] == "none" and "investigation_id" not in d, (text, d)
    assert queue == []


async def test_open_and_status(owner: Agent, queue, offline):
    d = (await cmd(owner, "status")).json()
    assert d["action"] == "none" and "no investigations" in d["reply"].lower()
    assert (await cmd(owner, "open the last investigation")).json()["needs"]
    started = (await cmd(owner, "research example.com")).json()
    status = (await cmd(owner, "what's running")).json()
    assert status["investigation_id"] == started["investigation_id"]
    for text in ("open the last investigation", "show example investigation", "open the audit for example.com"):
        o = (await cmd(owner, text)).json()
        assert o["action"] == "open" and o["investigation_id"] == started["investigation_id"], (text, o)
    assert (await cmd(owner, "open zzz_%_ investigation")).json()["action"] == "none"


async def test_tenant_isolation(owner: Agent, other_owner: Agent, queue, offline):
    mine = (await cmd(owner, "research example.com")).json()["investigation_id"]
    for text in ("open the last investigation", "open example investigation", "status"):
        d = (await cmd(other_owner, text)).json()
        assert d.get("investigation_id") != mine, (text, d)
    # cannot address another workspace at all
    r = await other_owner.c.post("/assistant/command", json={"text": "status"}, headers={"X-Workspace-Id": owner.ws})
    assert r.status_code == 404
    # the same site in another workspace is a separate run, not "already running"
    theirs = (await cmd(other_owner, "research example.com")).json()
    assert theirs["action"] == "start_investigation" and theirs["investigation_id"] != mine


async def test_client_viewer_is_refused(owner: Agent, queue, offline):
    cl = (await owner.c.post("/clients", json={"name": "Viewer Co"})).json()
    email = f"viewer-{uuid.uuid4().hex[:8]}@example.com"
    inv = (await owner.c.post("/workspaces/current/invitations", json={"email": email, "role": "client_viewer", "client_id": cl["id"]})).json()
    viewer = await register("Viewer", email=email, invite_token=inv["link"].rsplit("/", 1)[-1])
    try:
        for text in ("research example.com", "status", "open the last investigation"):
            assert (await cmd(viewer, text)).status_code == 403
    finally:
        await viewer.c.aclose()
    assert queue == [] and offline.serp.calls == []


async def test_garbage_and_oversized_input(owner: Agent, queue, offline):
    assert (await owner.c.post("/assistant/command", json={"text": ""})).status_code == 422
    assert (await owner.c.post("/assistant/command", json={"text": "x" * 501})).status_code == 422
    assert (await owner.c.post("/assistant/command", json={})).status_code == 422
    for text in ("asdf qwer zxcv", "\x00\x01\x1b[31m", "!!!???", "<script>alert(1)</script> sk-live-SECRET123"):
        r = await cmd(owner, text)
        assert r.status_code == 200, (text, r.text)
        d = r.json()
        assert d["action"] == "none" and d["needs"], d
        assert "SECRET123" not in r.text and "<script>" not in r.text and "api_key" not in r.text
    assert queue == [] and offline.serp.calls == []


async def test_ambiguous_phrasing_uses_one_llm_call(owner: Agent, queue, offline, monkeypatch):
    calls = []

    async def fake_structured(schema, system, user, **kw):
        calls.append(kw)
        return schema(intent="research", company=None, website="example.org"), None

    monkeypatch.setattr("app.llm.router.structured", fake_structured)
    d = (await cmd(owner, "I'm curious how example dot org is doing for SEO these days")).json()
    assert d["action"] == "start_investigation" and d["url"].startswith("https://example.org"), d
    assert len(calls) == 1 and calls[0]["ctx"].agent_key == "assistant" and calls[0]["ctx"].workspace_id == owner.ws


async def test_member_without_run_permission_spends_no_search(owner: Agent, queue, offline):
    from app.models import WorkspaceMember

    offline.serp = FakeSerp(organic=organic("https://example.com/"))
    async with SessionLocal() as db:
        m = await db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == owner.ws))
        m.role, m.can_run_investigations = "member", False
        await db.commit()
    assert (await cmd(owner, "research Example")).status_code == 403
    assert offline.serp.calls == [] and queue == []


async def test_real_provider_module_with_mocked_search(owner: Agent, queue, offline, monkeypatch):
    """Uses the actual app.integrations.serpapi types (SerpContext, SerpResult, SerpError); only serp_search is fake."""
    serpapi = pytest.importorskip("app.integrations.serpapi")
    seen = []

    async def fake_search(query, *, location=None, gl=None, hl=None, num=10, ctx=None):
        seen.append((query, ctx))
        return serpapi.SerpResult(query=query, gl="in", hl="en", fetched_at="2026-01-01T00:00:00Z", organic=[
            serpapi.OrganicResult(position=1, title="Example on LinkedIn", link="https://www.linkedin.com/company/example", domain="linkedin.com"),
            serpapi.OrganicResult(position=2, title="Example", link="https://www.example.com/", domain="example.com")])

    monkeypatch.setattr(A, "_serp_module", lambda: serpapi)
    monkeypatch.setattr(serpapi, "serp_enabled", lambda: True)
    monkeypatch.setattr(serpapi, "serp_search", fake_search)
    d = (await cmd(owner, "research Example")).json()
    assert d["action"] == "start_investigation" and d["url"].startswith("https://example.com"), d
    assert len(seen) == 1 and isinstance(seen[0][1], serpapi.SerpContext)
    assert (seen[0][1].workspace_id, seen[0][1].agent_key, seen[0][1].purpose) == (owner.ws, "assistant", "resolve company website")

    # provider errors are user-safe and trigger the grounded fallback (which finds nothing here -> asks)
    async def failing(*a, **k):
        raise serpapi.SerpBudgetExceeded("Daily SerpApi budget reached")

    monkeypatch.setattr(serpapi, "serp_search", failing)
    d = (await cmd(owner, "research Another Example Co")).json()
    assert d["needs"] == "Which website?" and len(offline.grounded) == 1


def test_open_with_recency_word_and_name_targets_the_name():
    from app.api.routes.assistant import parse_command
    for text in ("hey ayush open the last audit of seowebplanet", "show me the latest report for Acme Dental",
                 "open the most recent investigation on acme"):
        p = parse_command(text)
        assert p.intent == "open" and p.target and not p.target.lower().startswith(("last", "latest", "most")), (text, p)
    assert parse_command("open the last audit").target == "last"
    assert parse_command("show the latest one").target == "last"
