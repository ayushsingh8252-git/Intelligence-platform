from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import AGENTS, ALL_MODULES, domain_placeholder
from app.api.deps import Ctx, agency_ctx, not_found, rate_limit, row
from app.core.config import settings
from app.core.db import utcnow
from app.core.events import events_channel, frames_channel, last_frame_key, redis_client, serialize_event
from app.crawler.safe_http import UnsafeURLError, validate_url
from app.models import (
    AgentRun, BrowserArtifact, Client, Competitor, Finding, Investigation, InvestigationEvent, InvestigationPage, Job,
    Report, RoadmapItem,
)
from app.models.investigation import TERMINAL_STATUSES
from app.workers.runner import enqueue

router = APIRouter(prefix="/investigations", tags=["investigations"])
artifacts_router = APIRouter(prefix="/artifacts", tags=["artifacts"])

DEPTHS = {
    "quick": {"label": "Quick scan", "pages": settings.crawl_max_pages_quick, "browser_pages": 2,
              "description": "Homepage-focused crawl, browser inspection of 2 pages, all selected agents with lighter inputs."},
    "standard": {"label": "Standard investigation", "pages": settings.crawl_max_pages_standard, "browser_pages": settings.browser_max_pages,
                 "description": "Key pages and services crawled, live browser inspection with mobile pass, full agent team."},
    "deep": {"label": "Deep investigation", "pages": settings.crawl_max_pages_deep, "browser_pages": settings.browser_max_pages,
             "description": "Broader crawl for larger sites; same agents with more evidence. Takes longer."},
}


def _clean_list(v: list[str]) -> list[str]:
    return [x.strip()[:200] for x in v if x and x.strip()][:30]


class InvestigationIn(BaseModel):
    """Only `url` is required: missing business details are read from the site during the audit."""

    url: str = Field(min_length=3, max_length=1000)
    business_name: str | None = Field(default=None, max_length=200)
    industry: str | None = Field(default=None, max_length=200)
    business_type: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    service_areas: list[str] = Field(default_factory=list)
    language: str | None = Field(default=None, max_length=40)
    services: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    target_audience: str | None = Field(default=None, max_length=2000)
    competitors: list[str] = Field(default_factory=list)
    objective: str | None = Field(default=None, max_length=2000)
    conversion_goal: str | None = Field(default=None, max_length=200)
    modules: list[str] = Field(default_factory=lambda: list(ALL_MODULES))
    depth: str = Field(default="standard", pattern=r"^(quick|standard|deep)$")
    client_id: str | None = None
    create_client: bool = True

    _c1 = field_validator("service_areas", "services", "products", "competitors")(lambda cls, v: _clean_list(v))

    @field_validator("business_name", "industry", "business_type", "country", "city", "language", "target_audience",
                     "objective", "conversion_goal")
    @classmethod
    def blank_is_none(cls, v: str | None) -> str | None:
        return (v.strip() or None) if isinstance(v, str) else v

    @field_validator("modules")
    @classmethod
    def mods(cls, v: list[str]) -> list[str]:
        bad = [m for m in v if m not in ALL_MODULES]
        if bad:
            raise ValueError(f"Unknown modules: {bad}")
        if not v:
            raise ValueError("Select at least one module")
        return v


def inv_summary(i: Investigation) -> dict:
    return row(i, exclude={"plan", "business_context", "summary", "data_availability"})


@router.get("/options")
async def options(c: Ctx = Depends(agency_ctx)):
    return {"modules": ALL_MODULES, "depths": DEPTHS, "agents": AGENTS}


def _site_key(url: str | None) -> str | None:
    host = (urlsplit(url if "://" in (url or "") else f"//{url}").hostname or "") if url else ""
    host = host.lower().removeprefix("www.")
    return host or None


async def _client_for_site(c: Ctx, url: str) -> str | None:
    key = _site_key(url)
    rows = (await c.db.execute(select(Client.id, Client.website).where(Client.workspace_id == c.ws_id, Client.website.is_not(None))
                               .order_by(Client.created_at))).all()
    return next((cid for cid, site in rows if key and _site_key(site) == key), None)


