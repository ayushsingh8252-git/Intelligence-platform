from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select

from app.api.deps import Ctx, agency_ctx, ctx, not_found, row
from app.models import AuditLog, Client, Investigation, Proposal, Report, Task, User, WorkspaceMember

router = APIRouter(prefix="/clients", tags=["clients"])


class ClientIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=500)
    industry: str | None = Field(default=None, max_length=200)
    business_type: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    service_areas: list[str] = Field(default_factory=list, max_length=30)
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=10000)
    status: str = Field(default="prospect", pattern=r"^(prospect|active|archived)$")
    assigned_member_ids: list[str] = Field(default_factory=list)


async def get_client(c: Ctx, client_id: str) -> Client:
    cl = await c.db.scalar(select(Client).where(Client.id == client_id, Client.workspace_id == c.ws_id))
    if not cl:
        raise not_found("Client")
    if c.is_viewer and c.member.client_id != cl.id:
        raise not_found("Client")
    return cl


@router.get("")
async def list_clients(q: str | None = None, status: str | None = None, c: Ctx = Depends(agency_ctx)):
    stmt = select(Client).where(Client.workspace_id == c.ws_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Client.name).like(like), func.lower(Client.website).like(like), func.lower(Client.city).like(like)))
    if status:
        stmt = stmt.where(Client.status == status)
    clients = (await c.db.scalars(stmt.order_by(Client.updated_at.desc()))).all()
    ids = [x.id for x in clients]
    inv_counts = dict((await c.db.execute(select(Investigation.client_id, func.count()).where(Investigation.client_id.in_(ids)).group_by(Investigation.client_id))).all()) if ids else {}
    last = dict((await c.db.execute(select(Investigation.client_id, func.max(Investigation.created_at)).where(Investigation.client_id.in_(ids)).group_by(Investigation.client_id))).all()) if ids else {}
    prop_counts = dict((await c.db.execute(select(Proposal.client_id, func.count()).where(Proposal.client_id.in_(ids)).group_by(Proposal.client_id))).all()) if ids else {}
    return [row(x) | {"investigations": inv_counts.get(x.id, 0), "proposals": prop_counts.get(x.id, 0),
                      "last_investigation_at": last[x.id].isoformat() if last.get(x.id) else None} for x in clients]


@router.post("")
async def create_client(body: ClientIn, c: Ctx = Depends(agency_ctx)):
    cl = Client(workspace_id=c.ws_id, created_by=c.user.id, **body.model_dump())
    c.db.add(cl)
    await c.db.flush()
    await c.audit("client.created", "client", cl.id, client_id=cl.id, name=cl.name)
    await c.db.commit()
    return row(cl)


@router.get("/{client_id}")
async def client_detail(client_id: str, c: Ctx = Depends(ctx)):
    cl = await get_client(c, client_id)
    reports = (await c.db.scalars(select(Report).where(Report.client_id == cl.id, Report.workspace_id == c.ws_id)
                                  .order_by(Report.created_at.desc()))).all()
    proposals = (await c.db.scalars(select(Proposal).where(Proposal.client_id == cl.id, Proposal.workspace_id == c.ws_id)
                                    .order_by(Proposal.created_at.desc()))).all()
    if c.is_viewer:
        return {"client": {"id": cl.id, "name": cl.name, "website": cl.website},
                "reports": [row(r, exclude={"pdf_path"}) for r in reports if r.shared_with_client and r.status == "ready"],
                "proposals": [row(p, exclude={"pdf_path"}) for p in proposals if p.status != "draft"]}
    invs = (await c.db.scalars(select(Investigation).where(Investigation.client_id == cl.id, Investigation.workspace_id == c.ws_id)
                               .order_by(Investigation.created_at.desc()))).all()
    tasks = (await c.db.scalars(select(Task).where(Task.client_id == cl.id, Task.workspace_id == c.ws_id).order_by(Task.created_at.desc()))).all()
    activity = (await c.db.execute(select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id)
                                   .where(AuditLog.workspace_id == c.ws_id, AuditLog.client_id == cl.id)
                                   .order_by(AuditLog.created_at.desc()).limit(50))).all()
    members = (await c.db.execute(select(WorkspaceMember.user_id, User.name).join(User, User.id == WorkspaceMember.user_id)
                                  .where(WorkspaceMember.workspace_id == c.ws_id, WorkspaceMember.role != "client_viewer"))).all()
    return {
        "client": row(cl),
        "investigations": [row(i, exclude={"plan", "business_context", "summary"}) for i in invs],
        "reports": [row(r, exclude={"pdf_path"}) for r in reports],
        "proposals": [row(p, exclude={"pdf_path"}) for p in proposals],
        "tasks": [row(t) for t in tasks],
        "activity": [row(a) | {"user_name": n} for a, n in activity],
        "team": [{"user_id": u, "name": n} for u, n in members],
    }


@router.patch("/{client_id}")
async def update_client(client_id: str, body: ClientIn, c: Ctx = Depends(agency_ctx)):
    cl = await get_client(c, client_id)
    for k, v in body.model_dump().items():
        setattr(cl, k, v)
    await c.audit("client.updated", "client", cl.id, client_id=cl.id)
    await c.db.commit()
    return row(cl)


@router.delete("/{client_id}")
async def delete_client(client_id: str, c: Ctx = Depends(agency_ctx)):
    c.require_owner()
    cl = await get_client(c, client_id)
    await c.db.delete(cl)
    await c.audit("client.deleted", "client", client_id, name=cl.name)
    await c.db.commit()
    return {"ok": True}
