"""Shared fixtures.

API tests run the FastAPI app in-process against the database configured in .env
(the docker-compose Postgres/Redis). Every test creates its own throwaway users and
workspaces with random emails, so they don't touch real data. Each client gets a random
source IP so per-IP rate limits don't interfere between runs.
"""

from __future__ import annotations

import random
import uuid

import httpx
import pytest
import pytest_asyncio

from app.main import app

PASSWORD = "Sup3rSecret!pass"


def _ip() -> str:
    return f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"


def make_client(csrf: bool = True) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(_ip(), 40000))
    headers = {"X-Requested-With": "growth-intelligence"} if csrf else {}
    return httpx.AsyncClient(transport=transport, base_url="http://testserver/api", headers=headers, timeout=60)


class Agent:
    """A logged-in API user bound to one workspace."""

    def __init__(self, client: httpx.AsyncClient, me: dict):
        self.c = client
        self.me = me
        self.email = me["user"]["email"]
        self.ws = me["workspaces"][0]["id"] if me["workspaces"] else None
        if self.ws:
            self.c.headers["X-Workspace-Id"] = self.ws


async def register(name: str = "Test Owner", email: str | None = None, invite_token: str | None = None) -> Agent:
    c = make_client()
    email = email or f"t-{uuid.uuid4().hex[:12]}@example.com"
    body = {"name": name, "email": email, "password": PASSWORD, "workspace_name": f"WS {uuid.uuid4().hex[:6]}"}
    if invite_token:
        body["invite_token"] = invite_token
    r = await c.post("/auth/register", json=body)
    assert r.status_code == 200, r.text
    return Agent(c, r.json())


@pytest.fixture
async def owner() -> Agent:
    a = await register("Owner A")
    yield a
    await a.c.aclose()


@pytest.fixture
async def other_owner() -> Agent:
    a = await register("Owner B")
    yield a
    await a.c.aclose()


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def _cleanup_test_tenants():
    """Remove every workspace and user these tests created (random addresses on example.com)."""
    from sqlalchemy import delete, select

    from app.core.db import SessionLocal
    from app.models import User, Workspace, WorkspaceMember

    yield
    async with SessionLocal() as db:
        users = (await db.scalars(select(User.id).where(User.email.regexp_match(r"^(t|viewer|member|w|a|m)-[0-9a-f]+@example\.com$")))).all()
        if users:
            ws_ids = (await db.scalars(select(Workspace.id).where(Workspace.created_by.in_(users)))).all()
            if ws_ids:
                await db.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
            await db.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id.in_(users)))
            await db.execute(delete(User).where(User.id.in_(users)))
            await db.commit()
