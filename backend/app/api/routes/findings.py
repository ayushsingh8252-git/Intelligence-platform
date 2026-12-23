from __future__ import annotations

import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.deps import Ctx, agency_ctx, not_found, row
from app.models import Finding, FindingNote, Investigation, RoadmapItem, Task, User, WorkspaceMember

router = APIRouter(tags=["findings"])


def _latest_runs(c: Ctx):
    """Ids of the most recent finished investigation per client (or per site when there is no client)."""
    target = func.coalesce(Investigation.client_id, Investigation.url)
    return (select(Investigation.id)
            .where(Investigation.workspace_id == c.ws_id, Investigation.status.in_(("completed", "partially_completed")))
            .distinct(target).order_by(target, Investigation.created_at.desc()))


def _filters(stmt, c: Ctx, investigation_id, client_id, severity, category, kind, status, evidence_type, q, latest: bool = False):
    stmt = stmt.where(Finding.workspace_id == c.ws_id)
    if investigation_id:
        stmt = stmt.where(Finding.investigation_id == investigation_id)
    elif latest:
        stmt = stmt.where(Finding.investigation_id.in_(_latest_runs(c)))
    if client_id:
        stmt = stmt.where(Finding.client_id == client_id)
    if severity:
        stmt = stmt.where(Finding.severity.in_(severity.split(",")))
    if category:
        cats = category.split(",")
        if "technical_seo" in cats:
            cats += ["performance", "security"]
        stmt = stmt.where(Finding.category.in_(cats))
    if kind:
        stmt = stmt.where(Finding.kind == kind)
    if status:
        stmt = stmt.where(Finding.status.in_(status.split(",")))
    else:
        stmt = stmt.where(Finding.status != "dismissed")
    if evidence_type:
        stmt = stmt.where(Finding.evidence_type.in_(evidence_type.split(",")))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Finding.title).like(like), func.lower(Finding.affected_url).like(like)))
    return stmt


@router.get("/findings")
async def list_findings(investigation_id: str | None = None, client_id: str | None = None, severity: str | None = None,
                        category: str | None = None, kind: str | None = None, status: str | None = None,
                        evidence_type: str | None = None, q: str | None = None, limit: int = Query(500, le=2000),
                        latest: bool = Query(False, description="Only each client's most recent finished investigation"),
                        c: Ctx = Depends(agency_ctx)):
    stmt = _filters(select(Finding, Investigation.business_name).join(Investigation, Investigation.id == Finding.investigation_id),
                    c, investigation_id, client_id, severity, category, kind, status, evidence_type, q, latest)
    rows = (await c.db.execute(stmt.order_by(Finding.priority_score.desc(), Finding.created_at).limit(limit))).all()
    notes = dict((await c.db.execute(select(FindingNote.finding_id, func.count()).where(FindingNote.finding_id.in_([f.id for f, _ in rows]))
                                     .group_by(FindingNote.finding_id))).all()) if rows else {}
    return [row(f) | {"business_name": n, "notes_count": notes.get(f.id, 0)} for f, n in rows]


@router.get("/findings/export.csv")
async def export(investigation_id: str | None = None, client_id: str | None = None, severity: str | None = None,
                 category: str | None = None, kind: str | None = None, status: str | None = None,
                 evidence_type: str | None = None, q: str | None = None, latest: bool = False, c: Ctx = Depends(agency_ctx)):
    stmt = _filters(select(Finding), c, investigation_id, client_id, severity, category, kind, status, evidence_type, q, latest)
    rows = (await c.db.scalars(stmt.order_by(Finding.priority_score.desc()))).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "title", "kind", "category", "severity", "confidence", "priority", "evidence_type", "validated", "affected_url",
                "evidence", "business_impact", "recommended_action", "effort", "status"])
    for f in rows:
        w.writerow([f.id, f.title, f.kind, f.category, f.severity, f.confidence, f.priority_score, f.evidence_type, f.validated,
                    f.affected_url, (f.evidence or {}).get("description"), f.business_impact, f.recommended_action, f.effort, f.status])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="findings.csv"'})


async def get_finding(c: Ctx, fid: str) -> Finding:
    f = await c.db.scalar(select(Finding).where(Finding.id == fid, Finding.workspace_id == c.ws_id))
    if not f:
        raise not_found("Finding")
    return f


@router.get("/findings/{fid}")
async def finding_detail(fid: str, c: Ctx = Depends(agency_ctx)):
    f = await get_finding(c, fid)
    notes = (await c.db.execute(select(FindingNote, User.name).outerjoin(User, User.id == FindingNote.user_id)
                                .where(FindingNote.finding_id == f.id).order_by(FindingNote.created_at))).all()
    tasks = (await c.db.scalars(select(Task).where(Task.finding_id == f.id))).all()
    roadmap = (await c.db.scalars(select(RoadmapItem).where(RoadmapItem.investigation_id == f.investigation_id))).all()
    return {"finding": row(f), "notes": [row(n) | {"user_name": un} for n, un in notes], "tasks": [row(t) for t in tasks],
            "roadmap": [row(r) for r in roadmap if f.id in (r.finding_ids or [])]}


class FindingPatch(BaseModel):
    status: str | None = Field(default=None, pattern=r"^(open|reviewed|in_progress|resolved|dismissed)$")
    assignee_id: str | None = None
    client_visible: bool | None = None


