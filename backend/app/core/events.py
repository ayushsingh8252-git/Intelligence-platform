"""Persistent investigation event bus.

Events are written to Postgres (durable history, replay, ordering by per-investigation `seq`) and
fanned out through Redis pub/sub for live delivery. SSE consumers subscribe first, replay from the
database after their Last-Event-ID, then de-duplicate live events by `seq`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import SessionLocal, utcnow
from app.models import InvestigationEvent

log = logging.getLogger("events")

_redis: aioredis.Redis | None = None


def redis_client() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, decode_responses=False)
    return _redis


def events_channel(investigation_id: str) -> str:
    return f"gi:inv:{investigation_id}:events"


def frames_channel(investigation_id: str) -> str:
    return f"gi:inv:{investigation_id}:frames"


def last_frame_key(investigation_id: str) -> str:
    return f"gi:inv:{investigation_id}:last_frame"


def serialize_event(ev: InvestigationEvent) -> dict[str, Any]:
    return {
        "id": ev.id,
        "seq": ev.seq,
        "type": ev.type,
        "agent": ev.agent,
        "payload": ev.payload,
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
    }


class EventEmitter:
    """One emitter per running investigation (single writer => monotonically increasing seq)."""

    def __init__(self, investigation_id: str, workspace_id: str):
        self.investigation_id = investigation_id
        self.workspace_id = workspace_id
        self._seq: int | None = None
        self._lock = asyncio.Lock()

    async def _init_seq(self) -> None:
        async with SessionLocal() as db:
            cur = await db.scalar(
                select(func.coalesce(func.max(InvestigationEvent.seq), 0)).where(
                    InvestigationEvent.investigation_id == self.investigation_id
                )
            )
            self._seq = int(cur or 0)

    async def emit(self, type_: str, agent: str | None = None, **payload: Any) -> dict[str, Any]:
        async with self._lock:
            if self._seq is None:
                await self._init_seq()
            self._seq = (self._seq or 0) + 1
            ev = InvestigationEvent(
                investigation_id=self.investigation_id,
                workspace_id=self.workspace_id,
                seq=self._seq,
                type=type_,
                agent=agent,
                payload=_jsonable(payload),
                created_at=utcnow(),
            )
            async with SessionLocal() as db:
                db.add(ev)
                await db.commit()
                await db.refresh(ev)
            data = serialize_event(ev)
        try:
            await redis_client().publish(events_channel(self.investigation_id), json.dumps(data))
        except Exception as e:  # live fan-out is best-effort; history is already durable
            log.warning("redis publish failed: %s", e)
        return data

    async def frame(self, jpeg_b64: str, url: str | None, title: str | None) -> None:
        msg = json.dumps({"data": jpeg_b64, "url": url, "title": title, "ts": utcnow().isoformat()})
        r = redis_client()
        try:
            await r.publish(frames_channel(self.investigation_id), msg)
            await r.set(last_frame_key(self.investigation_id), msg, ex=60 * 60 * 6)
        except Exception as e:
            log.debug("frame publish failed: %s", e)


def _jsonable(obj: Any) -> Any:
    return json.loads(json.dumps(obj, default=str))
