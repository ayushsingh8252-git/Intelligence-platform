"""Rank tracker: CRUD and validation, tenant isolation, position computation, cache honesty, budgets, scheduler.

SerpApi HTTP is mocked (see tests/test_serpapi.py); no searches are spent.
"""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.api.routes.serp import find_position, perform_rank_check
from app.core.config import settings
from app.core.db import SessionLocal, utcnow
from app.core.events import redis_client
from app.integrations import serpapi
from app.integrations.serpapi import normalize
from app.models import RankCheck, RankKeyword, SerpSnapshot, UsageRecord
from app.workers import runner
from tests.conftest import Agent
from tests.test_serpapi import FAKE_KEY, serp_json, serp_mock  # noqa: F401  (fixture)

OTHERS = [f"competitor{i}.example.com" for i in range(1, 30)]


async def _clear_cache(mock) -> None:
    r = redis_client()
    keys = [k async for k in r.scan_iter(match=f"{mock.prefix}:cache:*")]
    if keys:
        await r.delete(*keys)


@pytest.fixture
async def cleanup_usage(owner: Agent, other_owner: Agent):
    yield
    async with SessionLocal() as db:
        await db.execute(delete(UsageRecord).where(UsageRecord.workspace_id.in_([owner.ws, other_owner.ws])))
        await db.commit()


async def _create(a: Agent, **body) -> dict:
    r = await a.c.post("/rank-tracker/keywords", json={"domain": "acme.example.in", "keyword": "plumber vadodara", **body})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ pure position logic
def test_find_position_domain_subdomain_and_target_url():
    res = normalize(serp_json(["a.com", "www.acme.example.in", "b.com", "acme.example.in"]), query="q", gl="in", hl="en", location=None)
    assert find_position(res, "acme.example.in") == (2, "https://www.acme.example.in/page-2")
    assert find_position(res, "https://www.acme.example.in/") == (2, "https://www.acme.example.in/page-2")
    assert find_position(res, "example.in") == (2, "https://www.acme.example.in/page-2")  # subdomains count
    assert find_position(res, "cme.example.in") == (None, None)  # no partial host matches
    assert find_position(res, "acme.example.in", "https://acme.example.in/page-4/") == (4, "https://acme.example.in/page-4")
    assert find_position(res, "acme.example.in", "https://acme.example.in/other") == (None, None)


# ------------------------------------------------------------------ CRUD + validation
async def test_keyword_crud_and_validation(owner: Agent):
    kw = await _create(owner, domain="https://WWW.Acme.Example.in/home", keyword="  Plumber   Vadodara ")
    assert kw["domain"] == "acme.example.in" and kw["keyword"] == "plumber vadodara"
    assert kw["gl"] == "in" and kw["hl"] == "en" and kw["interval_days"] == 7 and kw["active"] is True
    assert kw["state"] == "not_checked" and kw["last_position"] is None and kw["change"] is None

    r = await owner.c.post("/rank-tracker/keywords", json={"domain": "acme.example.in", "keyword": "PLUMBER vadodara"})
    assert r.status_code == 409  # duplicate (case-insensitive keyword, same location NULL and gl)
    r = await owner.c.post("/rank-tracker/keywords", json={"domain": "acme.example.in", "keyword": "plumber vadodara",
                                                           "location": "Vadodara, Gujarat, India"})
    assert r.status_code == 200  # a different location is a different keyword
    for bad in ({"domain": "not a domain", "keyword": "x"}, {"domain": "acme.example.in", "keyword": "   "},
                {"domain": "acme.example.in", "keyword": "x", "interval_days": 0},
                {"domain": "acme.example.in", "keyword": "x", "gl": "india"},
                {"domain": "acme.example.in", "keyword": "x", "target_url": "https://other.com/page"},
                {"domain": "acme.example.in", "keyword": "x", "target_url": "ftp://acme.example.in/"}):
        r = await owner.c.post("/rank-tracker/keywords", json=bad)
        assert r.status_code == 422, (bad, r.text)
    r = await owner.c.post("/rank-tracker/keywords", json={"domain": "acme.example.in", "keyword": "x", "client_id": "nope"})
    assert r.status_code == 404

    cl = (await owner.c.post("/clients", json={"name": "Acme"})).json()
    k3 = await _create(owner, keyword="emergency plumber", client_id=cl["id"], target_url="https://acme.example.in/emergency")
    lst = (await owner.c.get("/rank-tracker/keywords", params={"client_id": cl["id"]})).json()
    assert [k["id"] for k in lst] == [k3["id"]]
    assert len((await owner.c.get("/rank-tracker/keywords", params={"domain": "www.acme.example.in"})).json()) == 3

    r = await owner.c.patch(f"/rank-tracker/keywords/{kw['id']}", json={"active": False, "interval_days": 14,
                                                                        "target_url": "https://acme.example.in/x"})
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["interval_days"] == 14
    r = await owner.c.patch(f"/rank-tracker/keywords/{kw['id']}", json={"target_url": "https://evil.com/"})
    assert r.status_code == 422
    r = await owner.c.patch(f"/rank-tracker/keywords/{kw['id']}", json={"target_url": None})
    assert r.status_code == 200 and r.json()["target_url"] is None
    assert (await owner.c.delete(f"/rank-tracker/keywords/{kw['id']}")).json() == {"ok": True}
    assert (await owner.c.get(f"/rank-tracker/keywords/{kw['id']}/history")).status_code == 404


