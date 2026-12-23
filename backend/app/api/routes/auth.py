from __future__ import annotations

import logging
import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, rate_limit, row
from app.core.config import settings
from app.core.db import get_db, utcnow
from app.core.mail import send_mail
from app.core.security import create_access_token, hash_password, hash_token, new_token, verify_password
from app.models import AuditLog, Invitation, PasswordResetToken, User, Workspace, WorkspaceMember
from app.services.seed import seed_workspace

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("auth")


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    workspace_name: str | None = Field(default=None, max_length=200)
    invite_token: str | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "workspace"


def set_session(resp: Response, user: User) -> None:
    resp.set_cookie(settings.cookie_name, create_access_token(user.id, user.token_version), httponly=True,
                    secure=settings.cookie_secure, samesite="lax", max_age=settings.access_token_ttl_minutes * 60, path="/")


def password_ok(pw: str) -> bool:
    return len(pw) >= 10 and re.search(r"[A-Za-z]", pw) is not None and re.search(r"\d", pw) is not None


async def user_payload(db: AsyncSession, user: User) -> dict:
    rows = (await db.execute(select(WorkspaceMember, Workspace).join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                             .where(WorkspaceMember.user_id == user.id).order_by(Workspace.created_at))).all()
    return {
        "user": {"id": user.id, "email": user.email, "name": user.name, "is_platform_admin": user.is_platform_admin},
        "workspaces": [{"id": w.id, "name": w.name, "slug": w.slug, "role": m.role, "brand_name": w.brand_name,
                        "brand_color": w.brand_color, "has_logo": bool(w.logo_path), "client_id": m.client_id,
                        "can_run_investigations": m.can_run_investigations or m.role == "owner"} for m, w in rows],
    }


async def create_workspace(db: AsyncSession, user: User, name: str) -> Workspace:
    base = slugify(name)
    slug = base
    i = 1
    while await db.scalar(select(Workspace.id).where(Workspace.slug == slug)):
        i += 1
        slug = f"{base}-{i}"
    ws = Workspace(name=name, slug=slug, brand_name=name, created_by=user.id)
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner", can_run_investigations=True))
    await seed_workspace(db, ws)
    return ws


@router.post("/register", dependencies=[Depends(rate_limit("register", 10, 3600))])
async def register(body: RegisterIn, resp: Response, db: AsyncSession = Depends(get_db)):
    email = body.email.lower()
    if not password_ok(body.password):
        raise HTTPException(400, "Password must be at least 10 characters and include letters and numbers")
    if await db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    first_user = (await db.scalar(select(func.count(User.id)))) == 0
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password),
                is_platform_admin=first_user or email in [e.lower() for e in settings.platform_admin_emails])
    db.add(user)
    await db.flush()
    if body.invite_token:
        inv = await db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(body.invite_token)))
        if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow() or inv.email.lower() != email:
            raise HTTPException(400, "Invitation is invalid, expired or for a different email")
        db.add(WorkspaceMember(workspace_id=inv.workspace_id, user_id=user.id, role=inv.role,
                               can_run_investigations=inv.can_run_investigations, client_id=inv.client_id))
        inv.accepted_at = utcnow()
    else:
        await create_workspace(db, user, (body.workspace_name or f"{body.name.split()[0]}'s Agency").strip())
    db.add(AuditLog(user_id=user.id, action="user.registered", created_at=utcnow(), meta={"platform_admin": user.is_platform_admin}))
    await db.commit()
    set_session(resp, user)
    return await user_payload(db, user)


@router.post("/login", dependencies=[Depends(rate_limit("login", 20, 600))])
async def login(body: LoginIn, resp: Response, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash) or not user.is_active:
        raise HTTPException(401, "Invalid email or password")
    user.last_login_at = utcnow()
    db.add(AuditLog(user_id=user.id, action="user.login", created_at=utcnow()))
    await db.commit()
    set_session(resp, user)
    return await user_payload(db, user)


@router.post("/logout")
async def logout(resp: Response):
    resp.delete_cookie(settings.cookie_name, path="/")
    return {"ok": True}


@router.post("/logout-all")
async def logout_all(resp: Response, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    user.token_version += 1
    await db.commit()
    resp.delete_cookie(settings.cookie_name, path="/")
    return {"ok": True}


@router.get("/me")
async def me(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await user_payload(db, user)


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.patch("/me")
async def update_me(body: ProfileIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    user.name = body.name.strip()
    await db.commit()
    return await user_payload(db, user)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


@router.post("/change-password")
async def change_password(body: ChangePasswordIn, resp: Response, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if not password_ok(body.new_password):
        raise HTTPException(400, "Password must be at least 10 characters and include letters and numbers")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    await db.commit()
    set_session(resp, user)
    return {"ok": True}


class ForgotIn(BaseModel):
    email: EmailStr


@router.post("/forgot-password", dependencies=[Depends(rate_limit("forgot", 5, 3600))])
async def forgot(body: ForgotIn, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    delivered = None
    if user:
        tok = new_token()
        db.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(tok), expires_at=utcnow() + timedelta(hours=1)))
        await db.commit()
        link = f"{settings.web_base_url}/reset-password?token={tok}"
        delivered = await send_mail(user.email, f"Reset your {settings.product_name} password",
                                    f"Use this link within 1 hour to reset your password:\n\n{link}\n\nIf you did not request this, ignore this email.")
        if not delivered:
            log.warning("SMTP not configured — password reset link for %s: %s", user.email, link)
    # Same response whether or not the account exists
    return {"ok": True, "email_delivery": "configured" if settings.smtp_host else "not_configured"}


class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=10, max_length=200)


@router.post("/reset-password", dependencies=[Depends(rate_limit("reset", 10, 3600))])
async def reset(body: ResetIn, resp: Response, db: AsyncSession = Depends(get_db)):
    prt = await db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(body.token)))
    if not prt or prt.used_at or prt.expires_at < utcnow():
        raise HTTPException(400, "Reset link is invalid or has expired")
    if not password_ok(body.password):
        raise HTTPException(400, "Password must be at least 10 characters and include letters and numbers")
    user = await db.get(User, prt.user_id)
    user.password_hash = hash_password(body.password)
    user.token_version += 1
    prt.used_at = utcnow()
    await db.commit()
    set_session(resp, user)
    return {"ok": True}


@router.get("/invitation/{token}")
async def invitation_info(token: str, db: AsyncSession = Depends(get_db)):
    inv = await db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow():
        raise HTTPException(404, "Invitation not found or expired")
    ws = await db.get(Workspace, inv.workspace_id)
    exists = bool(await db.scalar(select(User.id).where(User.email == inv.email.lower())))
    return {"email": inv.email, "role": inv.role, "workspace": ws.name, "account_exists": exists}


@router.post("/invitation/{token}/accept")
async def accept_invitation(token: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    inv = await db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow():
        raise HTTPException(404, "Invitation not found or expired")
    if inv.email.lower() != user.email:
        raise HTTPException(403, "This invitation is for a different email address")
    existing = await db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == inv.workspace_id,
                                                             WorkspaceMember.user_id == user.id))
    if not existing:
        db.add(WorkspaceMember(workspace_id=inv.workspace_id, user_id=user.id, role=inv.role,
                               can_run_investigations=inv.can_run_investigations, client_id=inv.client_id))
    inv.accepted_at = utcnow()
    await db.commit()
    return await user_payload(db, user)


@router.get("/providers")
async def providers():
    return {"google": bool(settings.google_client_id and settings.google_client_secret), "password": True}
