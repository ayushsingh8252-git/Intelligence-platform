"""End-to-end API workflows: catalogue, findings and tasks, proposals, branding, schedules, dashboards and live SSE replay."""

from __future__ import annotations

import asyncio
import json
import os
import uuid

import httpx
import pytest

from app.core.db import SessionLocal
from app.models import AuditLog, Finding, Investigation, InvestigationEvent
from sqlalchemy import select
from tests.conftest import Agent

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5f0000000049454e44ae426082"
)


async def _investigation(owner: Agent, *, findings: int = 3, status: str = "completed") -> tuple[str, list[str]]:
    async with SessionLocal() as db:
        inv = Investigation(workspace_id=owner.ws, url="https://example.com/", business_name="Flow Co", status=status,
                            created_by=owner.me["user"]["id"])
        db.add(inv)
        await db.flush()
        ids = []
        for i, sev in enumerate(["high", "medium", "low", "critical", "info"][:findings]):
            f = Finding(workspace_id=owner.ws, investigation_id=inv.id, agent_key="technical", check_id=f"c{i}", fingerprint=uuid.uuid4().hex,
                        title=f"Finding {i} {sev}", severity=sev, category="technical_seo" if i % 2 == 0 else "local_seo",
                        evidence_type="verified_check", confidence=0.9, priority_score=10 - i, kind="issue",
                        recommended_action=f"Fix thing {i}", evidence={"description": f"evidence {i}"})
            db.add(f)
            await db.flush()
            ids.append(f.id)
        await db.commit()
        return inv.id, ids


# ---------------------------------------------------------------- clients and services


async def test_client_crud_and_validation(owner: Agent):
    r = await owner.c.post("/clients", json={"name": "Acme Plumbing", "website": "https://acme.example", "city": "Austin",
                                             "service_areas": ["Austin", "Round Rock"], "contact_email": "ops@acme.example"})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert (await owner.c.post("/clients", json={"name": ""})).status_code == 422
    assert (await owner.c.post("/clients", json={"name": "X", "status": "bogus"})).status_code == 422
    assert (await owner.c.post("/clients", json={"name": "X", "contact_email": "not-an-email"})).status_code == 422
    r = await owner.c.patch(f"/clients/{cid}", json={"name": "Acme Plumbing LLC", "status": "active"})
    assert r.status_code == 200 and r.json()["name"] == "Acme Plumbing LLC" and r.json()["status"] == "active"
    listed = (await owner.c.get("/clients")).json()
    assert any(c["id"] == cid for c in (listed if isinstance(listed, list) else listed.get("items", [])))
    assert (await owner.c.get(f"/clients/{cid}")).status_code == 200
    assert (await owner.c.delete(f"/clients/{cid}")).status_code == 200
    assert (await owner.c.get(f"/clients/{cid}")).status_code == 404


async def test_service_catalogue_crud(owner: Agent):
    body = {"name": "Local SEO sprint", "base_price": 1200, "pricing_model": "project", "categories": ["local_seo"],
            "deliverables": ["GBP audit", "Citations"]}
    r = await owner.c.post("/services", json=body)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert (await owner.c.post("/services", json=body | {"pricing_model": "yearly"})).status_code == 422
    assert (await owner.c.post("/services", json=body | {"base_price": -5})).status_code == 422
    r = await owner.c.patch(f"/services/{sid}", json=body | {"base_price": 1500, "is_active": False})
    assert r.status_code == 200 and r.json()["base_price"] == 1500 and r.json()["is_active"] is False
    assert any(s["id"] == sid for s in (await owner.c.get("/services")).json())
    assert (await owner.c.delete(f"/services/{sid}")).status_code == 200
    assert all(s["id"] != sid for s in (await owner.c.get("/services")).json())


# ---------------------------------------------------------------- findings and tasks


