from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Ctx, agency_ctx, ctx, current_user, row
from app.api.routes.auth import create_workspace, user_payload
from app.core.config import settings
from app.core.db import get_db, utcnow
from app.core.mail import send_mail
from app.core.security import hash_token, new_token
from app.models import Client, Invitation, UsageRecord, User, Workspace, WorkspaceMember, Investigation

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

BRAND_FIELDS = ("name", "brand_name", "brand_color", "contact_email", "contact_phone", "website", "address", "report_footer",
                "proposal_footer", "currency", "language", "default_tax_rate", "default_terms")


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.post("")
async def new_workspace(body: WorkspaceIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    ws = await create_workspace(db, user, body.name.strip())
    await db.commit()
    return {"id": ws.id, **(await user_payload(db, user))}


@router.get("/current")
async def current(c: Ctx = Depends(ctx)):
    d = row(c.workspace, exclude={"logo_path", "pricing_rules"})
    d["has_logo"] = bool(c.workspace.logo_path)
    d["role"] = c.role
    return d


class BrandingIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    brand_name: str | None = Field(default=None, max_length=200)
    brand_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=60)
    website: str | None = Field(default=None, max_length=500)
    address: str | None = Field(default=None, max_length=1000)
    report_footer: str | None = Field(default=None, max_length=500)
    proposal_footer: str | None = Field(default=None, max_length=500)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    language: str | None = Field(default=None, max_length=16)
    default_tax_rate: float | None = Field(default=None, ge=0, le=100)
    default_terms: str | None = Field(default=None, max_length=8000)


@router.patch("/current")
async def update_branding(body: BrandingIn, c: Ctx = Depends(ctx)):
    c.require_owner()
    for k, v in body.model_dump(exclude_unset=True).items():
        if k in BRAND_FIELDS:
            setattr(c.workspace, k, v)
    await c.audit("workspace.branding_updated", "workspace", c.ws_id, fields=list(body.model_dump(exclude_unset=True)))
    await c.db.commit()
    return await current(c)


MAGIC = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp"}


@router.post("/current/logo")
async def upload_logo(file: UploadFile = File(...), c: Ctx = Depends(ctx)):
    c.require_owner()
    data = await file.read(1_000_001)
    if len(data) > 1_000_000:
        raise HTTPException(413, "Logo must be under 1 MB")
    ext = next((e for m, e in MAGIC.items() if data.startswith(m)), None)
    if not ext or (ext == ".webp" and data[8:12] != b"WEBP"):
        raise HTTPException(400, "Logo must be a PNG, JPEG or WebP image")
    path = settings.uploads_dir / f"logo-{c.ws_id}{ext}"
    for old in settings.uploads_dir.glob(f"logo-{c.ws_id}.*"):
        old.unlink(missing_ok=True)
    path.write_bytes(data)
    c.workspace.logo_path = str(path)
    await c.audit("workspace.logo_uploaded", "workspace", c.ws_id)
    await c.db.commit()
    return {"ok": True}


@router.delete("/current/logo")
async def delete_logo(c: Ctx = Depends(ctx)):
    c.require_owner()
    c.workspace.logo_path = None
    await c.db.commit()
    return {"ok": True}


@router.get("/current/logo")
async def get_logo(c: Ctx = Depends(ctx)):
    if not c.workspace.logo_path:
        raise HTTPException(404, "No logo")
    return FileResponse(c.workspace.logo_path, headers={"Cache-Control": "private, max-age=300"})


# ---------------- members & invitations
@router.get("/current/members")
async def members(c: Ctx = Depends(agency_ctx)):
    rows = (await c.db.execute(select(WorkspaceMember, User).join(User, User.id == WorkspaceMember.user_id)
                               .where(WorkspaceMember.workspace_id == c.ws_id).order_by(WorkspaceMember.created_at))).all()
    invites = (await c.db.scalars(select(Invitation).where(Invitation.workspace_id == c.ws_id, Invitation.accepted_at.is_(None),
                                                           Invitation.revoked_at.is_(None)))).all()
    return {
        "members": [{"id": m.id, "user_id": u.id, "name": u.name, "email": u.email, "role": m.role, "client_id": m.client_id,
                     "can_run_investigations": m.can_run_investigations, "joined_at": m.created_at.isoformat(),
                     "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None} for m, u in rows],
        "invitations": [row(i, exclude={"token_hash"}) | {"expired": i.expires_at < utcnow()} for i in invites],
    }


class InviteIn(BaseModel):
    email: EmailStr
    role: str = Field(pattern=r"^(owner|member|client_viewer)$")
    can_run_investigations: bool = True
    client_id: str | None = None


@router.post("/current/invitations")
async def invite(body: InviteIn, c: Ctx = Depends(ctx)):
    c.require_owner()
    if body.role == "client_viewer":
        if not body.client_id or not await c.db.scalar(select(Client.id).where(Client.id == body.client_id, Client.workspace_id == c.ws_id)):
            raise HTTPException(400, "Client viewers must be linked to a client in this workspace")
    existing_user = await c.db.scalar(select(User).where(User.email == body.email.lower()))
    if existing_user and await c.db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == c.ws_id,
                                                                            WorkspaceMember.user_id == existing_user.id)):
        raise HTTPException(409, "This person is already a member")
    tok = new_token()
    inv = Invitation(workspace_id=c.ws_id, email=body.email.lower(), role=body.role, can_run_investigations=body.can_run_investigations,
                     client_id=body.client_id if body.role == "client_viewer" else None, token_hash=hash_token(tok),
                     expires_at=utcnow() + timedelta(days=7), invited_by=c.user.id)
    c.db.add(inv)
    await c.audit("member.invited", "invitation", inv.id, email=body.email, role=body.role)
    await c.db.commit()
    link = f"{settings.web_base_url}/invite/{tok}"
    sent = await send_mail(body.email, f"You're invited to {c.workspace.brand_name or c.workspace.name}",
                           f"{c.user.name} invited you to join {c.workspace.name} on {settings.product_name}.\n\nAccept: {link}\n\nThis link expires in 7 days.")
    # The link is returned to the owner so it can be shared manually when email delivery is not configured.
    return {"id": inv.id, "link": link, "email_sent": sent}


