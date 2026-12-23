from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.base import AgentReporter, FindingDraft, SharedState, short

GROUNDING_RULES = (
    "You are a specialist on a website investigation team. Work ONLY from the evidence provided. "
    "Never invent traffic, rankings, search volumes, backlinks, reviews, ratings, conversion rates or revenue. "
    "If evidence is insufficient, say so rather than guessing. Every finding must reference a URL that appears in the "
    "evidence and, when it is about something present on a page, an exact short quote (max 20 words) copied verbatim "
    "from that page's text. When a finding is about something absent, leave evidence_quote empty and explain what you "
    "checked. Keep language concise and professional. Do not reveal hidden reasoning; output only the requested JSON."
)


class AIFinding(BaseModel):
    title: str = Field(description="Short, specific finding title")
    kind: Literal["issue", "opportunity"] = "issue"
    severity: Literal["high", "medium", "low", "info"] = "medium"
    affected_url: str = Field(description="One URL from the evidence")
    evidence_quote: str = Field("", description="Verbatim quote from that page, or empty if about absence")
    rationale: str = Field(description="What was observed and why it matters (2 sentences max)")
    business_impact: str
    recommended_action: str
    effort: Literal["low", "medium", "high"] = "medium"
    confidence: float = Field(0.6, ge=0, le=1)


def digest_pages(s: SharedState, limit: int = 12, chars: int = 900, prefer: str | None = None) -> str:
    pages = s.html_pages()
    if prefer:
        rx = re.compile(prefer, re.I)
        pages = sorted(pages, key=lambda p: (0 if rx.search(p["url"] + " " + (p.get("title") or "")) else 1, p.get("depth", 0)))
    out = []
    for p in pages[:limit]:
        heads = " | ".join(f"H{h['level']}: {h['text'][:80]}" for h in (p.get("headings") or [])[:14])
        out.append(
            f"URL: {p['url']}\nTITLE: {p.get('title') or ''}\nMETA: {short(p.get('meta_description'), 200)}\n"
            f"WORDS: {p.get('word_count')}\nHEADINGS: {heads}\nSCHEMA: {', '.join(p.get('schema_types') or [])}\n"
            f"TEXT: {short(p.get('main_text') or p.get('text'), chars)}"
        )
    return "\n\n---\n\n".join(out)


def business_brief(s: SharedState) -> str:
    i = s.inv
    bc = s.business_context or {}
    lines = [
        f"Business: {i.business_name}", f"Website: {i.url}", f"Industry: {i.industry or 'n/a'}",
        f"Location: {', '.join(x for x in [i.city, i.country] if x) or 'n/a'}",
        f"Service areas: {', '.join(i.service_areas) or 'n/a'}",
        f"Stated services: {', '.join(i.services) or 'n/a'}",
        f"Target audience: {i.target_audience or 'n/a'}", f"Objective: {i.objective or 'n/a'}",
        f"Primary conversion goal: {i.conversion_goal or 'n/a'}",
    ]
    if bc.get("summary"):
        lines.append(f"Orchestrator business context: {bc['summary']}")
    if bc.get("offerings"):
        lines.append("Offerings observed on site: " + ", ".join(bc["offerings"][:20]))
    return "\n".join(lines)


async def save_ai_findings(r: AgentReporter, s: SharedState, items: list[AIFinding], category: str, prefix: str,
                           model: str) -> int:
    n = 0
    for i, it in enumerate(items):
        page = s.page_by_url(it.affected_url)
        url = page["url"] if page else it.affected_url
        slug = re.sub(r"[^a-z0-9]+", "_", it.title.lower())[:40]
        rec = await r.finding(FindingDraft(
            check_id=f"{prefix}_{slug}", category=category, kind=it.kind, title=it.title, description=it.rationale,
            severity=it.severity, confidence=min(it.confidence, 0.8), affected_url=url,
            evidence_type="ai_interpretation",
            evidence={"type": "ai_interpretation", "description": it.rationale, "source_url": url,
                      "snippet": it.evidence_quote or None, "model": model},
            business_impact=it.business_impact, recommended_action=it.recommended_action, effort=it.effort,
        ))
        n += 1 if rec else 0
    return n
