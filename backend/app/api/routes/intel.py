"""AI visibility, monitoring (schedules + comparison), dashboard and local/competitor aggregates."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, literal_column, select

from app.api.deps import Ctx, agency_ctx, not_found, row
from app.core.db import utcnow
from app.llm.router import LLMContext, LLMUnavailable
from app.models import (
    AgentRun, AuditLog, Client, Competitor, Finding, Investigation, InvestigationPage, Proposal, Report, ScheduledJob, User, VisibilityProject,
    VisibilityPrompt, VisibilityResult, VisibilityRun,
)
from app.models.investigation import TERMINAL_STATUSES
from app.visibility.service import provider_catalog, suggest_prompts
from app.workers.runner import enqueue

router = APIRouter(tags=["intelligence"])


# ============================================================ AI visibility
class CompetitorRef(BaseModel):
    name: str = Field(max_length=200)
    domain: str | None = Field(default=None, max_length=300)


class VisProjectIn(BaseModel):
    client_id: str | None = None
    brand_name: str = Field(min_length=1, max_length=200)
    brand_domain: str | None = Field(default=None, max_length=300)
    aliases: list[str] = Field(default_factory=list)
    industry: str | None = None
    country: str | None = None
    city: str | None = None
    competitors: list[CompetitorRef] = Field(default_factory=list, max_length=15)
    topics: list[str] = Field(default_factory=list)
    providers: list[str] = Field(default_factory=lambda: ["gemini_search", "gemini", "groq_oss"])


@router.get("/visibility/providers")
async def vis_providers(c: Ctx = Depends(agency_ctx)):
    return [{k: v for k, v in p.items() if k != "models"} | {"models": [f"{a}:{b}" for a, b in p["models"]]} for p in provider_catalog()]


@router.get("/visibility/projects")
async def vis_projects(c: Ctx = Depends(agency_ctx)):
    rows = (await c.db.scalars(select(VisibilityProject).where(VisibilityProject.workspace_id == c.ws_id).order_by(VisibilityProject.created_at.desc()))).all()
    out = []
    for p in rows:
        last = await c.db.scalar(select(VisibilityRun).where(VisibilityRun.project_id == p.id).order_by(VisibilityRun.created_at.desc()))
        n = await c.db.scalar(select(func.count(VisibilityPrompt.id)).where(VisibilityPrompt.project_id == p.id, VisibilityPrompt.approved.is_(True)))
        out.append(row(p) | {"approved_prompts": n, "last_run": row(last) if last else None})
    return out


async def _proj(c: Ctx, pid: str) -> VisibilityProject:
    p = await c.db.scalar(select(VisibilityProject).where(VisibilityProject.id == pid, VisibilityProject.workspace_id == c.ws_id))
    if not p:
        raise not_found("Visibility project")
    return p


@router.post("/visibility/projects")
async def create_vis(body: VisProjectIn, c: Ctx = Depends(agency_ctx)):
    if body.client_id and not await c.db.scalar(select(Client.id).where(Client.id == body.client_id, Client.workspace_id == c.ws_id)):
        raise not_found("Client")
    data = body.model_dump()
    data["competitors"] = [x.model_dump() for x in body.competitors]
    p = VisibilityProject(workspace_id=c.ws_id, **data)
    c.db.add(p)
    await c.db.commit()
    return row(p)


@router.patch("/visibility/projects/{pid}")
async def update_vis(pid: str, body: VisProjectIn, c: Ctx = Depends(agency_ctx)):
    p = await _proj(c, pid)
    data = body.model_dump()
    data["competitors"] = [x.model_dump() for x in body.competitors]
    for k, v in data.items():
        setattr(p, k, v)
    await c.db.commit()
    return row(p)


@router.delete("/visibility/projects/{pid}")
async def delete_vis(pid: str, c: Ctx = Depends(agency_ctx)):
    p = await _proj(c, pid)
    await c.db.delete(p)
    await c.db.commit()
    return {"ok": True}


@router.get("/visibility/projects/{pid}")
async def vis_detail(pid: str, c: Ctx = Depends(agency_ctx)):
    p = await _proj(c, pid)
    prompts = (await c.db.scalars(select(VisibilityPrompt).where(VisibilityPrompt.project_id == p.id).order_by(VisibilityPrompt.created_at))).all()
    runs = (await c.db.scalars(select(VisibilityRun).where(VisibilityRun.project_id == p.id).order_by(VisibilityRun.created_at))).all()
    trend = [{"run_id": r.id, "at": (r.completed_at or r.created_at).isoformat(), "responses": (r.summary or {}).get("responses", 0),
              "brand_mentions": (r.summary or {}).get("brand_mentions", 0),
              "competitor_mentions": (r.summary or {}).get("competitor_mentions", {}),
              "by_provider": (r.summary or {}).get("by_provider", {})} for r in runs if r.status == "completed"]
    return {"project": row(p), "prompts": [row(x) for x in prompts], "runs": [row(r) for r in reversed(runs)], "trend": trend}


@router.post("/visibility/projects/{pid}/suggest")
async def vis_suggest(pid: str, c: Ctx = Depends(agency_ctx)):
    p = await _proj(c, pid)
    try:
        texts = await suggest_prompts(p, LLMContext(workspace_id=c.ws_id, agent_key="visibility"))
    except LLMUnavailable as e:
        raise HTTPException(503, f"No AI model available to suggest prompts right now: {str(e)[:200]}")
    existing = {x.lower() for x in (await c.db.scalars(select(VisibilityPrompt.text).where(VisibilityPrompt.project_id == p.id))).all()}
    for t in texts:
        if t.lower() not in existing:
            c.db.add(VisibilityPrompt(project_id=p.id, text=t, source="ai_suggested", approved=False))
    await c.db.commit()
    return await vis_detail(pid, c)


class PromptIn(BaseModel):
    text: str = Field(min_length=5, max_length=500)
    topic: str | None = None
    approved: bool = True


@router.post("/visibility/projects/{pid}/prompts")
async def add_prompt(pid: str, body: PromptIn, c: Ctx = Depends(agency_ctx)):
    p = await _proj(c, pid)
    c.db.add(VisibilityPrompt(project_id=p.id, source="user", **body.model_dump()))
    await c.db.commit()
    return await vis_detail(pid, c)


class PromptPatch(BaseModel):
    text: str | None = Field(default=None, min_length=5, max_length=500)
    approved: bool | None = None
    active: bool | None = None


@router.patch("/visibility/prompts/{prompt_id}")
async def patch_prompt(prompt_id: str, body: PromptPatch, c: Ctx = Depends(agency_ctx)):
    pr = await c.db.scalar(select(VisibilityPrompt).join(VisibilityProject, VisibilityProject.id == VisibilityPrompt.project_id)
                           .where(VisibilityPrompt.id == prompt_id, VisibilityProject.workspace_id == c.ws_id))
    if not pr:
        raise not_found("Prompt")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(pr, k, v)
    await c.db.commit()
    return row(pr)


@router.delete("/visibility/prompts/{prompt_id}")
async def delete_prompt(prompt_id: str, c: Ctx = Depends(agency_ctx)):
    pr = await c.db.scalar(select(VisibilityPrompt).join(VisibilityProject, VisibilityProject.id == VisibilityPrompt.project_id)
                           .where(VisibilityPrompt.id == prompt_id, VisibilityProject.workspace_id == c.ws_id))
    if not pr:
        raise not_found("Prompt")
    await c.db.delete(pr)
    await c.db.commit()
    return {"ok": True}


@router.post("/visibility/projects/{pid}/runs")
async def start_run(pid: str, c: Ctx = Depends(agency_ctx)):
    p = await _proj(c, pid)
    n = await c.db.scalar(select(func.count(VisibilityPrompt.id)).where(VisibilityPrompt.project_id == p.id, VisibilityPrompt.approved.is_(True),
                                                                        VisibilityPrompt.active.is_(True)))
    if not n:
        raise HTTPException(400, "Approve at least one prompt before running a measurement")
    if n > 15:
        raise HTTPException(400, "At most 15 active approved prompts per run (provider quotas)")
    connected = [x for x in provider_catalog() if x["key"] in (p.providers or []) and x["connected"]]
    if not connected:
        raise HTTPException(400, "None of the selected providers are connected")
    running = await c.db.scalar(select(VisibilityRun.id).where(VisibilityRun.project_id == p.id, VisibilityRun.status.in_(["queued", "running"])))
    if running:
        raise HTTPException(409, "A measurement run is already in progress")
    run = VisibilityRun(project_id=p.id, workspace_id=c.ws_id, created_by=c.user.id)
    c.db.add(run)
    await c.db.commit()
    await enqueue("visibility_run", run.id, c.ws_id, max_attempts=1)
    return row(run)


@router.get("/visibility/runs/{run_id}")
async def run_detail(run_id: str, c: Ctx = Depends(agency_ctx)):
    r = await c.db.scalar(select(VisibilityRun).where(VisibilityRun.id == run_id, VisibilityRun.workspace_id == c.ws_id))
    if not r:
        raise not_found("Run")
    res = (await c.db.scalars(select(VisibilityResult).where(VisibilityResult.run_id == r.id).order_by(VisibilityResult.prompt_text, VisibilityResult.provider))).all()
    return {"run": row(r), "results": [row(x) for x in res]}


# ============================================================ monitoring
class ScheduleIn(BaseModel):
    template_investigation_id: str
    interval: str = Field(pattern=r"^(weekly|monthly|custom)$")
    interval_days: int | None = Field(default=None, ge=1, le=365)
    first_run_at: datetime | None = None
    active: bool = True


@router.get("/schedules")
async def list_schedules(c: Ctx = Depends(agency_ctx)):
    rows = (await c.db.execute(select(ScheduledJob, Investigation.business_name, Investigation.url)
                               .join(Investigation, Investigation.id == ScheduledJob.template_investigation_id)
                               .where(ScheduledJob.workspace_id == c.ws_id).order_by(ScheduledJob.next_run_at))).all()
    return [row(s) | {"business_name": n, "url": u} for s, n, u in rows]


@router.post("/schedules")
async def create_schedule(body: ScheduleIn, c: Ctx = Depends(agency_ctx)):
    c.require_run()
    inv = await c.db.scalar(select(Investigation).where(Investigation.id == body.template_investigation_id, Investigation.workspace_id == c.ws_id))
    if not inv:
        raise not_found("Investigation")
    days = {"weekly": 7, "monthly": 30}.get(body.interval) or body.interval_days
    if not days:
        raise HTTPException(400, "interval_days is required for custom schedules")
    s = ScheduledJob(workspace_id=c.ws_id, client_id=inv.client_id, template_investigation_id=inv.id, interval=body.interval,
                     interval_days=days, next_run_at=body.first_run_at or (utcnow() + timedelta(days=days)), active=body.active,
                     created_by=c.user.id)
    c.db.add(s)
    await c.audit("schedule.created", "schedule", s.id, client_id=inv.client_id, interval=body.interval)
    await c.db.commit()
    return row(s)


class SchedulePatch(BaseModel):
    active: bool | None = None
    interval: str | None = Field(default=None, pattern=r"^(weekly|monthly|custom)$")
    interval_days: int | None = Field(default=None, ge=1, le=365)
    next_run_at: datetime | None = None


@router.patch("/schedules/{sid}")
async def patch_schedule(sid: str, body: SchedulePatch, c: Ctx = Depends(agency_ctx)):
    s = await c.db.scalar(select(ScheduledJob).where(ScheduledJob.id == sid, ScheduledJob.workspace_id == c.ws_id))
    if not s:
        raise not_found("Schedule")
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(s, k, v)
    if "interval" in data and data["interval"] in ("weekly", "monthly"):
        s.interval_days = {"weekly": 7, "monthly": 30}[data["interval"]]
    await c.db.commit()
    return row(s)


@router.delete("/schedules/{sid}")
async def delete_schedule(sid: str, c: Ctx = Depends(agency_ctx)):
    s = await c.db.scalar(select(ScheduledJob).where(ScheduledJob.id == sid, ScheduledJob.workspace_id == c.ws_id))
    if not s:
        raise not_found("Schedule")
    await c.db.delete(s)
    await c.db.commit()
    return {"ok": True}


@router.get("/compare")
async def compare(a: str, b: str, c: Ctx = Depends(agency_ctx)):
    """Compare a baseline investigation (a) with a later one (b). 'No longer detected' is not called 'resolved'
    unless (b) re-ran the same check on the same URL."""
    ia = await c.db.scalar(select(Investigation).where(Investigation.id == a, Investigation.workspace_id == c.ws_id))
    ib = await c.db.scalar(select(Investigation).where(Investigation.id == b, Investigation.workspace_id == c.ws_id))
    if not ia or not ib:
        raise not_found("Investigation")
    fa = (await c.db.scalars(select(Finding).where(Finding.investigation_id == a, Finding.status != "dismissed"))).all()
    fb = (await c.db.scalars(select(Finding).where(Finding.investigation_id == b, Finding.status != "dismissed"))).all()
    ma = {f.fingerprint: f for f in fa}
    mb = {f.fingerprint: f for f in fb}
    agents_b = {r.agent_key: r.status for r in (await c.db.scalars(select(AgentRun).where(AgentRun.investigation_id == b))).all()}
    crawled_b = {u.rstrip("/").lower() for (u,) in (await c.db.execute(select(InvestigationPage.url).where(InvestigationPage.investigation_id == b))).all()}
    deterministic = {"verified_check", "provider_measurement"}
    out = {"new": [], "recurring": [], "no_longer_detected": [], "unable_to_verify": []}
    for fp, f in mb.items():
        (out["recurring"] if fp in ma else out["new"]).append({"id": f.id, "title": f.title, "severity": f.severity, "category": f.category,
                                                               "previous_severity": ma[fp].severity if fp in ma else None})
    for fp, f in ma.items():
        if fp in mb:
            continue
        rec = {"id": f.id, "title": f.title, "severity": f.severity, "category": f.category, "affected_url": f.affected_url}
        agent_ran = agents_b.get(f.agent_key) == "completed"
        url_checked = not f.affected_url or f.affected_url.rstrip("/").lower() in crawled_b
        if agent_ran and url_checked and f.evidence_type in deterministic:
            rec["note"] = "Same check re-ran on the same URL and did not detect the issue."
            out["no_longer_detected"].append(rec)
        else:
            rec["note"] = ("AI interpretations vary between runs" if f.evidence_type == "ai_interpretation" else
                           "The URL or agent was not covered by the later investigation")
            out["unable_to_verify"].append(rec)

    def metrics(inv: Investigation) -> dict:
        return {"overall": (inv.scores or {}).get("overall"), "areas": (inv.scores or {}).get("areas", {}),
                "findings": inv.findings_count, "pages_crawled": inv.pages_crawled}
    ma_, mb_ = metrics(ia), metrics(ib)
    changes = {}
    for k in set(ma_["areas"]) | set(mb_["areas"]):
        va, vb = ma_["areas"].get(k), mb_["areas"].get(k)
        changes[k] = {"before": va, "after": vb, "change": None if va is None or vb is None else
                      ("improved" if vb > va else "worsened" if vb < va else "unchanged")}
    ta = await c.db.scalar(select(AgentRun).where(AgentRun.investigation_id == a, AgentRun.agent_key == "technical"))
    tb = await c.db.scalar(select(AgentRun).where(AgentRun.investigation_id == b, AgentRun.agent_key == "technical"))
    psa = ((ta.output or {}).get("data", {}) if ta else {}).get("pagespeed")
    psb = ((tb.output or {}).get("data", {}) if tb else {}).get("pagespeed")
    return {"a": {"id": ia.id, "created_at": ia.created_at.isoformat(), **ma_}, "b": {"id": ib.id, "created_at": ib.created_at.isoformat(), **mb_},
            "area_changes": changes, "findings": out,
            "pagespeed": {"before": psa and psa.get("performance_score"), "after": psb and psb.get("performance_score"),
                          "note": None if psa and psb else "Core Web Vitals not available for both runs; unable to verify."},
            "caveat": "Changes are observations between two investigations; they are not attributed to specific actions."}


# ============================================================ dashboard
@router.get("/dashboard")
async def dashboard(days: int = 30, client_id: str | None = None, status: str | None = None, q: str | None = None,
                    c: Ctx = Depends(agency_ctx)):
    since = utcnow() - timedelta(days=days)
    ws = c.ws_id

    def scoped(stmt, model):
        stmt = stmt.where(model.workspace_id == ws)
        if client_id and hasattr(model, "client_id"):
            stmt = stmt.where(model.client_id == client_id)
        return stmt
    clients = await c.db.scalar(select(func.count(Client.id)).where(Client.workspace_id == ws))
    inv_total = await c.db.scalar(scoped(select(func.count(Investigation.id)).where(Investigation.created_at >= since), Investigation))
    inv_done = await c.db.scalar(scoped(select(func.count(Investigation.id)).where(Investigation.created_at >= since,
                                                                                    Investigation.status.in_(["completed", "partially_completed"])), Investigation))
    pending = await c.db.scalar(scoped(select(func.count(Investigation.id)).where(Investigation.status.notin_(TERMINAL_STATUSES)), Investigation))
    reports = await c.db.scalar(scoped(select(func.count(Report.id)).where(Report.created_at >= since, Report.status == "ready"), Report))
    props = dict((await c.db.execute(scoped(select(Proposal.status, func.count()).where(Proposal.created_at >= since), Proposal).group_by(Proposal.status))).all())
    stmt = scoped(select(Investigation), Investigation)
    if status:
        stmt = stmt.where(Investigation.status.in_(status.split(",")))
    if q:
        stmt = stmt.where(func.lower(Investigation.business_name).like(f"%{q.lower()}%") | func.lower(Investigation.url).like(f"%{q.lower()}%"))
    recent = (await c.db.scalars(stmt.order_by(Investigation.created_at.desc()).limit(8))).all()
    high = (await c.db.execute(scoped(select(Finding, Investigation.business_name).join(Investigation, Investigation.id == Finding.investigation_id)
                                      .where(Finding.severity.in_(["critical", "high"]), Finding.status.in_(["open", "reviewed"]),
                                             Finding.created_at >= since), Finding)
                               .order_by(Finding.priority_score.desc()).limit(8))).all()
    activity = (await c.db.execute(select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id)
                                   .where(AuditLog.workspace_id == ws).order_by(AuditLog.created_at.desc()).limit(12))).all()
    day_col = func.date_trunc(literal_column("'day'"), Investigation.created_at)
    daily = (await c.db.execute(scoped(select(day_col, func.count()).where(Investigation.created_at >= since), Investigation)
                                .group_by(day_col).order_by(day_col))).all()
    sev = dict((await c.db.execute(scoped(select(Finding.category, func.count()).where(Finding.created_at >= since, Finding.status != "dismissed"), Finding)
                                   .group_by(Finding.category))).all())
    from app.models import UsageRecord
    llm_calls = await c.db.scalar(select(func.count(UsageRecord.id)).where(UsageRecord.workspace_id == ws, UsageRecord.created_at >= since, UsageRecord.status == "ok"))
    return {
        "period_days": days,
        "stats": {"clients": clients, "investigations": inv_total, "completed": inv_done, "pending": pending, "reports": reports,
                  "proposals": sum(props.values()), "proposal_status": props, "llm_calls": llm_calls},
        "recent": [row(i, exclude={"plan", "business_context", "summary", "data_availability", "cost"}) for i in recent],
        "high_priority": [row(f, exclude={"evidence"}) | {"business_name": n} for f, n in high],
        "activity": [row(a) | {"user_name": n} for a, n in activity],
        "daily_investigations": [{"day": d.date().isoformat(), "count": n} for d, n in daily],
        "findings_by_category": sev,
    }


# ============================================================ aggregates for Competitors / Local pages
@router.get("/competitors")
async def all_competitors(c: Ctx = Depends(agency_ctx)):
    rows = (await c.db.execute(select(Competitor, Investigation.business_name, Investigation.id, Investigation.created_at)
                               .join(Investigation, Investigation.id == Competitor.investigation_id)
                               .where(Competitor.workspace_id == c.ws_id).order_by(Investigation.created_at.desc()))).all()
    return [row(x, exclude={"evidence"}) | {"for_business": n, "investigation_id": iid, "investigated_at": at.isoformat()} for x, n, iid, at in rows]


@router.get("/local")
async def local_overview(c: Ctx = Depends(agency_ctx)):
    rows = (await c.db.execute(select(AgentRun, Investigation).join(Investigation, Investigation.id == AgentRun.investigation_id)
                               .where(Investigation.workspace_id == c.ws_id, AgentRun.agent_key == "local", AgentRun.status == "completed")
                               .order_by(Investigation.created_at.desc()))).all()
    out = []
    for r, inv in rows:
        d = (r.output or {}).get("data", {})
        n_issues = await c.db.scalar(select(func.count(Finding.id)).where(Finding.investigation_id == inv.id, Finding.category == "local_seo",
                                                                           Finding.status != "dismissed"))
        out.append({"investigation_id": inv.id, "business_name": inv.business_name, "url": inv.url, "city": inv.city,
                    "created_at": inv.created_at.isoformat(), "location": d.get("location"), "phones": d.get("phones"),
                    "schema_addresses": d.get("schema_addresses"), "local_business_markup": d.get("local_business_markup"),
                    "maps_embed": bool(d.get("maps_embed_pages")), "places": d.get("places"), "unavailable": d.get("unavailable"),
                    "local_findings": n_issues})
    return out
