from __future__ import annotations

import asyncio
import hashlib
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import update

from app.core.db import SessionLocal, utcnow
from app.core.events import EventEmitter
from app.llm.router import LLMContext
from app.models import AgentRun, Finding

AGENTS: dict[str, dict[str, Any]] = {
    "orchestrator": {"name": "Orchestrator", "short": "ORC", "role": "Plans, delegates, validates and coordinates"},
    "crawler": {"name": "Site Crawler & Browser", "short": "CRW", "role": "Crawls pages and drives the real browser"},
    "technical": {"name": "Technical SEO", "short": "TEC", "role": "Crawlability, indexability, metadata, performance"},
    "content": {"name": "On-page & Content", "short": "CON", "role": "Intent, service pages, content gaps"},
    "serp": {"name": "SERP Intelligence", "short": "SRP", "role": "Live Google results for the business's services and places"},
    "keywords": {"name": "Keyword Research", "short": "KWR", "role": "Discovered keywords, intent and content opportunities"},
    "aeo": {"name": "AEO", "short": "AEO", "role": "Answer coverage, FAQs, question structure"},
    "geo": {"name": "GEO", "short": "GEO", "role": "Entity clarity, citations, AI accessibility"},
    "local": {"name": "Local SEO & Maps", "short": "LOC", "role": "NAP, location pages, local signals"},
    "competitor": {"name": "Competitor Intelligence", "short": "CMP", "role": "Discovers and compares competitors"},
    "conversion": {"name": "Conversion Audit", "short": "CVR", "role": "CTAs, forms, trust, enquiry paths"},
    "automation": {"name": "AI Automation", "short": "AUT", "role": "Where AI automation creates value"},
    "strategist": {"name": "Growth Strategist", "short": "STR", "role": "Synthesis, prioritisation, roadmap"},
}

# module key (as selected in the investigation form) -> agent key
MODULE_AGENT = {
    "technical_seo": "technical", "onpage_seo": "content", "content": "content", "aeo": "aeo", "geo": "geo",
    "local_seo": "local", "competitors": "competitor", "conversion": "conversion", "automation": "automation",
    "ai_visibility": "geo", "serp": "serp", "keywords": "keywords",
}
ALL_MODULES = ["technical_seo", "onpage_seo", "content", "aeo", "geo", "ai_visibility", "local_seo", "competitors",
               "conversion", "automation", "serp", "keywords"]

DEPENDENCIES: dict[str, list[str]] = {
    "technical": ["crawler"],
    "content": ["crawler"],
    "local": ["crawler", "serp"],
    "conversion": ["crawler"],
    "serp": ["crawler", "content"],
    "keywords": ["serp", "content"],
    "aeo": ["crawler", "content", "serp"],
    "geo": ["crawler", "technical"],
    "competitor": ["crawler", "content", "serp"],
    "automation": ["conversion", "content"],
}

# Agents that do not read the orchestrator's business context, so they may start while it is still being derived.
CONTEXT_FREE = {"technical"}

CATEGORIES = ("technical_seo", "onpage_seo", "content", "aeo", "geo", "local_seo", "competitor", "conversion",
              "automation", "performance", "security")

EvidenceType = Literal["verified_check", "provider_measurement", "ai_interpretation", "user_supplied", "missing_data"]


class FindingDraft(BaseModel):
    check_id: str
    category: str
    kind: Literal["issue", "opportunity"] = "issue"
    title: str
    description: str = ""
    severity: Literal["critical", "high", "medium", "low", "info"] = "medium"
    confidence: float = Field(0.9, ge=0, le=1)
    affected_url: str | None = None
    affected_urls: list[str] = Field(default_factory=list)
    evidence_type: EvidenceType = "verified_check"
    evidence: dict[str, Any] = Field(default_factory=dict)
    business_impact: str = ""
    recommended_action: str = ""
    effort: Literal["low", "medium", "high"] = "medium"

    def fingerprint(self) -> str:
        key = f"{self.category}|{self.check_id}|{(self.affected_url or '').rstrip('/').lower()}"
        return hashlib.sha256(key.encode()).hexdigest()[:40]