@router.post("", dependencies=[Depends(rate_limit("create_investigation", 30, 3600))])
async def create(body: InvestigationIn, c: Ctx = Depends(agency_ctx)):
    c.require_run()
    try:
        url = await validate_url(body.url)
    except UnsafeURLError as e:
        raise HTTPException(400, f"URL not allowed: {e}")
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = await c.db.scalar(select(func.count(Investigation.id)).where(Investigation.workspace_id == c.ws_id,
                                                                        Investigation.created_at >= month_start))
    if used >= c.workspace.monthly_investigation_limit:
        raise HTTPException(402, "Monthly investigation limit reached for this workspace plan")
    running = await c.db.scalar(select(Investigation.id).where(Investigation.workspace_id == c.ws_id, Investigation.url == url,
                                                               Investigation.status.notin_(TERMINAL_STATUSES)))
    if running:
        raise HTTPException(409, json.dumps({"message": "An investigation of this URL is already running", "id": running}))
    # One-URL start: the name is a domain placeholder until the orchestrator reads the real one from the site.
    business_name = body.business_name or domain_placeholder(url)
    client_id = body.client_id
    if client_id:
        if not await c.db.scalar(select(Client.id).where(Client.id == client_id, Client.workspace_id == c.ws_id)):
            raise not_found("Client")
    elif body.create_client and (existing := await _client_for_site(c, url)):
        client_id = existing  # same website as a client we already have: attach the run to it, don't duplicate
    elif body.create_client:
        cl = Client(workspace_id=c.ws_id, name=business_name, website=url, industry=body.industry,
                    business_type=body.business_type, country=body.country, city=body.city,
                    service_areas=body.service_areas, created_by=c.user.id)
        c.db.add(cl)
        await c.db.flush()
        client_id = cl.id
    prev = await c.db.scalar(select(Investigation.id).where(Investigation.client_id == client_id, Investigation.workspace_id == c.ws_id)
                             .order_by(Investigation.created_at.desc())) if client_id else None
    data = body.model_dump(exclude={"client_id", "create_client", "url"}) | {"business_name": business_name}
    inv = Investigation(workspace_id=c.ws_id, client_id=client_id, created_by=c.user.id, url=url,
                        previous_investigation_id=prev, status="queued", **data)
    c.db.add(inv)
    await c.db.flush()
    await c.audit("investigation.created", "investigation", inv.id, client_id=client_id, url=url, depth=body.depth)
    await c.db.commit()
    await enqueue("investigation", inv.id, c.ws_id)
    return inv_summary(inv)


async def clone_investigation(db: AsyncSession, template_id: str, schedule_id: str | None = None, user_id: str | None = None) -> str:
    t = await db.get(Investigation, template_id)
    prev = await db.scalar(select(Investigation.id).where(Investigation.client_id == t.client_id, Investigation.workspace_id == t.workspace_id)
                           .order_by(Investigation.created_at.desc())) if t.client_id else template_id
    fields = ("workspace_id", "client_id", "url", "business_name", "industry", "business_type", "country", "city", "service_areas",
              "language", "services", "products", "target_audience", "competitors", "objective", "conversion_goal", "modules", "depth")
    inv = Investigation(**{f: getattr(t, f) for f in fields}, created_by=user_id or t.created_by, previous_investigation_id=prev,
                        schedule_id=schedule_id, status="queued")
    db.add(inv)
    await db.flush()
    return inv.id


async def get_inv(c: Ctx, inv_id: str) -> Investigation:
    inv = await c.db.scalar(select(Investigation).where(Investigation.id == inv_id, Investigation.workspace_id == c.ws_id))
    if not inv:
        raise not_found("Investigation")
    return inv


@router.get("")
async def list_investigations(status: str | None = None, client_id: str | None = None, q: str | None = None,
                              since: datetime | None = None, until: datetime | None = None, limit: int = Query(100, le=500),
                              c: Ctx = Depends(agency_ctx)):
    stmt = select(Investigation).where(Investigation.workspace_id == c.ws_id)
    if status:
        stmt = stmt.where(Investigation.status.in_(status.split(",")))
    if client_id:
        stmt = stmt.where(Investigation.client_id == client_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Investigation.business_name).like(like), func.lower(Investigation.url).like(like)))
    if since:
        stmt = stmt.where(Investigation.created_at >= since)
    if until:
        stmt = stmt.where(Investigation.created_at <= until)
    rows = (await c.db.scalars(stmt.order_by(Investigation.created_at.desc()).limit(limit))).all()
    return [inv_summary(i) for i in rows]


