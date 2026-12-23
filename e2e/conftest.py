"""Browser end-to-end tests against the running stack (web on :3000, API on :8000, worker running).

Run from the repo root with the backend virtualenv:
    backend/.venv/Scripts/python -m pytest e2e -q          (Windows)
    backend/.venv/bin/python -m pytest e2e -q              (macOS/Linux)

Every run registers its own throwaway workspace (e2e-<hex>@example.com) and deletes it at the end.
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import threading
import uuid
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

WEB = os.environ.get("GI_WEB", "http://localhost:3000")
API = os.environ.get("GI_API", "http://127.0.0.1:8000/api")
PASSWORD = "Sup3rSecret!pass"
ROOT = Path(__file__).resolve().parents[1]

# Browsers log every non-2xx fetch as a console error. These are the expected ones: the session probe on
# public pages and validation errors the tests trigger on purpose. Anything else fails the test.
EXPECTED_CONSOLE = re.compile(r"Failed to load resource: the server responded with a status of (401|400|404|422|429)")


def _up(url: str) -> bool:
    try:
        return httpx.get(url, timeout=5).status_code < 500
    except httpx.HTTPError:
        return False


def pytest_collection_modifyitems(config, items):
    if not (_up(WEB) and _up(API.rsplit("/api", 1)[0] + "/api/health")):
        skip = pytest.mark.skip(reason=f"stack not running ({WEB}, {API})")
        for it in items:
            it.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _reset_local_rate_limits():
    """Each run signs up two accounts from 127.0.0.1, and the API allows 10 sign-ups per IP per hour.

    Repeated local runs would trip that limit (correctly), so clear only the loopback counters of the local stack.
    """
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        import redis

        from app.core.config import settings
    except Exception as e:  # pragma: no cover
        print(f"rate-limit reset skipped: {e}")
        yield
        return
    r = redis.Redis.from_url(settings.redis_url)
    for ip in ("127.0.0.1", "::1"):
        for key in r.scan_iter(f"gi:rl:*:{ip}:*"):
            r.delete(key)
    r.close()
    yield


@pytest.fixture(scope="session")
def browser() -> Browser:
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


class Console:
    def __init__(self):
        self.errors: list[str] = []

    def attach(self, page: Page) -> Page:
        page.on("console", lambda m: m.type == "error" and not EXPECTED_CONSOLE.search(m.text) and self.errors.append(f"{page.url}: {m.text[:300]}"))
        page.on("pageerror", lambda e: self.errors.append(f"{page.url}: pageerror {str(e)[:300]}"))
        return page

    def assert_clean(self):
        errs, self.errors = self.errors, []
        assert not errs, "console errors:\n" + "\n".join(errs)


@pytest.fixture
def console() -> Console:
    c = Console()
    yield c
    c.assert_clean()


@pytest.fixture
def anon(browser: Browser, console: Console) -> Page:
    ctx = browser.new_context(viewport={"width": 1366, "height": 900})
    page = console.attach(ctx.new_page())
    yield page
    ctx.close()


# ---------------------------------------------------------------- one agency workspace per run


class Agency:
    def __init__(self, ctx: BrowserContext, email: str, name: str):
        self.ctx, self.email, self.name = ctx, email, name
        self.state: dict = {}

    def api(self) -> httpx.Client:
        cookies = {c["name"]: c["value"] for c in self.ctx.cookies() if c["name"].startswith("gi_")}
        return httpx.Client(base_url=API, cookies=cookies, timeout=60,
                            headers={"X-Requested-With": "growth-intelligence", "X-Workspace-Id": self.state.get("ws", "")})


@pytest.fixture(scope="session")
def agency(browser: Browser):
    email = f"e2e-{uuid.uuid4().hex[:12]}@example.com"
    ctx = browser.new_context(viewport={"width": 1366, "height": 900})
    a = Agency(ctx, email, "E2E Owner")
    yield a
    ctx.close()
    _delete_users(r"^(e2e|e2e-viewer)-[0-9a-f]+@example\.com$")


def _delete_users(pattern: str) -> None:
    """Remove the throwaway tenants through the backend models (same database as the running API)."""
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        from sqlalchemy import delete, select

        from app.core.db import SessionLocal, engine
        from app.models import User, Workspace, WorkspaceMember
    except Exception as e:  # pragma: no cover - cleanup is best effort
        print(f"e2e cleanup skipped: {e}")
        return

    async def run():
        async with SessionLocal() as db:
            users = (await db.scalars(select(User.id).where(User.email.regexp_match(pattern)))).all()
            if users:
                ws = (await db.scalars(select(Workspace.id).where(Workspace.created_by.in_(users)))).all()
                if ws:
                    await db.execute(delete(Workspace).where(Workspace.id.in_(ws)))
                await db.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id.in_(users)))
                await db.execute(delete(User).where(User.id.in_(users)))
                await db.commit()
        await engine.dispose()

    # Playwright's sync API owns an event loop on this thread, so the cleanup gets its own thread and loop.
    def in_thread():
        loop = asyncio.SelectorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        try:
            loop.run_until_complete(run())
        finally:
            loop.close()

    t = threading.Thread(target=in_thread)
    t.start()
    t.join()