@dataclass
class InvestigationInput:
    id: str
    workspace_id: str
    client_id: str | None
    url: str
    business_name: str
    industry: str | None
    business_type: str | None
    country: str | None
    city: str | None
    service_areas: list[str]
    language: str | None
    services: list[str]
    products: list[str]
    target_audience: str | None
    competitors: list[str]
    objective: str | None
    conversion_goal: str | None
    modules: list[str]
    depth: str


@dataclass
class SharedState:
    """In-memory working state of one investigation; everything durable is also persisted."""

    inv: InvestigationInput
    pages: list[dict[str, Any]] = field(default_factory=list)
    crawl: dict[str, Any] = field(default_factory=dict)
    browser: dict[str, Any] = field(default_factory=dict)  # url -> browser inspection result
    business_context: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    findings: list[dict[str, Any]] = field(default_factory=list)  # persisted finding dicts (with id)
    availability: dict[str, dict[str, Any]] = field(default_factory=dict)
    known_urls: list[str] = field(default_factory=list)  # every internal URL seen in sitemaps or links
    # SERP snapshots collected by the SERP Intelligence agent, shared with competitor / keywords / local / aeo:
    # {"status", "reason", "own_domain", "collected_at", "results": [{"query", "kind", "location", "result": SerpResult dict}]}
    serp: dict[str, Any] = field(default_factory=dict)

    def serp_results(self, *kinds: str) -> list[dict[str, Any]]:
        """Successful SERP snapshots of this audit (optionally only the given query kinds)."""
        if self.serp.get("status") != "available":
            return []
        return [x for x in self.serp.get("results", []) if not kinds or x.get("kind") in kinds]

    def find_known_page(self, topic: str) -> str | None:
        """A URL (crawled or only listed in the sitemap/links) whose path clearly matches a service/topic."""
        stop = {"and", "the", "for", "services", "service", "page", "pages", "dedicated", "landing", "in", "of", "a", "to"}
        words = [w for w in re.findall(r"[a-z0-9]+", topic.lower()) if w not in stop and len(w) > 1]
        if not words:
            return None
        alias = {"ppc": ["ppc", "pay-per-click", "google-ads", "adwords"], "seo": ["seo", "search-engine-optimization"],
                 "smm": ["social-media"], "website": ["website", "web"], "development": ["development", "develop"]}
        best = None
        for u in self.known_urls or [p.get("url", "") for p in self.pages]:
            path = re.sub(r"https?://[^/]+", "", u.lower())
            if not path.strip("/"):
                continue
            ok = all(any(a in path for a in alias.get(w, [w[:-1] if w.endswith("s") and len(w) > 4 else w])) for w in words)
            if ok and (best is None or len(path) < len(best[1])):
                best = (u, path)
        return best[0] if best else None

    def html_pages(self) -> list[dict[str, Any]]:
        return [p for p in self.pages if p.get("status_code") == 200 and p.get("title") is not None]

    def page_by_url(self, url: str | None) -> dict[str, Any] | None:
        if not url:
            return None
        u = url.rstrip("/").lower()
        for p in self.pages:
            if (p.get("url") or "").rstrip("/").lower() == u or (p.get("final_url") or "").rstrip("/").lower() == u:
                return p
        return None

    def mark(self, key: str, status: str, detail: str) -> None:
        self.availability[key] = {"status": status, "detail": detail}