@router.get("/{inv_id}")
async def detail(inv_id: str, c: Ctx = Depends(agency_ctx)):
    inv = await get_inv(c, inv_id)
    runs = (await c.db.scalars(select(AgentRun).where(AgentRun.investigation_id == inv.id))).all()
    order = list(AGENTS)
    runs = sorted(runs, key=lambda r: order.index(r.agent_key) if r.agent_key in order else 99)
    sev = dict((await c.db.execute(select(Finding.severity, func.count()).where(Finding.investigation_id == inv.id, Finding.status != "dismissed")
                                   .group_by(Finding.severity))).all())
    cats = dict((await c.db.execute(select(Finding.category, func.count()).where(Finding.investigation_id == inv.id, Finding.status != "dismissed")
                                    .group_by(Finding.category))).all())
    ev = dict((await c.db.execute(select(Finding.evidence_type, func.count()).where(Finding.investigation_id == inv.id, Finding.status != "dismissed")
                                  .group_by(Finding.evidence_type))).all())
    report = await c.db.scalar(select(Report).where(Report.investigation_id == inv.id).order_by(Report.created_at.desc()))
    rec = await c.db.scalar(select(BrowserArtifact).where(BrowserArtifact.investigation_id == inv.id, BrowserArtifact.kind == "recording"))
    shots = await c.db.scalar(select(func.count(BrowserArtifact.id)).where(BrowserArtifact.investigation_id == inv.id, BrowserArtifact.kind == "screenshot"))
    job = await c.db.scalar(select(Job).where(Job.ref_id == inv.id, Job.kind == "investigation").order_by(Job.created_at.desc()))
    return {
        "investigation": row(inv),
        "agents": [row(r, exclude={"output"}) | {"name": AGENTS.get(r.agent_key, {}).get("name"), "summary": (r.output or {}).get("summary"),
                                                 "partial": (r.output or {}).get("partial")} for r in runs],
        "agent_outputs": {r.agent_key: (r.output or {}).get("data", {}) for r in runs if r.agent_key not in ("crawler",)},
        "crawl": {k: v for k, v in ((next((r for r in runs if r.agent_key == "crawler"), None) or AgentRun()).output or {}).get("data", {}).items() if k != "browser"},
        "severity_counts": sev, "category_counts": cats, "evidence_counts": ev,
        "report": row(report, exclude={"pdf_path"}) if report else None,
        "recording": row(rec, exclude={"path"}) if rec else None, "screenshots": shots or 0,
        "job": row(job) if job else None,
    }


@router.get("/{inv_id}/events")
async def events(inv_id: str, after: int = 0, limit: int = Query(2000, le=5000), c: Ctx = Depends(agency_ctx)):
    await get_inv(c, inv_id)
    rows = (await c.db.scalars(select(InvestigationEvent).where(InvestigationEvent.investigation_id == inv_id, InvestigationEvent.seq > after)
                               .order_by(InvestigationEvent.seq).limit(limit))).all()
    return [serialize_event(e) for e in rows]


async def _subscribe(channel: str):
    pubsub = redis_client().pubsub()
    await pubsub.subscribe(channel)
    return pubsub


async def _close(pubsub) -> None:
    if pubsub is None:
        return
    try:
        await pubsub.unsubscribe()
    except Exception:  # the connection may already be gone
        pass
    await pubsub.aclose()


@router.get("/{inv_id}/stream")
async def stream(inv_id: str, request: Request, c: Ctx = Depends(agency_ctx)):
    """Server-sent events: replay from Last-Event-ID (or ?after=) then live. Ordered by per-investigation seq."""
    await get_inv(c, inv_id)
    last = request.headers.get("last-event-id") or request.query_params.get("after") or "0"
    try:
        last_seq = int(last)
    except ValueError:
        last_seq = 0
    from app.core.db import SessionLocal

    async def from_db(after: int, before: int | None = None) -> list[InvestigationEvent]:
        async with SessionLocal() as db:
            stmt = select(InvestigationEvent).where(InvestigationEvent.investigation_id == inv_id, InvestigationEvent.seq > after)
            if before is not None:
                stmt = stmt.where(InvestigationEvent.seq < before)
            return list((await db.scalars(stmt.order_by(InvestigationEvent.seq))).all())

    async def gen():
        nonlocal last_seq
        pubsub = None
        try:
            yield "retry: 3000\n\n"
            idle = 0
            while not await request.is_disconnected():
                if pubsub is None:
                    # (Re)subscribe first, then replay from the durable store, so nothing published in between is lost.
                    pubsub = await _subscribe(events_channel(inv_id))
                    for e in await from_db(last_seq):
                        last_seq = e.seq
                        yield f"id: {e.seq}\nevent: investigation\ndata: {json.dumps(serialize_event(e))}\n\n"
                try:
                    msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                except RedisConnectionError:
                    await _close(pubsub)
                    pubsub = None
                    await asyncio.sleep(0.5)
                    continue
                if msg and msg.get("type") == "message":
                    data = json.loads(msg["data"])
                    if data["seq"] <= last_seq:
                        continue
                    if data["seq"] > last_seq + 1:  # gap: fill from durable store
                        for e in await from_db(last_seq, data["seq"]):
                            yield f"id: {e.seq}\nevent: investigation\ndata: {json.dumps(serialize_event(e))}\n\n"
                    last_seq = data["seq"]
                    yield f"id: {data['seq']}\nevent: investigation\ndata: {json.dumps(data)}\n\n"
                    idle = 0
                else:
                    idle += 1
                    if idle % 15 == 0:
                        yield ": keepalive\n\n"
        finally:
            await _close(pubsub)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.get("/{inv_id}/browser/stream")
