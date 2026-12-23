from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_id, utcnow

INVESTIGATION_STATUSES = (
    "queued", "validating", "crawling", "investigating", "synthesising", "generating_report",
    "completed", "partially_completed", "failed", "cancelled",
)
TERMINAL_STATUSES = ("completed", "partially_completed", "failed", "cancelled")

AGENT_STATUSES = (
    "idle", "assigned", "planning", "working", "communicating", "waiting_for_dependency",
    "validating", "completed", "failed", "retrying", "skipped",
)


class Investigation(Base, TimestampMixin):
    __tablename__ = "investigations"
    __table_args__ = (Index("ix_inv_ws_created", "workspace_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    previous_investigation_id: Mapped[str | None] = mapped_column(String(32))
    schedule_id: Mapped[str | None] = mapped_column(String(32))

    url: Mapped[str] = mapped_column(String(1000))
    business_name: Mapped[str] = mapped_column(String(200))
    industry: Mapped[str | None] = mapped_column(String(200))
    business_type: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(120))
    service_areas: Mapped[list] = mapped_column(JSONB, default=list)
    language: Mapped[str | None] = mapped_column(String(40))
    services: Mapped[list] = mapped_column(JSONB, default=list)
    products: Mapped[list] = mapped_column(JSONB, default=list)
    target_audience: Mapped[str | None] = mapped_column(Text)
    competitors: Mapped[list] = mapped_column(JSONB, default=list)
    objective: Mapped[str | None] = mapped_column(Text)
    conversion_goal: Mapped[str | None] = mapped_column(String(200))
    modules: Mapped[list] = mapped_column(JSONB, default=list)
    depth: Mapped[str] = mapped_column(String(16), default="standard")

    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    phase_detail: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    plan: Mapped[dict] = mapped_column(JSONB, default=dict)
    business_context: Mapped[dict] = mapped_column(JSONB, default=dict)
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    scores: Mapped[dict] = mapped_column(JSONB, default=dict)
    data_availability: Mapped[dict] = mapped_column(JSONB, default=dict)
    cost: Mapped[dict] = mapped_column(JSONB, default=dict)
    pages_crawled: Mapped[int] = mapped_column(Integer, default=0)
    findings_count: Mapped[int] = mapped_column(Integer, default=0)


class InvestigationPage(Base):
    __tablename__ = "investigation_pages"
    __table_args__ = (UniqueConstraint("investigation_id", "url"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(2000))
    final_url: Mapped[str | None] = mapped_column(String(2000))
    status_code: Mapped[int | None] = mapped_column(Integer)
    depth: Mapped[int] = mapped_column(Integer, default=0)
    content_type: Mapped[str | None] = mapped_column(String(200))
    response_ms: Mapped[int | None] = mapped_column(Integer)
    bytes: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(Text)
    meta_description: Mapped[str | None] = mapped_column(Text)
    canonical: Mapped[str | None] = mapped_column(String(2000))
    robots_meta: Mapped[str | None] = mapped_column(String(300))
    x_robots_tag: Mapped[str | None] = mapped_column(String(300))
    lang: Mapped[str | None] = mapped_column(String(40))
    viewport: Mapped[str | None] = mapped_column(String(300))
    h1: Mapped[list] = mapped_column(JSONB, default=list)
    headings: Mapped[list] = mapped_column(JSONB, default=list)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    text_excerpt: Mapped[str | None] = mapped_column(Text)
    links_internal: Mapped[list] = mapped_column(JSONB, default=list)
    links_external: Mapped[list] = mapped_column(JSONB, default=list)
    images_total: Mapped[int] = mapped_column(Integer, default=0)
    images_missing_alt: Mapped[list] = mapped_column(JSONB, default=list)
    schema_types: Mapped[list] = mapped_column(JSONB, default=list)
    jsonld: Mapped[list] = mapped_column(JSONB, default=list)
    open_graph: Mapped[dict] = mapped_column(JSONB, default=dict)
    hreflang: Mapped[list] = mapped_column(JSONB, default=list)
    redirect_chain: Mapped[list] = mapped_column(JSONB, default=list)
    signals: Mapped[dict] = mapped_column(JSONB, default=dict)
    rendered: Mapped[dict] = mapped_column(JSONB, default=dict)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(32), default="crawler")
    error: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentRun(Base, TimestampMixin):
    __tablename__ = "agent_runs"
    __table_args__ = (UniqueConstraint("investigation_id", "agent_key"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    agent_key: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(32), default="idle")
    current_task: Mapped[str | None] = mapped_column(Text)
    waiting_on: Mapped[list] = mapped_column(JSONB, default=list)
    depends_on: Mapped[list] = mapped_column(JSONB, default=list)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    output: Mapped[dict] = mapped_column(JSONB, default=dict)
    tools_used: Mapped[list] = mapped_column(JSONB, default=list)
    findings_count: Mapped[int] = mapped_column(Integer, default=0)
    pages_checked: Mapped[int] = mapped_column(Integer, default=0)


class InvestigationEvent(Base):
    __tablename__ = "investigation_events"
    __table_args__ = (UniqueConstraint("investigation_id", "seq"), Index("ix_events_inv_seq", "investigation_id", "seq"))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"))
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(64))
    agent: Mapped[str | None] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Finding(Base, TimestampMixin):
    __tablename__ = "findings"
    __table_args__ = (Index("ix_findings_inv_cat", "investigation_id", "category"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    client_id: Mapped[str | None] = mapped_column(String(32), index=True)
    agent_key: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(40))
    check_id: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="issue")  # issue | opportunity
    title: Mapped[str] = mapped_column(String(400))
    description: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16), default="medium")  # critical|high|medium|low|info
    confidence: Mapped[float] = mapped_column(Float, default=0.9)
    affected_url: Mapped[str | None] = mapped_column(String(2000))
    affected_urls: Mapped[list] = mapped_column(JSONB, default=list)
    evidence_type: Mapped[str] = mapped_column(String(32), default="verified_check")
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    business_impact: Mapped[str | None] = mapped_column(Text)
    recommended_action: Mapped[str | None] = mapped_column(Text)
    effort: Mapped[str] = mapped_column(String(16), default="medium")  # low|medium|high
    priority_score: Mapped[float] = mapped_column(Float, default=0)
    priority_breakdown: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="open")  # open|reviewed|in_progress|resolved|dismissed
    assignee_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    validated: Mapped[bool] = mapped_column(Boolean, default=False)
    validation_note: Mapped[str | None] = mapped_column(Text)
    merged_from: Mapped[list] = mapped_column(JSONB, default=list)
    client_visible: Mapped[bool] = mapped_column(Boolean, default=True)