async def test_findings_filters_patch_notes_and_export(owner: Agent):
    inv_id, ids = await _investigation(owner, findings=5)
    allf = (await owner.c.get(f"/findings?investigation_id={inv_id}")).json()
    assert {f["id"] for f in allf} == set(ids)
    high = (await owner.c.get(f"/findings?investigation_id={inv_id}&severity=high")).json()
    assert [f["severity"] for f in high] == ["high"]
    local = (await owner.c.get(f"/findings?investigation_id={inv_id}&category=local_seo")).json()
    assert local and all(f["category"] == "local_seo" for f in local)
    q = (await owner.c.get(f"/findings?investigation_id={inv_id}&q=Finding 3")).json()
    assert [f["id"] for f in q] == [ids[3]]

    r = await owner.c.patch(f"/findings/{ids[0]}", json={"status": "reviewed", "client_visible": False})
    assert r.status_code == 200, r.text
    assert (await owner.c.patch(f"/findings/{ids[0]}", json={"status": "fixed?"})).status_code == 422
    n = await owner.c.post(f"/findings/{ids[0]}/notes", json={"body": "Checked with the client"})
    assert n.status_code == 200 and n.json()["body"] == "Checked with the client"
    assert (await owner.c.post(f"/findings/{ids[0]}/notes", json={"body": ""})).status_code == 422
    detail = (await owner.c.get(f"/findings/{ids[0]}")).json()
    flat = json.dumps(detail)
    assert "Checked with the client" in flat and "reviewed" in flat

    csv = await owner.c.get(f"/findings/export.csv?investigation_id={inv_id}")
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("id,title,kind") and len(lines) == 6


async def test_task_from_finding_and_task_crud(owner: Agent):
    inv_id, ids = await _investigation(owner, findings=2)
    r = await owner.c.post(f"/findings/{ids[0]}/task")
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["id"] and t["finding_id"] == ids[0] and t["priority"] == "high" and t["title"] == "Fix thing 0"
    f = (await owner.c.get(f"/findings/{ids[0]}")).json()
    assert "in_progress" in json.dumps(f)
    async with SessionLocal() as db:
        logged = (await db.scalars(select(AuditLog.target_id).where(AuditLog.workspace_id == owner.ws,
                                                                    AuditLog.action == "task.created_from_finding"))).all()
    assert logged == [t["id"]]  # the audit trail points at the real task, not a null id

    r = await owner.c.post("/tasks", json={"title": "Write FAQ page", "priority": "low", "investigation_id": inv_id})
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert (await owner.c.post("/tasks", json={"title": "x", "priority": "urgent"})).status_code == 422
    assert (await owner.c.post("/tasks", json={"title": "x", "investigation_id": uuid.uuid4().hex})).status_code in (400, 404)
    r = await owner.c.patch(f"/tasks/{tid}", json={"title": "Write FAQ page", "status": "done"})
    assert r.status_code == 200 and r.json()["status"] == "done"
    done = (await owner.c.get("/tasks?status=done")).json()
    assert any(x["id"] == tid for x in (done if isinstance(done, list) else done.get("items", [])))
    assert (await owner.c.delete(f"/tasks/{tid}")).status_code == 200
    assert (await owner.c.patch(f"/tasks/{tid}", json={"title": "gone"})).status_code == 404


# ---------------------------------------------------------------- proposals


@pytest.fixture
def no_llm(monkeypatch):
    """Proposal drafting falls back to the deterministic template when no model is reachable."""
    from app.api.routes import sales
    from app.llm.router import LLMUnavailable

    async def unavailable(*a, **k):
        raise LLMUnavailable("test: no provider")

    monkeypatch.setattr(sales, "structured", unavailable)