async def test_tenant_isolation(owner: Agent, other_owner: Agent, serp_mock):
    kw = await _create(owner)
    for method, path, body in (("get", f"/rank-tracker/keywords/{kw['id']}/history", None),
                               ("patch", f"/rank-tracker/keywords/{kw['id']}", {"active": False}),
                               ("post", f"/rank-tracker/keywords/{kw['id']}/check", None),
                               ("delete", f"/rank-tracker/keywords/{kw['id']}", None)):
        r = await getattr(other_owner.c, method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, path, r.text)
    assert (await other_owner.c.get("/rank-tracker/keywords")).json() == []
    assert serp_mock.searches == []  # the foreign check never reached SerpApi
    # the owner's keyword is untouched
    lst = (await owner.c.get("/rank-tracker/keywords")).json()
    assert len(lst) == 1 and lst[0]["active"] is True
    # unauthenticated / wrong workspace header
    r = await other_owner.c.get("/rank-tracker/keywords", headers={"X-Workspace-Id": owner.ws})
    assert r.status_code == 404


# ------------------------------------------------------------------ checks
async def test_rank_check_positions_history_and_change(owner: Agent, serp_mock, cleanup_usage):
    kw = await _create(owner)
    page1 = OTHERS[:3] + ["www.acme.example.in"] + OTHERS[3:24]  # 25 organic results, ours at #4
    serp_mock.queue = [serp_json(page1)]
    r = await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["cached"] is False and d["check"]["position"] == 4 and d["check"]["url"] == "https://www.acme.example.in/page-4"
    assert d["keyword"]["last_position"] == 4 and d["keyword"]["previous_position"] is None and d["keyword"]["change"] is None
    assert serp_mock.params()["num"] == "100" and serp_mock.params()["gl"] == "in" and serp_mock.params()["q"] == "plumber vadodara"
    # next check scheduled interval_days later
    async with SessionLocal() as db:
        row = await db.get(RankKeyword, kw["id"])
        assert timedelta(days=6, hours=23) < row.next_check_at - utcnow() <= timedelta(days=7)
        snap = await db.get(SerpSnapshot, d["check"]["snapshot_id"])
        assert snap.workspace_id == owner.ws and snap.agent_key == "rank_tracker"
        assert len(snap.result["organic"]) == 20  # stored snapshot trimmed to the top 20

    # immediate re-check: same cached Google results => no new data point, no search spent
    r = await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")
    d2 = r.json()
    assert d2["cached"] is True and "no new data" in d2["note"] and d2["check"]["id"] == d["check"]["id"]
    assert len(serp_mock.searches) == 1

    # fresh results (cache expired): moved up to #2
    await _clear_cache(serp_mock)
    serp_mock.queue = [serp_json(OTHERS[:1] + ["acme.example.in"] + OTHERS[1:10])]
    d3 = (await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")).json()
    assert d3["keyword"]["last_position"] == 2 and d3["keyword"]["previous_position"] == 4 and d3["keyword"]["change"] == 2

    # dropped out of the results checked
    await _clear_cache(serp_mock)
    serp_mock.queue = [serp_json(OTHERS[:10])]
    d4 = (await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")).json()
    assert d4["check"]["position"] is None and d4["check"]["state"] == "not_in_top_100"
    assert d4["keyword"]["state"] == "not_in_top_100" and d4["keyword"]["previous_position"] == 2
    assert d4["keyword"]["change"] is None

    hist = (await owner.c.get(f"/rank-tracker/keywords/{kw['id']}/history")).json()
    assert [h["position"] for h in hist] == [None, 2, 4]  # newest first
    assert all(h["error"] is None for h in hist)
    assert FAKE_KEY not in str(hist)


async def test_check_with_target_url(owner: Agent, serp_mock, cleanup_usage):
    kw = await _create(owner, keyword="pipe repair", target_url="https://acme.example.in/page-3")
    serp_mock.queue = [serp_json(["acme.example.in", "x.com", "acme.example.in"])]
    d = (await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")).json()
    assert d["check"]["position"] == 3  # the tracked page, not the domain's first result


async def test_manual_check_budget_and_config_errors(owner: Agent, serp_mock, cleanup_usage, monkeypatch):
    kw = await _create(owner, keyword="budget test")
    monkeypatch.setattr(settings, "serpapi_daily_budget", 0)
    r = await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")
    assert r.status_code == 429 and "budget" in r.json()["detail"]
    monkeypatch.setattr(settings, "serpapi_api_key", None)
    r = await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")
    assert r.status_code == 409 and "SerpApi" in r.json()["detail"]
    monkeypatch.setattr(settings, "serpapi_api_key", FAKE_KEY)
    monkeypatch.setattr(settings, "serpapi_daily_budget", 40)
    serp_mock.queue = [httpx.Response(503)] * 3
    r = await owner.c.post(f"/rank-tracker/keywords/{kw['id']}/check")
    assert r.status_code == 503 and FAKE_KEY not in r.text
    assert (await owner.c.get(f"/rank-tracker/keywords/{kw['id']}/history")).json() == []  # manual errors not stored


async def test_scheduled_check_failure_recorded(owner: Agent, serp_mock, cleanup_usage):
    kw = await _create(owner, keyword="scheduled failure")
    serp_mock.queue = [httpx.ReadTimeout("slow")] * 3
    out = await perform_rank_check(kw["id"], scheduled=True)
    assert out["check"]["error"] and "attempts" in out["check"]["error"] and out["check"]["state"] == "error"
    async with SessionLocal() as db:
        row = await db.get(RankKeyword, kw["id"])
        assert row.last_checked_at is None and row.next_check_at > utcnow() + timedelta(hours=5)
        checks = (await db.scalars(select(RankCheck).where(RankCheck.keyword_id == kw["id"]))).all()
    assert len(checks) == 1 and checks[0].position is None


# ------------------------------------------------------------------ scheduler
async def test_scheduler_enqueues_only_due_keywords(owner: Agent, serp_mock, monkeypatch, cleanup_usage):
    due = await _create(owner, keyword="due one")
    future = await _create(owner, keyword="not due")
    inactive = await _create(owner, keyword="inactive one")
    async with SessionLocal() as db:
        await db.execute(update(RankKeyword).where(RankKeyword.id == future["id"]).values(next_check_at=utcnow() + timedelta(days=3)))
        await db.execute(update(RankKeyword).where(RankKeyword.id == inactive["id"]).values(active=False))
        await db.commit()
    enqueued: list[tuple] = []

    async def fake_enqueue(kind, ref_id, workspace_id=None, max_attempts=2):
        enqueued.append((kind, ref_id, workspace_id, max_attempts))
        return "job"

    monkeypatch.setattr(runner, "enqueue", fake_enqueue)
    ids = await runner._rank_tick(workspace_id=owner.ws)
    assert ids == [due["id"]] and enqueued == [("rank_check", due["id"], owner.ws, 1)]
    # claimed: the next tick does not enqueue it again while its job is pending
    assert await runner._rank_tick(workspace_id=owner.ws) == []

    # the job itself: runs the check and schedules the next one interval_days later
    serp_mock.queue = [serp_json(["acme.example.in"])]
    out = await perform_rank_check(due["id"], scheduled=True)
    assert out["check"]["position"] == 1
    async with SessionLocal() as db:
        assert (await db.get(RankKeyword, due["id"])).next_check_at > utcnow() + timedelta(days=6)

    # budget: when the scheduled share of today's budget is used, nothing is enqueued
    async with SessionLocal() as db:
        await db.execute(update(RankKeyword).where(RankKeyword.id == future["id"]).values(next_check_at=utcnow()))
        await db.commit()
    await redis_client().set(serpapi._day_key(), int(settings.serpapi_daily_budget * runner.RANK_SCHEDULE_SHARE))
    assert await runner._rank_tick(workspace_id=owner.ws) == []
    await redis_client().set(serpapi._day_key(), 0)
    assert await runner._rank_tick(workspace_id=owner.ws) == [future["id"]]
    # disabled provider: nothing
    monkeypatch.setattr(settings, "serpapi_enabled", False)
    assert await runner._rank_tick(workspace_id=owner.ws) == []