async def browser_stream(inv_id: str, request: Request, c: Ctx = Depends(agency_ctx)):
    """Live Chromium screencast frames (JPEG, base64) for this investigation's browser session only."""
    inv = await get_inv(c, inv_id)

    async def gen():
        pubsub = None
        try:
            try:
                lf = await redis_client().get(last_frame_key(inv_id))
            except RedisConnectionError:
                lf = None
            if lf:
                yield f"event: frame\ndata: {lf.decode()}\n\n"
            idle = 0
            while not await request.is_disconnected():
                try:
                    if pubsub is None:
                        pubsub = await _subscribe(frames_channel(inv_id))
                    msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                    # A live view only needs the newest frame: drop any backlog so this subscriber never falls behind
                    # (Redis disconnects pub/sub clients whose output buffer grows too large).
                    while msg is not None:
                        nxt = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0)
                        if nxt is None:
                            break
                        msg = nxt
                except RedisConnectionError:
                    await _close(pubsub)
                    pubsub = None
                    await asyncio.sleep(0.5)
                    continue
                if msg and msg.get("type") == "message":
                    yield f"event: frame\ndata: {msg['data'].decode()}\n\n"
                    idle = 0
                else:
                    idle += 1
                    if idle % 10 == 0:
                        yield ": keepalive\n\n"
        finally:
            await _close(pubsub)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/{inv_id}/pages")
async def pages(inv_id: str, c: Ctx = Depends(agency_ctx)):
    await get_inv(c, inv_id)
    rows = (await c.db.scalars(select(InvestigationPage).where(InvestigationPage.investigation_id == inv_id).order_by(InvestigationPage.depth, InvestigationPage.fetched_at))).all()
    return [row(p, exclude={"text_excerpt", "jsonld", "links_internal", "links_external"})
            | {"internal_links": len(p.links_internal or []), "external_links": len(p.links_external or [])} for p in rows]


@router.get("/{inv_id}/pages/{page_id}")
async def page_detail(inv_id: str, page_id: str, c: Ctx = Depends(agency_ctx)):
    await get_inv(c, inv_id)
    p = await c.db.scalar(select(InvestigationPage).where(InvestigationPage.id == page_id, InvestigationPage.investigation_id == inv_id))
    if not p:
        raise not_found("Page")
    return row(p)


@router.get("/{inv_id}/artifacts")
async def artifacts(inv_id: str, c: Ctx = Depends(agency_ctx)):
    await get_inv(c, inv_id)
    rows = (await c.db.scalars(select(BrowserArtifact).where(BrowserArtifact.investigation_id == inv_id).order_by(BrowserArtifact.created_at))).all()
    return [row(a, exclude={"path"}) for a in rows]


@router.get("/{inv_id}/competitors")
async def competitors(inv_id: str, c: Ctx = Depends(agency_ctx)):
    inv = await get_inv(c, inv_id)
    rows = (await c.db.scalars(select(Competitor).where(Competitor.investigation_id == inv.id).order_by(Competitor.created_at))).all()
    tgt = await c.db.scalar(select(AgentRun).where(AgentRun.investigation_id == inv.id, AgentRun.agent_key == "competitor"))
    loc = await c.db.scalar(select(AgentRun).where(AgentRun.investigation_id == inv.id, AgentRun.agent_key == "local"))
    return {"competitors": [row(x) for x in rows],
            "target": ((tgt.output or {}).get("data", {}) if tgt else {}).get("target_profile"),
            "positioning_summary": ((tgt.output or {}).get("data", {}) if tgt else {}).get("positioning_summary"),
            "location": ((loc.output or {}).get("data", {}) if loc else {}).get("location"),
            "business_name": inv.business_name, "website": inv.url}