async def test_proposal_lifecycle(owner: Agent, no_llm):
    pending, _ = await _investigation(owner, status="running")
    assert (await owner.c.post("/proposals", json={"investigation_id": pending})).status_code == 400

    await owner.c.post("/services", json={"name": "Technical SEO fixes", "base_price": 900, "pricing_model": "one_time",
                                          "categories": ["technical_seo"]})
    inv_id, ids = await _investigation(owner, findings=4)
    r = await owner.c.post("/proposals", json={"investigation_id": inv_id})
    assert r.status_code == 200, r.text
    d = r.json()
    pid = d["proposal"]["id"]
    assert d["proposal"]["status"] == "draft" and d["proposal"]["number"].startswith("P-")
    # catalogue matching: one service per finding category present (technical_seo, local_seo), each backed by real findings
    assert len(d["items"]) == 2
    for it in d["items"]:
        assert it["related_finding_ids"] and set(it["related_finding_ids"]) <= set(ids)
    n_auto = len(d["items"])
    assert sum(m["percent"] for m in d["proposal"]["milestones"]) == 100

    d = (await owner.c.post(f"/proposals/{pid}/items", json={"name": "Monthly reporting", "unit_price": 250, "quantity": 3,
                                                               "pricing_model": "monthly"})).json()
    assert len(d["items"]) == n_auto + 1
    assert (await owner.c.post(f"/proposals/{pid}/items", json={"name": "x", "unit_price": 1, "quantity": 0})).status_code == 422
    d = (await owner.c.patch(f"/proposals/{pid}", json={"discount_pct": 10, "tax_rate": 20})).json()
    tot = d["totals"]
    one_time = sum(i["unit_price"] * i["quantity"] for i in d["items"] if i["pricing_model"] != "monthly")
    monthly = sum(i["unit_price"] * i["quantity"] for i in d["items"] if i["pricing_model"] == "monthly")
    assert monthly >= 750
    assert tot["monthly"] == pytest.approx(monthly)
    assert tot["one_time"] == pytest.approx(one_time)
    sub = one_time + monthly
    assert tot["discount"] == pytest.approx(round(sub * 0.10, 2))
    assert tot["total"] == pytest.approx(round((sub - round(sub * 0.10, 2)) * 1.20, 2))

    bad = await owner.c.patch(f"/proposals/{pid}", json={"milestones": [{"name": "a", "percent": 60}, {"name": "b", "percent": 30}]})
    assert bad.status_code == 400 and "100" in bad.json()["detail"]
    ok = await owner.c.patch(f"/proposals/{pid}", json={"milestones": [{"name": "a", "percent": 60}, {"name": "b", "percent": 40}]})
    assert ok.status_code == 200
    item_id = d["items"][-1]["id"]
    d = (await owner.c.patch(f"/proposals/{pid}/items/{item_id}", json={"name": "Monthly reporting", "unit_price": 300, "quantity": 3,
                                                                          "pricing_model": "monthly"})).json()
    assert [i["unit_price"] for i in d["items"] if i["id"] == item_id] == [300]

    assert (await owner.c.post(f"/proposals/{pid}/status", json={"status": "viewed"})).status_code == 422
    d = (await owner.c.post(f"/proposals/{pid}/status", json={"status": "sent"})).json()
    assert d["proposal"]["status"] == "sent" and d["proposal"]["sent_at"]
    d = (await owner.c.post(f"/proposals/{pid}/status", json={"status": "accepted", "note": "Signed on call"})).json()
    assert d["proposal"]["status"] == "accepted" and "recorded by agency" in d["proposal"]["decision_note"]

    # once decided the proposal is frozen: no edits, no item changes
    assert (await owner.c.patch(f"/proposals/{pid}", json={"title": "changed"})).status_code == 400
    assert (await owner.c.post(f"/proposals/{pid}/items", json={"name": "late add", "unit_price": 1})).status_code == 400
    assert (await owner.c.patch(f"/proposals/{pid}/items/{item_id}", json={"name": "x", "unit_price": 0})).status_code == 400
    assert (await owner.c.delete(f"/proposals/{pid}/items/{item_id}")).status_code == 400

    listed = (await owner.c.get("/proposals?status=accepted")).json()
    assert [p["id"] for p in listed] == [pid] and listed[0]["items_count"] == n_auto + 1


async def test_report_requires_completed_investigation(owner: Agent):
    pending, _ = await _investigation(owner, status="running")
    assert (await owner.c.post("/reports", json={"investigation_id": pending})).status_code == 400
    assert (await owner.c.post("/reports", json={"investigation_id": uuid.uuid4().hex})).status_code == 404


# ---------------------------------------------------------------- branding