@router.patch("/findings/{fid}")
async def patch_finding(fid: str, body: FindingPatch, c: Ctx = Depends(agency_ctx)):
    f = await get_finding(c, fid)
    data = body.model_dump(exclude_unset=True)
    if data.get("assignee_id"):
        if not await c.db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == c.ws_id,
                                                                  WorkspaceMember.user_id == data["assignee_id"],
                                                                  WorkspaceMember.role != "client_viewer")):
            raise HTTPException(400, "Assignee must be a team member of this workspace")
    if data.get("status") == "resolved":
        # Marking resolved is a human workflow state; verification happens only via a new investigation.
        pass
    for k, v in data.items():
        setattr(f, k, v)
    await c.audit("finding.updated", "finding", f.id, client_id=f.client_id, **data)
    await c.db.commit()
    return row(f)


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


@router.post("/findings/{fid}/notes")
async def add_note(fid: str, body: NoteIn, c: Ctx = Depends(agency_ctx)):
    f = await get_finding(c, fid)
    n = FindingNote(finding_id=f.id, user_id=c.user.id, body=body.body)
    c.db.add(n)
    await c.db.commit()
    return row(n) | {"user_name": c.user.name}


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    status: str = Field(default="todo", pattern=r"^(todo|in_progress|blocked|done)$")
    priority: str = Field(default="medium", pattern=r"^(high|medium|low)$")
    assignee_id: str | None = None
    due_date: date | None = None
    client_id: str | None = None
    investigation_id: str | None = None
    finding_id: str | None = None
    roadmap_item_id: str | None = None


@router.post("/findings/{fid}/task")
async def finding_to_task(fid: str, c: Ctx = Depends(agency_ctx)):
    f = await get_finding(c, fid)
    t = Task(workspace_id=c.ws_id, client_id=f.client_id, investigation_id=f.investigation_id, finding_id=f.id,
             title=f.recommended_action[:300] if f.recommended_action else f.title[:300],
             description=f"From finding: {f.title}\n\nEvidence: {(f.evidence or {}).get('description', '')}\nAffected: {f.affected_url or '-'}",
             priority="high" if f.severity in ("critical", "high") else "medium" if f.severity == "medium" else "low",
             created_by=c.user.id)
    c.db.add(t)
    await c.db.flush()
    if f.status == "open":
        f.status = "in_progress"
    await c.audit("task.created_from_finding", "task", t.id, client_id=f.client_id, finding_id=f.id)
    await c.db.commit()
    return row(t)


@router.get("/tasks")
async def list_tasks(client_id: str | None = None, status: str | None = None, assignee_id: str | None = None, c: Ctx = Depends(agency_ctx)):
    stmt = select(Task).where(Task.workspace_id == c.ws_id)
    if client_id:
        stmt = stmt.where(Task.client_id == client_id)
    if status:
        stmt = stmt.where(Task.status.in_(status.split(",")))
    if assignee_id:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    rows = (await c.db.scalars(stmt.order_by(Task.created_at.desc()))).all()
    users = dict((await c.db.execute(select(User.id, User.name).where(User.id.in_({t.assignee_id for t in rows if t.assignee_id})))).all()) if rows else {}
    from app.models import Client
    clients = dict((await c.db.execute(select(Client.id, Client.name).where(Client.id.in_({t.client_id for t in rows if t.client_id})))).all()) if rows else {}
    return [row(t) | {"assignee_name": users.get(t.assignee_id), "client_name": clients.get(t.client_id)} for t in rows]


async def _check_refs(c: Ctx, body: TaskIn) -> None:
    from app.models import Client
    if body.client_id and not await c.db.scalar(select(Client.id).where(Client.id == body.client_id, Client.workspace_id == c.ws_id)):
        raise not_found("Client")
    if body.assignee_id and not await c.db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == c.ws_id,
                                                                                   WorkspaceMember.user_id == body.assignee_id)):
        raise HTTPException(400, "Assignee must be a member of this workspace")
    if body.finding_id:
        await get_finding(c, body.finding_id)
    if body.investigation_id and not await c.db.scalar(select(Investigation.id).where(Investigation.id == body.investigation_id,
                                                                                    Investigation.workspace_id == c.ws_id)):
        raise not_found("Investigation")
    if body.roadmap_item_id and not await c.db.scalar(select(RoadmapItem.id).where(RoadmapItem.id == body.roadmap_item_id,
                                                                                   RoadmapItem.workspace_id == c.ws_id)):
        raise not_found("Roadmap item")


@router.post("/tasks")
async def create_task(body: TaskIn, c: Ctx = Depends(agency_ctx)):
    await _check_refs(c, body)
    t = Task(workspace_id=c.ws_id, created_by=c.user.id, **body.model_dump())
    c.db.add(t)
    await c.db.flush()
    await c.audit("task.created", "task", t.id, client_id=body.client_id)
    await c.db.commit()
    return row(t)


@router.patch("/tasks/{task_id}")
async def update_task(task_id: str, body: TaskIn, c: Ctx = Depends(agency_ctx)):
    t = await c.db.scalar(select(Task).where(Task.id == task_id, Task.workspace_id == c.ws_id))
    if not t:
        raise not_found("Task")
    await _check_refs(c, body)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(t, k, v)
    await c.db.commit()
    return row(t)


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str, c: Ctx = Depends(agency_ctx)):
    t = await c.db.scalar(select(Task).where(Task.id == task_id, Task.workspace_id == c.ws_id))
    if not t:
        raise not_found("Task")
    await c.db.delete(t)
    await c.db.commit()
    return {"ok": True}
