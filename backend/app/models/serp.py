"""Google results collected through SerpApi, and the keyword rank tracker built on them."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, new_id, utcnow


class SerpSnapshot(Base):
    """One normalized Google results page (SerpResult dump). Never contains provider credentials."""

    __tablename__ = "serp_snapshots"
    __table_args__ = (Index("ix_serp_snapshots_ws_created", "workspace_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    investigation_id: Mapped[str | None] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    agent_key: Mapped[str | None] = mapped_column(String(40))
    query: Mapped[str] = mapped_column(String(500))
    gl: Mapped[str] = mapped_column(String(8))
    hl: Mapped[str] = mapped_column(String(8))
    location: Mapped[str | None] = mapped_column(String(200))
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RankKeyword(Base):
    """A keyword whose Google position is checked on a schedule for one domain (or one target URL)."""

    __tablename__ = "rank_keywords"
    __table_args__ = (
        UniqueConstraint("workspace_id", "domain", "keyword", "location", "gl", name="uq_rank_keywords_scope",
                         postgresql_nulls_not_distinct=True),
        Index("ix_rank_keywords_due", "active", "next_check_at"),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    domain: Mapped[str] = mapped_column(String(255))
    keyword: Mapped[str] = mapped_column(String(300))
    target_url: Mapped[str | None] = mapped_column(String(1000))
    location: Mapped[str | None] = mapped_column(String(200))
    gl: Mapped[str] = mapped_column(String(8))
    hl: Mapped[str] = mapped_column(String(8))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    interval_days: Mapped[int] = mapped_column(Integer, default=7)
    next_check_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_position: Mapped[int | None] = mapped_column(Integer)
    previous_position: Mapped[int | None] = mapped_column(Integer)
    last_url: Mapped[str | None] = mapped_column(String(2000))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RankCheck(Base):
    """One position check. position None with no error = not found in the results checked (top 100)."""

    __tablename__ = "rank_checks"
    __table_args__ = (Index("ix_rank_checks_kw_checked", "keyword_id", "checked_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    keyword_id: Mapped[str] = mapped_column(ForeignKey("rank_keywords.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    position: Mapped[int | None] = mapped_column(Integer)
    url: Mapped[str | None] = mapped_column(String(2000))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    location: Mapped[str | None] = mapped_column(String(200))
    gl: Mapped[str] = mapped_column(String(8))
    hl: Mapped[str] = mapped_column(String(8))
    snapshot_id: Mapped[str | None] = mapped_column(ForeignKey("serp_snapshots.id", ondelete="SET NULL"))
    error: Mapped[str | None] = mapped_column(Text)