class AgentReporter:
    """The only way agents talk to the outside world: status, messages, tools, findings."""

    def __init__(self, key: str, emitter: EventEmitter, state: SharedState):
        self.key = key
        self.emitter = emitter
        self.state = state
        self.tools_used: list[str] = []
        self.findings_count = 0
        self.warnings: list[str] = []
        self.llm = LLMContext(workspace_id=state.inv.workspace_id, investigation_id=state.inv.id, agent_key=key)

    async def _update_run(self, **values: Any) -> None:
        async with SessionLocal() as db:
            await db.execute(
                update(AgentRun).where(AgentRun.investigation_id == self.state.inv.id, AgentRun.agent_key == self.key)
                .values(**values, updated_at=utcnow())
            )
            await db.commit()

    async def status(self, status: str, task: str | None = None, **extra: Any) -> None:
        values: dict[str, Any] = {"status": status}
        if task is not None:
            values["current_task"] = task
        if "waiting_on" in extra:
            values["waiting_on"] = extra["waiting_on"]
        # the checkpoint row and the event are independent writes: do them together instead of back to back
        await asyncio.gather(self._update_run(**values),
                             self.emitter.emit("agent.status_changed", self.key, status=status, task=task, **extra))

    async def message(self, to: str, text: str, kind: str = "update", refs: list[str] | None = None,
                      data: dict | None = None) -> None:
        await self.emitter.emit("agent.message_sent", self.key, to=to, text=text, kind=kind, refs=refs or [],
                                data=data or {})

    @asynccontextmanager
    async def tool(self, name: str, detail: str = ""):
        if name not in self.tools_used:
            self.tools_used.append(name)
        t = time.perf_counter()
        await self.emitter.emit("agent.tool_started", self.key, tool=name, detail=detail)
        result: dict[str, Any] = {}
        try:
            yield result
        except Exception as e:
            await self.emitter.emit("agent.tool_completed", self.key, tool=name, ok=False, error=str(e)[:300],
                                    elapsed_ms=int((time.perf_counter() - t) * 1000))
            raise
        await self.emitter.emit("agent.tool_completed", self.key, tool=name, ok=True,
                                elapsed_ms=int((time.perf_counter() - t) * 1000), summary=result.get("summary"))

    async def warn(self, text: str) -> None:
        self.warnings.append(text)
        await self.emitter.emit("agent.warning", self.key, text=text)

    async def finding(self, d: FindingDraft) -> dict[str, Any] | None:
        fp = d.fingerprint()
        for f in self.state.findings:
            if f["fingerprint"] == fp:
                return None  # exact duplicate from the same check
        row = Finding(
            investigation_id=self.state.inv.id, workspace_id=self.state.inv.workspace_id,
            client_id=self.state.inv.client_id, agent_key=self.key, category=d.category, check_id=d.check_id,
            fingerprint=fp, kind=d.kind, title=d.title[:400], description=d.description, severity=d.severity,
            confidence=round(d.confidence, 2), affected_url=d.affected_url, affected_urls=d.affected_urls[:50],
            evidence_type=d.evidence_type, evidence=d.evidence, business_impact=d.business_impact,
            recommended_action=d.recommended_action, effort=d.effort,
            validated=d.evidence_type in ("verified_check", "provider_measurement"),
        )
        async with SessionLocal() as db:
            db.add(row)
            await db.commit()
            await db.refresh(row)
        rec = {**d.model_dump(), "id": row.id, "fingerprint": fp, "agent_key": self.key, "validated": row.validated}
        self.state.findings.append(rec)
        self.findings_count += 1
        await self.emitter.emit("agent.finding_created", self.key, finding_id=row.id, title=d.title,
                                severity=d.severity, category=d.category, kind=d.kind, evidence_type=d.evidence_type,
                                affected_url=d.affected_url, confidence=d.confidence)
        return rec


class AgentOutput(BaseModel):
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    pages_checked: int = 0
    partial: bool = False


def domain_placeholder(url: str) -> str:
    """Display name used when an investigation is started from a URL only (replaced once the site is read)."""
    host = (re.sub(r"^[a-z]+://", "", (url or "").strip().lower()).split("/")[0].split(":")[0]).removeprefix("www.")
    return host or "Website"


def short(text: str | None, n: int = 600) -> str:
    t = (text or "").strip()
    return t if len(t) <= n else t[: n - 1] + "…"