@router.get("/{inv_id}/roadmap")
async def roadmap(inv_id: str, c: Ctx = Depends(agency_ctx)):
    await get_inv(c, inv_id)
    items = (await c.db.scalars(select(RoadmapItem).where(RoadmapItem.investigation_id == inv_id).order_by(RoadmapItem.position))).all()
    fids = {f for i in items for f in i.finding_ids}
    titles = dict((await c.db.execute(select(Finding.id, Finding.title).where(Finding.id.in_(fids)))).all()) if fids else {}
    return [row(i) | {"findings": [{"id": f, "title": titles.get(f)} for f in i.finding_ids if f in titles]} for i in items]


class RoadmapPatch(BaseModel):
    status: str = Field(pattern=r"^(not_started|in_progress|done|blocked)$")


@router.patch("/{inv_id}/roadmap/{item_id}")
async def patch_roadmap(inv_id: str, item_id: str, body: RoadmapPatch, c: Ctx = Depends(agency_ctx)):
    await get_inv(c, inv_id)
    it = await c.db.scalar(select(RoadmapItem).where(RoadmapItem.id == item_id, RoadmapItem.investigation_id == inv_id))
    if not it:
        raise not_found("Roadmap item")
    it.status = body.status
    await c.db.commit()
    return row(it)


@router.post("/{inv_id}/cancel")
async def cancel(inv_id: str, c: Ctx = Depends(agency_ctx)):
    inv = await get_inv(c, inv_id)
    if inv.status in TERMINAL_STATUSES:
        raise HTTPException(400, "Investigation already finished")
    inv.cancel_requested = True
    job = await c.db.scalar(select(Job).where(Job.ref_id == inv.id, Job.kind == "investigation", Job.status == "queued"))
    if job:
        job.status = "cancelled"
        inv.status = "cancelled"
        inv.completed_at = utcnow()
    await c.audit("investigation.cancel_requested", "investigation", inv.id, client_id=inv.client_id)
    await c.db.commit()
    return {"ok": True}


@router.post("/{inv_id}/rerun")
async def rerun(inv_id: str, c: Ctx = Depends(agency_ctx)):
    c.require_run()
    inv = await get_inv(c, inv_id)
    new_id = await clone_investigation(c.db, inv.id, user_id=c.user.id)
    await c.audit("investigation.rerun", "investigation", new_id, client_id=inv.client_id, source=inv.id)
    await c.db.commit()
    await enqueue("investigation", new_id, c.ws_id)
    return {"id": new_id}


@router.delete("/{inv_id}")
async def delete(inv_id: str, c: Ctx = Depends(agency_ctx)):
    c.require_owner()
    inv = await get_inv(c, inv_id)
    if inv.status not in TERMINAL_STATUSES:
        raise HTTPException(400, "Cancel the investigation before deleting it")
    arts = (await c.db.scalars(select(BrowserArtifact).where(BrowserArtifact.investigation_id == inv.id))).all()
    for a in arts:
        Path(a.path).unlink(missing_ok=True)
    await c.db.delete(inv)
    await c.audit("investigation.deleted", "investigation", inv_id)
    await c.db.commit()
    return {"ok": True}


# ---------------- artifact files (screenshots / recordings): tenant-checked
@artifacts_router.get("/{artifact_id}/file")
async def artifact_file(artifact_id: str, download: bool = False, c: Ctx = Depends(agency_ctx)):
    a = await c.db.scalar(select(BrowserArtifact).join(Investigation, Investigation.id == BrowserArtifact.investigation_id)
                          .where(BrowserArtifact.id == artifact_id, Investigation.workspace_id == c.ws_id))
    if not a or not Path(a.path).exists():
        raise not_found("Artifact")
    media = "video/webm" if a.kind == "recording" else "image/jpeg"
    headers = {"Cache-Control": "private, max-age=3600"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{a.kind}-{a.investigation_id[:8]}{Path(a.path).suffix}"'
    return FileResponse(a.path, media_type=media, headers=headers)