async def test_branding_and_logo_validation(owner: Agent):
    r = await owner.c.patch("/workspaces/current", json={"brand_name": "Northwind Digital", "brand_color": "#2A4EEF", "currency": "EUR"})
    assert r.status_code == 200, r.text
    cur = (await owner.c.get("/workspaces/current")).json()
    assert cur["brand_name"] == "Northwind Digital" and cur["currency"] == "EUR"
    assert (await owner.c.patch("/workspaces/current", json={"brand_color": "blue"})).status_code == 422
    assert (await owner.c.patch("/workspaces/current", json={"currency": "euro"})).status_code == 422

    fake = await owner.c.post("/workspaces/current/logo", files={"file": ("logo.png", b"<svg onload=alert(1)>", "image/png")})
    assert fake.status_code == 400
    big = await owner.c.post("/workspaces/current/logo", files={"file": ("logo.png", PNG_1PX + b"\0" * 1_100_000, "image/png")})
    assert big.status_code == 413
    ok = await owner.c.post("/workspaces/current/logo", files={"file": ("logo.png", PNG_1PX, "image/png")})
    assert ok.status_code == 200, ok.text
    assert (await owner.c.get("/workspaces/current")).json()["has_logo"] is True
    img = await owner.c.get("/workspaces/current/logo")
    assert img.status_code == 200 and img.content.startswith(b"\x89PNG")
    assert (await owner.c.delete("/workspaces/current/logo")).status_code == 200
    assert (await owner.c.get("/workspaces/current")).json()["has_logo"] is False


# ---------------------------------------------------------------- schedules, visibility, dashboards


