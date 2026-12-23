"""Integrations (workspace) and platform administration."""

from __future__ import annotations

import shutil
import time
from datetime import timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from app.api.deps import Ctx, agency_ctx, platform_admin, row
from app.core.config import settings
from app.core.db import get_db, utcnow
from app.core.events import redis_client
from app.core.security import decrypt_secret, encrypt_secret, mask
from app.llm.router import complete, status_snapshot
from app.models import (
    AuditLog, IntegrationConfig, Investigation, Job, UsageRecord, User, WorkerHeartbeat, Workspace, WorkspaceMember,
)

router = APIRouter(tags=["integrations"])
admin = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(platform_admin)])

INTEGRATIONS = {
    "groq": {"label": "Groq (LLM)", "module": "AI agents", "env": "groq_api_key", "kind": "server"},
    "gemini": {"label": "Google Gemini (LLM + Search grounding)", "module": "AI agents, competitor discovery, AI visibility", "env": "gemini_api_key", "kind": "server"},
    "pagespeed": {"label": "Google PageSpeed Insights", "module": "Technical SEO / Core Web Vitals", "env": "pagespeed_api_key", "kind": "key",
                  "keyless": "Works without a key at a very low shared quota."},
    "google_places": {"label": "Google Places API", "module": "Local SEO: ratings, reviews, nearby competitors", "env": "google_places_api_key", "kind": "key"},
    "serpapi": {"label": "SerpApi (Google results)", "module": "SERP intelligence, keyword discovery, SERP competitors, local pack, rank tracker (uses the server key; cached 24 h, daily and per-audit budgets)", "env": "serpapi_api_key", "kind": "key"},
    "dataforseo": {"label": "DataForSEO", "module": "Keyword volumes, rankings, backlinks (not yet used by agents)", "env": "dataforseo_login", "kind": "login"},
    "search_console": {"label": "Google Search Console", "module": "Indexing & query data (owner OAuth, connection flow not yet built)", "env": "google_client_id", "kind": "oauth"},
    "ga4": {"label": "Google Analytics 4", "module": "Traffic & conversions (owner OAuth, connection flow not yet built)", "env": "google_client_id", "kind": "oauth"},
    "business_profile": {"label": "Google Business Profile", "module": "Profile completeness & reviews (owner OAuth, connection flow not yet built)", "env": "google_client_id", "kind": "oauth"},
    "smtp": {"label": "Email (SMTP)", "module": "Invitations, password reset, report delivery", "env": "smtp_host", "kind": "server"},
    "openstreetmap": {"label": "OpenStreetMap Nominatim", "module": "Geocoding for maps", "env": None, "kind": "public"},
}


@router.get("/integrations")
async def integrations(c: Ctx = Depends(agency_ctx)):
    stored = {i.provider: i for i in (await c.db.scalars(select(IntegrationConfig).where(IntegrationConfig.workspace_id == c.ws_id))).all()}
    out = []
    for key, meta in INTEGRATIONS.items():
        env_val = getattr(settings, meta["env"]) if meta["env"] else None
        st = stored.get(key)
        if meta["kind"] == "public":
            status = "connected"
        elif meta["kind"] == "oauth":
            status = "pending_credentials" if not env_val else "requires_owner_authorisation"
        elif st and st.encrypted_config:
            status = st.status
        elif env_val:
            status = "configured"
        else:
            status = "keyless_limited" if meta.get("keyless") else "pending_credentials"
        out.append({"key": key, **meta, "status": status, "source": "workspace" if st and st.encrypted_config else "server" if env_val else None,
                    "masked": mask(decrypt_secret(st.encrypted_config)) if st and st.encrypted_config else (mask(env_val) if env_val and meta["kind"] != "public" else None),
                    "last_checked_at": st.last_checked_at.isoformat() if st and st.last_checked_at else None,
                    "last_error": st.last_error if st else None, "editable": meta["kind"] == "key"})
    return {"integrations": out, "llm_chains": status_snapshot()}


class KeyIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=500)


@router.put("/integrations/{key}")
async def save_key(key: str, body: KeyIn, c: Ctx = Depends(agency_ctx)):
    c.require_owner()
    if key not in INTEGRATIONS or INTEGRATIONS[key]["kind"] != "key":
        raise HTTPException(400, "This integration is configured on the server, not per workspace")
    st = await c.db.scalar(select(IntegrationConfig).where(IntegrationConfig.workspace_id == c.ws_id, IntegrationConfig.provider == key))
    if not st:
        st = IntegrationConfig(workspace_id=c.ws_id, provider=key)
        c.db.add(st)
    st.encrypted_config = encrypt_secret(body.api_key.strip())
    st.status, st.last_error = "unverified", None
    await c.audit("integration.key_saved", "integration", key)
    await c.db.commit()
    return await test_integration(key, c)


