from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db, utcnow
from app.core.events import redis_client
from app.core.security import decode_access_token
from app.models import AuditLog, User, Workspace, WorkspaceMember


async def current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get(settings.cookie_name)
    auth = request.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    data = decode_access_token(token)
    if not data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    user = await db.get(User, data["sub"])
    if not user or not user.is_active or user.token_version != data.get("tv"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session no longer valid")
    return user


@dataclass
class Ctx:
    user: User
    workspace: Workspace
    member: WorkspaceMember
    db: AsyncSession

    @property
    def ws_id(self) -> str:
        return self.workspace.id

    @property
    def role(self) -> str:
        return self.member.role

    @property
    def is_viewer(self) -> bool:
        return self.member.role == "client_viewer"

    def require_agency(self) -> None:
        if self.is_viewer:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Client viewers cannot access agency data")

    def require_owner(self) -> None:
        if self.member.role != "owner":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the workspace owner can do this")

    def require_run(self) -> None:
        self.require_agency()
        if self.member.role != "owner" and not self.member.can_run_investigations:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not authorised to run investigations")

    async def audit(self, action: str, target_type: str | None = None, target_id: str | None = None,
                    client_id: str | None = None, **meta: Any) -> None:
        self.db.add(AuditLog(workspace_id=self.ws_id, user_id=self.user.id, action=action, target_type=target_type,
                             target_id=target_id, client_id=client_id, meta=meta, created_at=utcnow()))


async def ctx(
    request: Request,
    user: User = Depends(current_user),
    x_workspace_id: str | None = Header(default=None),
    ws: str | None = Query(default=None, description="Workspace id for GET-only clients (EventSource, <img>, <video>)"),
    db: AsyncSession = Depends(get_db),
) -> Ctx:
    if not x_workspace_id and ws and request.method == "GET":
        x_workspace_id = ws
    if not x_workspace_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Workspace-Id header required")
    member = await db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == x_workspace_id,
                                                           WorkspaceMember.user_id == user.id))
    if not member:
        # same response whether the workspace exists or not: no existence oracle
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    ws = await db.get(Workspace, x_workspace_id)
    if ws.is_suspended and not user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Workspace suspended")
    return Ctx(user=user, workspace=ws, member=member, db=db)


async def agency_ctx(c: Ctx = Depends(ctx)) -> Ctx:
    c.require_agency()
    return c


async def platform_admin(user: User = Depends(current_user)) -> User:
    if not user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform administrators only")
    return user


def rate_limit(name: str, limit: int, window_s: int):
    async def dep(request: Request) -> None:
        ip = request.client.host if request.client else "?"
        key = f"gi:rl:{name}:{ip}:{int(time.time() // window_s)}"
        try:
            r = redis_client()
            n = await r.incr(key)
            if n == 1:
                await r.expire(key, window_s)
        except Exception:
            return  # fail open if Redis is down; auth still applies
        if n > limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests, slow down")
    return dep


def not_found(what: str = "Resource") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def row(obj: Any, exclude: set[str] | None = None) -> dict[str, Any]:
    exclude = exclude or set()
    out = {}
    for c in obj.__table__.columns:
        if c.key in exclude:
            continue
        v = getattr(obj, c.key)
        if hasattr(v, "isoformat"):
            v = v.isoformat()
        elif v.__class__.__name__ == "Decimal":
            v = float(v)
        out[c.key] = v
    return out