@router.delete("/current/invitations/{inv_id}")
async def revoke_invite(inv_id: str, c: Ctx = Depends(ctx)):
    c.require_owner()
    inv = await c.db.scalar(select(Invitation).where(Invitation.id == inv_id, Invitation.workspace_id == c.ws_id))
    if not inv:
        raise HTTPException(404, "Invitation not found")
    inv.revoked_at = utcnow()
    await c.db.commit()
    return {"ok": True}


class MemberIn(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(owner|member|client_viewer)$")
    can_run_investigations: bool | None = None


@router.patch("/current/members/{member_id}")
async def update_member(member_id: str, body: MemberIn, c: Ctx = Depends(ctx)):
    c.require_owner()
    m = await c.db.scalar(select(WorkspaceMember).where(WorkspaceMember.id == member_id, WorkspaceMember.workspace_id == c.ws_id))
    if not m:
        raise HTTPException(404, "Member not found")
    if body.role and body.role != m.role and m.role == "owner":
        owners = await c.db.scalar(select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == c.ws_id, WorkspaceMember.role == "owner"))
        if owners <= 1:
            raise HTTPException(400, "A workspace needs at least one owner")
    if body.role == "client_viewer" and not m.client_id:
        raise HTTPException(400, "Invite client viewers via an invitation linked to a client")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(m, k, v)
    await c.audit("member.updated", "member", m.id, **body.model_dump(exclude_unset=True))
    await c.db.commit()
    return {"ok": True}


@router.delete("/current/members/{member_id}")
async def remove_member(member_id: str, c: Ctx = Depends(ctx)):
    c.require_owner()
    m = await c.db.scalar(select(WorkspaceMember).where(WorkspaceMember.id == member_id, WorkspaceMember.workspace_id == c.ws_id))
    if not m:
        raise HTTPException(404, "Member not found")
    if m.user_id == c.user.id:
        raise HTTPException(400, "You cannot remove yourself")
    await c.db.delete(m)
    await c.audit("member.removed", "member", member_id)
    await c.db.commit()
    return {"ok": True}


@router.get("/current/usage")
async def usage(c: Ctx = Depends(agency_ctx)):
    since = utcnow() - timedelta(days=30)
    rows = (await c.db.execute(select(UsageRecord.provider, UsageRecord.model, UsageRecord.status, func.count(),
                                      func.sum(UsageRecord.prompt_tokens), func.sum(UsageRecord.completion_tokens),
                                      func.sum(UsageRecord.est_cost_usd))
                               .where(UsageRecord.workspace_id == c.ws_id, UsageRecord.created_at >= since)
                               .group_by(UsageRecord.provider, UsageRecord.model, UsageRecord.status))).all()
    inv_count = await c.db.scalar(select(func.count(Investigation.id)).where(Investigation.workspace_id == c.ws_id,
                                                                             Investigation.created_at >= since))
    day_col = func.date_trunc(literal_column("'day'"), UsageRecord.created_at)
    daily = (await c.db.execute(select(day_col, func.count())
                                .where(UsageRecord.workspace_id == c.ws_id, UsageRecord.created_at >= since)
                                .group_by(day_col).order_by(day_col))).all()
    return {
        "period_days": 30, "investigations": inv_count, "investigation_limit": c.workspace.monthly_investigation_limit,
        "llm": [{"provider": p, "model": m, "status": s, "calls": n, "prompt_tokens": pt or 0, "completion_tokens": ct or 0,
                 "est_cost_usd": round(cost or 0, 4)} for p, m, s, n, pt, ct, cost in rows],
        "daily_calls": [{"day": d.date().isoformat(), "calls": n} for d, n in daily],
        "cost_note": "Estimated at list prices from configuration; free-tier usage is billed at zero by providers.",
    }
