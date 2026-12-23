"""Auth, CSRF, tenant isolation, RBAC, share-link restrictions and failure handling, through the real API."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.db import SessionLocal, utcnow
from app.models import Finding, Investigation, Proposal, Report
from tests.conftest import PASSWORD, Agent, make_client, register


# ---------------------------------------------------------------- auth & CSRF
async def test_requires_authentication():
    async with make_client() as c:
        assert (await c.get("/auth/me")).status_code == 401
        assert (await c.get("/clients", headers={"X-Workspace-Id": "x"})).status_code == 401


async def test_login_rejects_wrong_password_without_user_enumeration(owner: Agent):
    async with make_client() as c:
        wrong = await c.post("/auth/login", json={"email": owner.email, "password": "nope-nope-123"})
        missing = await c.post("/auth/login", json={"email": f"nobody-{uuid.uuid4().hex}@example.com", "password": "nope-nope-123"})
        assert wrong.status_code == missing.status_code == 401
        assert wrong.json()["detail"] == missing.json()["detail"]
        ok = await c.post("/auth/login", json={"email": owner.email, "password": PASSWORD})
        assert ok.status_code == 200
        assert "gi_session" in ok.headers.get("set-cookie", "") and "httponly" in ok.headers["set-cookie"].lower()


async def test_weak_password_rejected():
    async with make_client() as c:
        r = await c.post("/auth/register", json={"name": "W", "email": f"w-{uuid.uuid4().hex[:8]}@example.com", "password": "short"})
        assert r.status_code in (400, 422)


async def test_cookie_auth_state_change_requires_csrf_header(owner: Agent):
    r = await owner.c.post("/clients", json={"name": "No CSRF"}, headers={"X-Requested-With": ""})
    assert r.status_code == 403 and "CSRF" in r.text
    assert (await owner.c.post("/clients", json={"name": "With CSRF"})).status_code == 200


async def test_logout_all_invalidates_existing_sessions(owner: Agent):
    async with make_client() as second:
        await second.post("/auth/login", json={"email": owner.email, "password": PASSWORD})
        assert (await second.get("/auth/me")).status_code == 200
        assert (await owner.c.post("/auth/logout-all")).status_code == 200
        assert (await second.get("/auth/me")).status_code == 401


# ---------------------------------------------------------------- tenant isolation
async def test_workspace_membership_is_enforced(owner: Agent, other_owner: Agent):
    cl = (await owner.c.post("/clients", json={"name": "Acme A"})).json()
    # B asks for A's workspace explicitly: same 404 as a non-existent workspace (no existence oracle)
    r1 = await other_owner.c.get("/clients", headers={"X-Workspace-Id": owner.ws})
    r2 = await other_owner.c.get("/clients", headers={"X-Workspace-Id": "f" * 32})
    assert r1.status_code == r2.status_code == 404
    # B in its own workspace cannot read, edit or delete A's client by id
    assert (await other_owner.c.get(f"/clients/{cl['id']}")).status_code == 404
    assert (await other_owner.c.patch(f"/clients/{cl['id']}", json={"name": "pwned"})).status_code == 404
    assert (await other_owner.c.delete(f"/clients/{cl['id']}")).status_code == 404
    assert all(c["id"] != cl["id"] for c in (await other_owner.c.get("/clients")).json())
    # GET-only ?ws= cannot be used to cross tenants either
    assert (await other_owner.c.get(f"/clients?ws={owner.ws}", headers={"X-Workspace-Id": ""})).status_code == 404


async def test_investigation_and_findings_isolated(owner: Agent, other_owner: Agent):
    async with SessionLocal() as db:
        inv = Investigation(workspace_id=owner.ws, url="https://example.com/", business_name="Iso Test", status="completed",
                            created_by=owner.me["user"]["id"])
        db.add(inv)
        await db.flush()
        f = Finding(workspace_id=owner.ws, investigation_id=inv.id, agent_key="technical", check_id="t", fingerprint=uuid.uuid4().hex, title="Secret finding", severity="high",
                    category="technical_seo", evidence_type="verified_check", confidence=0.9, priority_score=10)
        db.add(f)
        await db.commit()
        inv_id, f_id = inv.id, f.id
    assert (await owner.c.get(f"/investigations/{inv_id}")).status_code == 200
    for path in (f"/investigations/{inv_id}", f"/investigations/{inv_id}/events", f"/investigations/{inv_id}/artifacts",
                 f"/findings/{f_id}", f"/investigations/{inv_id}/stream?ws={other_owner.ws}"):
        r = await other_owner.c.get(path)
        assert r.status_code == 404, (path, r.status_code)
    assert all(x["id"] != f_id for x in (await other_owner.c.get("/findings")).json())
    assert (await other_owner.c.patch(f"/findings/{f_id}", json={"status": "dismissed"})).status_code == 404


# ---------------------------------------------------------------- RBAC
async def test_client_viewer_is_read_only_and_scoped(owner: Agent):
    cl = (await owner.c.post("/clients", json={"name": "Viewer Co"})).json()
    other_cl = (await owner.c.post("/clients", json={"name": "Someone Else"})).json()
    email = f"viewer-{uuid.uuid4().hex[:8]}@example.com"
    # client viewer invitations must be linked to a client
    assert (await owner.c.post("/workspaces/current/invitations", json={"email": email, "role": "client_viewer"})).status_code == 400
    inv = (await owner.c.post("/workspaces/current/invitations", json={"email": email, "role": "client_viewer", "client_id": cl["id"]})).json()
    token = inv["link"].rsplit("/", 1)[-1]
    viewer = await register("Viewer", email=email, invite_token=token)
    try:
        assert viewer.ws == owner.ws
        assert (await viewer.c.get(f"/clients/{cl['id']}")).status_code == 200
        assert (await viewer.c.get(f"/clients/{other_cl['id']}")).status_code in (403, 404)
        for path in ("/clients", "/findings", "/investigations", "/dashboard", "/integrations", "/workspaces/current/members"):
            assert (await viewer.c.get(path)).status_code == 403, path
        assert (await viewer.c.post("/clients", json={"name": "x"})).status_code == 403
        assert (await viewer.c.post("/investigations", json={"url": "https://example.com", "business_name": "x"})).status_code == 403
    finally:
        await viewer.c.aclose()


async def test_member_cannot_change_branding_or_invite(owner: Agent):
    email = f"member-{uuid.uuid4().hex[:8]}@example.com"
    inv = (await owner.c.post("/workspaces/current/invitations", json={"email": email, "role": "member"})).json()
    member = await register("Member", email=email, invite_token=inv["link"].rsplit("/", 1)[-1])
    try:
        assert (await member.c.patch("/workspaces/current", json={"brand_name": "Hijack"})).status_code == 403
        assert (await member.c.post("/workspaces/current/invitations", json={"email": "x@example.com", "role": "owner"})).status_code == 403
        assert (await member.c.get("/clients")).status_code == 200
        assert (await member.c.get("/admin/overview")).status_code == 403
    finally:
        await member.c.aclose()


async def test_invitation_token_bound_to_email(owner: Agent):
    inv = (await owner.c.post("/workspaces/current/invitations", json={"email": f"a-{uuid.uuid4().hex[:6]}@example.com", "role": "member"})).json()
    async with make_client() as c:
        r = await c.post("/auth/register", json={"name": "Mallory", "email": f"m-{uuid.uuid4().hex[:6]}@example.com", "password": PASSWORD,
                                                 "invite_token": inv["link"].rsplit("/", 1)[-1]})
        assert r.status_code == 400


# ---------------------------------------------------------------- share links
async def _proposal(owner: Agent) -> str:
    async with SessionLocal() as db:
        p = Proposal(workspace_id=owner.ws, number=f"P-{uuid.uuid4().hex[:6]}", title="Test proposal", status="draft")
        db.add(p)
        await db.commit()
        return p.id


async def test_share_link_passcode_revocation_and_decisions(owner: Agent, other_owner: Agent):
    pid = await _proposal(owner)
    # another tenant cannot create a share for this proposal
    assert (await other_owner.c.post("/shares", json={"resource_type": "proposal", "resource_id": pid})).status_code == 404
    s = (await owner.c.post("/shares", json={"resource_type": "proposal", "resource_id": pid, "expires_days": 7, "passcode": "4321abcd",
                                             "allow_download": False, "allow_decision": True})).json()
    token = s["url"].rsplit("/", 1)[-1]
    async with make_client(csrf=False) as anon:
        assert (await anon.get(f"/public/shares/{token}")).status_code == 401
        assert (await anon.get(f"/public/shares/{token}", headers={"X-Share-Passcode": "wrong-pass"})).status_code == 401
        ok = await anon.get(f"/public/shares/{token}", headers={"X-Share-Passcode": "4321abcd"})
        assert ok.status_code == 200 and ok.json()["type"] == "proposal"
        body = ok.json()
        assert "workspace_id" not in body["proposal"] and "created_by" not in body["proposal"]
        # download disabled
        assert (await anon.get(f"/public/shares/{token}/pdf?passcode=4321abcd")).status_code == 403
        # tokens are not guessable / enumerable
        assert (await anon.get(f"/public/shares/{token[:-2]}xx")).status_code == 404
        # a decision with the passcode works once; repeat is refused
        d = await anon.post(f"/public/shares/{token}/decision", headers={"X-Share-Passcode": "4321abcd"},
                            json={"decision": "accept", "name": "Client Person"})
        assert d.status_code == 200 and d.json()["status"] == "accepted"
        again = await anon.post(f"/public/shares/{token}/decision", headers={"X-Share-Passcode": "4321abcd"},
                                json={"decision": "reject", "name": "Client Person"})
        assert again.status_code == 400
        # revocation takes effect immediately
        assert (await owner.c.delete(f"/shares/{s['id']}")).status_code == 200
        assert (await anon.get(f"/public/shares/{token}", headers={"X-Share-Passcode": "4321abcd"})).status_code == 404


async def test_expired_share_link_is_dead(owner: Agent):
    pid = await _proposal(owner)
    s = (await owner.c.post("/shares", json={"resource_type": "proposal", "resource_id": pid, "expires_days": 1})).json()
    token = s["url"].rsplit("/", 1)[-1]
    from app.models import ShareLink
    async with SessionLocal() as db:
        link = await db.get(ShareLink, s["id"])
        link.expires_at = utcnow().replace(year=2020)
        await db.commit()
    async with make_client(csrf=False) as anon:
        assert (await anon.get(f"/public/shares/{token}")).status_code == 404


async def test_report_share_only_shows_client_visible_findings(owner: Agent):
    async with SessionLocal() as db:
        inv = Investigation(workspace_id=owner.ws, url="https://example.com/", business_name="Share Test", status="completed",
                            created_by=owner.me["user"]["id"])
        db.add(inv)
        await db.flush()
        for title, visible, status in (("Visible one", True, "open"), ("Internal only", False, "open"), ("Dismissed one", True, "dismissed")):
            db.add(Finding(workspace_id=owner.ws, investigation_id=inv.id, agent_key="technical", check_id="t", fingerprint=uuid.uuid4().hex, title=title, severity="medium",
                           category="technical_seo", evidence_type="verified_check", confidence=0.9, priority_score=5,
                           client_visible=visible, status=status))
        r = Report(workspace_id=owner.ws, investigation_id=inv.id, number=f"R-{uuid.uuid4().hex[:6]}", title="Share report", status="ready")
        db.add(r)
        await db.commit()
        rid = r.id
    s = (await owner.c.post("/shares", json={"resource_type": "report", "resource_id": rid})).json()
    async with make_client(csrf=False) as anon:
        data = (await anon.get(f"/public/shares/{s['url'].rsplit('/', 1)[-1]}")).json()
    titles = {f["title"] for f in data["findings"]}
    assert titles == {"Visible one"}


# ---------------------------------------------------------------- failure handling
async def test_investigation_rejects_private_and_unresolvable_targets(owner: Agent):
    for url in ("http://127.0.0.1:8000/", "http://169.254.169.254/latest/meta-data", "http://localhost/", "file:///etc/passwd",
                f"https://no-such-host-{uuid.uuid4().hex[:8]}.invalid/"):
        r = await owner.c.post("/investigations", json={"url": url, "business_name": "Bad"})
        assert r.status_code == 400, (url, r.status_code, r.text)
    async with SessionLocal() as db:
        n = (await db.scalars(select(Investigation).where(Investigation.workspace_id == owner.ws))).all()
    assert n == [], "no investigation row may be created for a rejected URL"


async def test_validation_errors_are_clean_json(owner: Agent):
    r = await owner.c.post("/clients", json={"name": ""})
    assert r.status_code == 422 and isinstance(r.json().get("detail"), (list, str))
    r = await owner.c.get("/investigations/does-not-exist")
    assert r.status_code == 404 and "detail" in r.json()


async def test_monthly_limit_enforced(owner: Agent):
    from app.models import Workspace
    async with SessionLocal() as db:
        w = await db.get(Workspace, owner.ws)
        w.monthly_investigation_limit = 0
        await db.commit()
    r = await owner.c.post("/investigations", json={"url": "https://example.com/", "business_name": "Limit"})
    assert r.status_code == 402