@router.delete("/integrations/{key}")
async def delete_key(key: str, c: Ctx = Depends(agency_ctx)):
    c.require_owner()
    st = await c.db.scalar(select(IntegrationConfig).where(IntegrationConfig.workspace_id == c.ws_id, IntegrationConfig.provider == key))
    if st:
        await c.db.delete(st)
        await c.audit("integration.key_removed", "integration", key)
        await c.db.commit()
    return {"ok": True}


@router.post("/integrations/{key}/test")
async def test_integration(key: str, c: Ctx = Depends(agency_ctx)):
    if key not in INTEGRATIONS:
        raise HTTPException(404, "Unknown integration")
    st = await c.db.scalar(select(IntegrationConfig).where(IntegrationConfig.workspace_id == c.ws_id, IntegrationConfig.provider == key))
    k = decrypt_secret(st.encrypted_config) if st and st.encrypted_config else (getattr(settings, INTEGRATIONS[key]["env"]) if INTEGRATIONS[key]["env"] else None)
    ok, err, detail = False, None, None
    t = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=30) as h:
            if key in ("groq", "gemini"):
                models = list(dict.fromkeys((key, x["model"]) for x in status_snapshot() if x["provider"] == key))[:4]
                res = await complete("Reply with OK.", "ping", models=models, max_tokens=20, purpose="integration test")
                ok, detail = True, f"{res.provider}:{res.model} responded"
            elif key == "pagespeed":
                params = {"url": "https://example.com/", "category": "performance"}
                if k:
                    params["key"] = k
                r = await h.get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed", params=params, timeout=90)
                ok, err = r.status_code == 200, None if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:200]}"
            elif key == "google_places":
                if not k:
                    raise ValueError("No key configured")
                r = await h.post("https://places.googleapis.com/v1/places:searchText", json={"textQuery": "coffee in London", "maxResultCount": 1},
                                 headers={"X-Goog-Api-Key": k, "X-Goog-FieldMask": "places.id"})
                ok, err = r.status_code == 200, None if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:200]}"
            elif key == "serpapi":
                if not k:
                    raise ValueError("No key configured")
                r = await h.get("https://serpapi.com/account.json", params={"api_key": k})  # free: uses no searches
                ok, err = r.status_code == 200, None if r.status_code == 200 else f"HTTP {r.status_code}"
                if ok:
                    acc = r.json()
                    detail = f"{acc.get('plan_name') or 'Plan'}: {acc.get('total_searches_left')} searches left this month"
            elif key == "openstreetmap":
                r = await h.get("https://nominatim.openstreetmap.org/status.php?format=json", headers={"User-Agent": "GrowthIntelligence/1.0"})
                ok, err = r.status_code == 200, None if r.status_code == 200 else f"HTTP {r.status_code}"
            else:
                err = "Connection test not available: credentials or owner authorisation required"
    except Exception as e:
        err = f"{type(e).__name__}: {str(e)[:250]}"
    if st:
        st.status, st.last_error, st.last_checked_at = ("connected" if ok else "error"), err, utcnow()
        await c.db.commit()
    return {"key": key, "ok": ok, "error": err, "detail": detail, "elapsed_ms": int((time.perf_counter() - t) * 1000)}


# ============================================================ platform admin
@admin.get("/overview")
async def overview(db=Depends(get_db)):
    since = utcnow() - timedelta(days=30)
    return {
        "workspaces": await db.scalar(select(func.count(Workspace.id))),
        "users": await db.scalar(select(func.count(User.id))),
        "investigations_30d": await db.scalar(select(func.count(Investigation.id)).where(Investigation.created_at >= since)),
        "failed_30d": await db.scalar(select(func.count(Investigation.id)).where(Investigation.created_at >= since, Investigation.status == "failed")),
        "llm_calls_30d": await db.scalar(select(func.count(UsageRecord.id)).where(UsageRecord.created_at >= since)),
        "llm_cost_30d": round(await db.scalar(select(func.coalesce(func.sum(UsageRecord.est_cost_usd), 0)).where(UsageRecord.created_at >= since)) or 0, 4),
    }


@admin.get("/workspaces")
async def admin_workspaces(db=Depends(get_db)):
    rows = (await db.scalars(select(Workspace).order_by(Workspace.created_at.desc()))).all()
    out = []
    for w in rows:
        out.append(row(w, exclude={"logo_path", "default_terms", "pricing_rules"}) | {
            "members": await db.scalar(select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == w.id)),
            "investigations": await db.scalar(select(func.count(Investigation.id)).where(Investigation.workspace_id == w.id))})
    return out


class WsAdminPatch(BaseModel):
    is_suspended: bool | None = None
    plan: str | None = Field(default=None, max_length=40)
    monthly_investigation_limit: int | None = Field(default=None, ge=0, le=100000)