class FindingNote(Base, TimestampMixin):
    __tablename__ = "finding_notes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)


class RoadmapItem(Base, TimestampMixin):
    __tablename__ = "roadmap_items"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    phase: Mapped[str] = mapped_column(String(16))  # immediate|short|medium|long
    objective: Mapped[str] = mapped_column(String(400))
    work: Mapped[str | None] = mapped_column(Text)
    finding_ids: Mapped[list] = mapped_column(JSONB, default=list)
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    effort: Mapped[str] = mapped_column(String(16), default="medium")
    owner: Mapped[str | None] = mapped_column(String(120))
    dependencies: Mapped[list] = mapped_column(JSONB, default=list)
    expected_outcome: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="not_started")
    position: Mapped[int] = mapped_column(Integer, default=0)


class Competitor(Base, TimestampMixin):
    __tablename__ = "competitors"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(300))
    website: Mapped[str | None] = mapped_column(String(1000))
    source: Mapped[str] = mapped_column(String(40))  # user_supplied | grounded_search
    reason: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    profile: Mapped[dict] = mapped_column(JSONB, default=dict)
    strengths: Mapped[list] = mapped_column(JSONB, default=list)
    gaps: Mapped[list] = mapped_column(JSONB, default=list)
    opportunities: Mapped[list] = mapped_column(JSONB, default=list)
    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    crawl_status: Mapped[str] = mapped_column(String(32), default="pending")


class BrowserArtifact(Base):
    __tablename__ = "browser_artifacts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # screenshot | recording
    path: Mapped[str] = mapped_column(String(1000))
    page_url: Mapped[str | None] = mapped_column(String(2000))
    title: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str | None] = mapped_column(String(200))
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UsageRecord(Base):
    __tablename__ = "usage_records"
    __table_args__ = (Index("ix_usage_ws_created", "workspace_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str | None] = mapped_column(String(32))
    investigation_id: Mapped[str | None] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # llm | api | crawl
    agent_key: Mapped[str | None] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(120))
    purpose: Mapped[str | None] = mapped_column(String(200))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24), default="ok")
    error: Mapped[str | None] = mapped_column(Text)
    est_cost_usd: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