async def test_schedule_crud_and_validation(owner: Agent):
    inv_id, _ = await _investigation(owner, findings=1)
    assert (await owner.c.post("/schedules", json={"template_investigation_id": inv_id, "interval": "daily"})).status_code == 422
    r = await owner.c.post("/schedules", json={"template_investigation_id": inv_id, "interval": "weekly"})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert (await owner.c.post("/schedules", json={"template_investigation_id": uuid.uuid4().hex, "interval": "weekly"})).status_code == 404
    r = await owner.c.patch(f"/schedules/{sid}", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert any(s["id"] == sid for s in (await owner.c.get("/schedules")).json())
    assert (await owner.c.delete(f"/schedules/{sid}")).status_code == 200


async def test_visibility_project_and_prompts(owner: Agent):
    providers = (await owner.c.get("/visibility/providers")).json()
    assert isinstance(providers, (list, dict))
    r = await owner.c.post("/visibility/projects", json={"brand_name": "Flow Co", "brand_domain": "example.com",
                                                         "competitors": [{"name": "Rival", "domain": "rival.example"}],
                                                         "topics": ["plumbing"]})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert (await owner.c.post(f"/visibility/projects/{pid}/prompts", json={"text": "hi"})).status_code == 422
    r = await owner.c.post(f"/visibility/projects/{pid}/prompts", json={"text": "Best emergency plumber in Austin?"})
    assert r.status_code == 200, r.text
    detail = (await owner.c.get(f"/visibility/projects/{pid}")).json()
    assert "Best emergency plumber in Austin?" in json.dumps(detail)
    # no fabricated visibility: a project that never ran has no scores
    assert "share_of_voice" not in json.dumps(detail) or '"share_of_voice": null' in json.dumps(detail) or "runs" in detail
    assert (await owner.c.delete(f"/visibility/projects/{pid}")).status_code == 200


async def test_dashboard_usage_and_options_on_a_fresh_workspace(owner: Agent):
    for path in ("/dashboard", "/workspaces/current/usage", "/investigations/options", "/competitors", "/local", "/compare"):
        r = await owner.c.get(path)
        assert r.status_code in (200, 422), (path, r.status_code, r.text[:200])
        if r.status_code == 200:
            assert r.json() is not None
    dash = (await owner.c.get("/dashboard")).json()
    # an empty workspace must not show invented numbers
    for v in _numbers({k: v for k, v in dash.items() if k != "period_days"}):
        assert v == 0, dash


def _numbers(x):
    if isinstance(x, bool) or x is None:
        return
    if isinstance(x, (int, float)):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _numbers(v)
    elif isinstance(x, list):
        for v in x:
            yield from _numbers(v)


# ---------------------------------------------------------------- live SSE replay over real HTTP

API = os.environ.get("GI_LIVE_API", "http://127.0.0.1:8000/api")


async def _live_up() -> bool:
    try:
        async with httpx.AsyncClient(timeout=2) as c:
            return (await c.get(API.rsplit("/api", 1)[0] + "/api/health")).status_code < 500
    except httpx.HTTPError:
        return False


async def _read_events(c: httpx.AsyncClient, url: str, headers: dict, n: int) -> list[dict]:
    out: list[dict] = []
    async with c.stream("GET", url, headers=headers) as r:
        assert r.status_code == 200, r.status_code
        assert r.headers["content-type"].startswith("text/event-stream")
        cur: dict = {}
        async for line in r.aiter_lines():
            if line.startswith("id:"):
                cur["id"] = int(line[3:].strip())
            elif line.startswith("data:"):
                cur["data"] = json.loads(line[5:].strip())
            elif line == "" and "data" in cur:
                out.append(cur)
                cur = {}
                if len(out) >= n:
                    break
    return out


async def test_sse_replays_from_last_event_id_and_streams_live(owner: Agent):
    if not await _live_up():
        pytest.skip("API server is not running on :8000")
    inv_id, _ = await _investigation(owner, findings=0, status="running")
    async with SessionLocal() as db:
        for s in range(1, 6):
            db.add(InvestigationEvent(investigation_id=inv_id, workspace_id=owner.ws, seq=s, type="agent.message", agent="technical",
                                      payload={"text": f"event {s}"}))
        await db.commit()
    cookies = {k: v for k, v in owner.c.cookies.items()}
    headers = {"X-Workspace-Id": owner.ws}
    async with httpx.AsyncClient(cookies=cookies, timeout=15) as c:
        everything = await asyncio.wait_for(_read_events(c, f"{API}/investigations/{inv_id}/stream", headers, 5), 10)
        assert [e["id"] for e in everything] == [1, 2, 3, 4, 5]
        assert everything[2]["data"]["payload"]["text"] == "event 3"
        resumed = await asyncio.wait_for(_read_events(c, f"{API}/investigations/{inv_id}/stream", headers | {"Last-Event-ID": "3"}, 2), 10)
        assert [e["id"] for e in resumed] == [4, 5]

        # live: publish seq 7 while 6 exists only in the database -> the stream fills the gap in order
        from app.core.events import events_channel, redis_client

        async def publish_later():
            await asyncio.sleep(1.0)
            async with SessionLocal() as db:
                for s in (6, 7):
                    db.add(InvestigationEvent(investigation_id=inv_id, workspace_id=owner.ws, seq=s, type="agent.message",
                                              agent="technical", payload={"text": f"event {s}"}))
                await db.commit()
            await redis_client().publish(events_channel(inv_id), json.dumps(
                {"id": 0, "seq": 7, "type": "agent.message", "agent": "technical", "payload": {"text": "event 7"}, "created_at": None}))

        task = asyncio.create_task(publish_later())
        live = await asyncio.wait_for(_read_events(c, f"{API}/investigations/{inv_id}/stream", headers | {"Last-Event-ID": "5"}, 2), 15)
        await task
        assert [e["id"] for e in live] == [6, 7]

        # another tenant cannot attach to the stream
        async with httpx.AsyncClient(timeout=5) as anon:
            r = await anon.get(f"{API}/investigations/{inv_id}/stream", headers=headers)
            assert r.status_code == 401


async def test_findings_latest_run_scope_hides_superseded_runs(owner: Agent):
    from datetime import timedelta

    from app.core.db import utcnow

    old_id, old_f = await _investigation(owner, findings=2)
    new_id, new_f = await _investigation(owner, findings=2)
    running_id, _ = await _investigation(owner, findings=1, status="running")
    async with SessionLocal() as db:
        (await db.get(Investigation, old_id)).created_at = utcnow() - timedelta(days=7)
        await db.commit()
    everything = {f["id"] for f in (await owner.c.get("/findings")).json()}
    assert set(old_f) | set(new_f) <= everything
    latest = {f["investigation_id"] for f in (await owner.c.get("/findings?latest=true")).json()}
    assert latest == {new_id}  # the older run of the same site and the unfinished run are excluded
    # an explicit investigation id always wins over the scope
    pinned = {f["id"] for f in (await owner.c.get(f"/findings?latest=true&investigation_id={old_id}")).json()}
    assert pinned == set(old_f)
    csv = await owner.c.get("/findings/export.csv?latest=true")
    assert all(fid not in csv.text for fid in old_f) and all(fid in csv.text for fid in new_f)
    assert running_id


async def test_auto_created_client_is_reused_for_the_same_site(owner: Agent):
    from types import SimpleNamespace

    from app.api.routes.investigations import _client_for_site, _site_key

    assert _site_key("https://WWW.Example.com/path?q=1") == _site_key("http://example.com") == "example.com"
    assert _site_key("example.com/about") == "example.com"
    assert _site_key("https://shop.example.com") != _site_key("https://example.com")
    assert _site_key(None) is None and _site_key("") is None

    cid = (await owner.c.post("/clients", json={"name": "Example", "website": "http://www.example.com/"})).json()["id"]
    async with SessionLocal() as db:
        c = SimpleNamespace(db=db, ws_id=owner.ws)
        assert await _client_for_site(c, "https://example.com/") == cid
        assert await _client_for_site(c, "https://other.example.org/") is None
    async with SessionLocal() as db:  # another tenant's client with the same site is never matched
        assert await _client_for_site(SimpleNamespace(db=db, ws_id=uuid.uuid4().hex), "https://example.com/") is None


# ---------------------------------------------------------------- stream resilience (Redis drops slow pub/sub clients)


class _FakePubSub:
    def __init__(self, script):
        self.script = list(script)
        self.closed = False

    async def get_message(self, ignore_subscribe_messages=True, timeout=1.0):
        from redis.exceptions import ConnectionError as RedisConnectionError

        if not self.script:
            return None
        item = self.script.pop(0)
        if item == "drop":
            raise RedisConnectionError("Connection closed by server.")
        return item

    async def unsubscribe(self):
        pass

    async def aclose(self):
        self.closed = True


class _FakeRequest:
    def __init__(self, headers=None):
        self.headers = headers or {}
        self.query_params = {}
        self.stop = False

    async def is_disconnected(self):
        return self.stop


async def _drain(response, req: _FakeRequest, want: int, prefix: str) -> list[str]:
    got: list[str] = []
    async for chunk in response.body_iterator:
        text = chunk if isinstance(chunk, str) else chunk.decode()
        got += [line[len(prefix):].strip() for line in text.splitlines() if line.startswith(prefix)]
        if len(got) >= want:
            req.stop = True
    return got


async def test_event_stream_survives_a_dropped_redis_connection(owner: Agent, monkeypatch):
    from app.api.routes import investigations as routes

    inv_id, _ = await _investigation(owner, findings=0, status="running")
    async with SessionLocal() as db:
        for s in range(1, 6):
            db.add(InvestigationEvent(investigation_id=inv_id, workspace_id=owner.ws, seq=s, type="agent.message", payload={"n": s}))
        await db.commit()

    def live(seq):
        return {"type": "message", "data": json.dumps({"id": 0, "seq": seq, "type": "agent.message", "agent": None,
                                                       "payload": {"n": seq}, "created_at": None}).encode()}

    subs = [_FakePubSub([live(4), "drop"]), _FakePubSub([live(6)])]
    made: list[_FakePubSub] = []

    async def fake_subscribe(channel):
        made.append(subs.pop(0))
        return made[-1]

    async def no_check(c, i):
        return None

    monkeypatch.setattr(routes, "_subscribe", fake_subscribe)
    monkeypatch.setattr(routes, "get_inv", no_check)
    req = _FakeRequest({"last-event-id": "3"})
    resp = await routes.stream(inv_id, req, None)
    ids = await asyncio.wait_for(_drain(resp, req, 3, "id:"), 15)
    # 4 arrives live, the connection drops, 5 is recovered from Postgres on reconnect, then 6 arrives live
    assert ids == ["4", "5", "6"]
    assert len(made) == 2 and all(p.closed for p in made)


async def test_browser_stream_sends_only_the_newest_frame_and_reconnects(monkeypatch):
    from app.api.routes import investigations as routes

    def frame(n):
        return {"type": "message", "data": f"frame-{n}".encode()}

    subs = [_FakePubSub([frame(1), frame(2), frame(3), None, "drop"]), _FakePubSub([frame(4)])]

    async def fake_subscribe(channel):
        return subs.pop(0)

    async def no_check(c, i):
        return None

    monkeypatch.setattr(routes, "_subscribe", fake_subscribe)
    monkeypatch.setattr(routes, "get_inv", no_check)
    req = _FakeRequest()
    resp = await routes.browser_stream(uuid.uuid4().hex, req, None)
    frames = await asyncio.wait_for(_drain(resp, req, 2, "data:"), 15)
    assert frames == ["frame-3", "frame-4"]  # frames 1 and 2 were stale and skipped