@admin.patch("/workspaces/{ws_id}")
async def admin_patch_ws(ws_id: str, body: WsAdminPatch, db=Depends(get_db), user: User = Depends(platform_admin)):
    w = await db.get(Workspace, ws_id)
    if not w:
        raise HTTPException(404, "Workspace not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(w, k, v)
    db.add(AuditLog(user_id=user.id, workspace_id=ws_id, action="admin.workspace_updated", meta=body.model_dump(exclude_unset=True), created_at=utcnow()))
    await db.commit()
    return {"ok": True}


@admin.get("/users")
async def admin_users(db=Depends(get_db)):
    rows = (await db.scalars(select(User).order_by(User.created_at.desc()))).all()
    return [row(u, exclude={"password_hash", "google_sub", "token_version"}) for u in rows]


class UserAdminPatch(BaseModel):
    is_active: bool | None = None
    is_platform_admin: bool | None = None


@admin.patch("/users/{user_id}")
async def admin_patch_user(user_id: str, body: UserAdminPatch, db=Depends(get_db), me: User = Depends(platform_admin)):
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == me.id and (body.is_active is False or body.is_platform_admin is False):
        raise HTTPException(400, "You cannot deactivate or demote yourself")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(u, k, v)
    if body.is_active is False:
        u.token_version += 1
    db.add(AuditLog(user_id=me.id, action="admin.user_updated", target_type="user", target_id=user_id, meta=body.model_dump(exclude_unset=True), created_at=utcnow()))
    await db.commit()
    return {"ok": True}


@admin.get("/usage")
async def admin_usage(db=Depends(get_db)):
    since = utcnow() - timedelta(days=30)
    rows = (await db.execute(select(UsageRecord.workspace_id, UsageRecord.provider, UsageRecord.model, UsageRecord.status, func.count(),
                                    func.sum(UsageRecord.prompt_tokens + UsageRecord.completion_tokens), func.sum(UsageRecord.est_cost_usd), func.avg(UsageRecord.latency_ms))
                             .where(UsageRecord.created_at >= since).group_by(UsageRecord.workspace_id, UsageRecord.provider, UsageRecord.model, UsageRecord.status).order_by(func.count().desc()))).all()
    names = dict((await db.execute(select(Workspace.id, Workspace.name))).all())
    return [{"workspace": names.get(w, "—"), "provider": p, "model": m, "status": s, "calls": n, "tokens": t or 0,
             "est_cost_usd": round(cst or 0, 4), "avg_latency_ms": int(lat or 0)} for w, p, m, s, n, t, cst, lat in rows]


@admin.get("/health")
async def admin_health(db=Depends(get_db)):
    checks = {}
    t = time.perf_counter()
    try:
        await db.execute(text("select 1"))
        checks["database"] = {"ok": True, "latency_ms": int((time.perf_counter() - t) * 1000)}
    except Exception as e:
        checks["database"] = {"ok": False, "error": str(e)[:200]}
    t = time.perf_counter()
    try:
        await redis_client().ping()
        checks["redis"] = {"ok": True, "latency_ms": int((time.perf_counter() - t) * 1000)}
    except Exception as e:
        checks["redis"] = {"ok": False, "error": str(e)[:200]}
    workers = (await db.scalars(select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen.desc()))).all()
    live = [w for w in workers if w.last_seen > utcnow() - timedelta(seconds=60)]
    checks["workers"] = {"ok": bool(live), "live": len(live),
                         "list": [{"id": w.worker_id, "last_seen": w.last_seen.isoformat(), "info": w.info,
                                   "alive": w.last_seen > utcnow() - timedelta(seconds=60)} for w in workers[:10]]}
    q = dict((await db.execute(select(Job.status, func.count()).group_by(Job.status))).all())
    checks["queue"] = {"ok": True, **q}
    du = shutil.disk_usage(settings.data_dir)
    checks["storage"] = {"ok": du.free > 1_000_000_000, "free_gb": round(du.free / 1e9, 1),
                         "data_mb": round(sum(f.stat().st_size for f in settings.data_dir.rglob("*") if f.is_file()) / 1e6, 1)}
    checks["llm"] = {"ok": any(x["configured"] for x in status_snapshot()), "chains": status_snapshot(),
                     "note": "Cooldowns shown are this API process's view; the worker keeps its own."}
    return checks


@admin.get("/logs")
async def admin_logs(db=Depends(get_db)):
    audit = (await db.execute(select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id).order_by(AuditLog.created_at.desc()).limit(200))).all()
    failed = (await db.scalars(select(Investigation).where(Investigation.status.in_(["failed", "partially_completed"]))
                               .order_by(Investigation.updated_at.desc()).limit(50))).all()
    jobs = (await db.scalars(select(Job).where(Job.status == "failed").order_by(Job.created_at.desc()).limit(50))).all()
    llm_errors = (await db.scalars(select(UsageRecord).where(UsageRecord.status != "ok").order_by(UsageRecord.created_at.desc()).limit(100))).all()
    return {"audit": [row(a) | {"email": e} for a, e in audit],
            "failed_investigations": [{"id": i.id, "workspace_id": i.workspace_id, "business_name": i.business_name, "url": i.url,
                                       "status": i.status, "error": i.error, "phase": i.phase_detail, "updated_at": i.updated_at.isoformat()} for i in failed],
            "failed_jobs": [row(j) for j in jobs], "llm_errors": [row(u) for u in llm_errors]}
