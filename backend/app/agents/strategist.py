"""Growth Strategist: priority scoring (deterministic, documented), synthesis and roadmap."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import delete, update

from app.agents.base import AgentOutput, AgentReporter, SharedState
from app.agents.common import business_brief
from app.core.db import SessionLocal
from app.llm.router import LLMUnavailable, structured
from app.models import Finding, RoadmapItem

KEY = "strategist"

SEVERITY_IMPACT = {"critical": 10, "high": 7, "medium": 4, "low": 2, "info": 1}
CATEGORY_WEIGHT = {"conversion": 1.25, "local_seo": 1.15, "technical_seo": 1.1, "performance": 1.1, "content": 1.0,
                   "onpage_seo": 1.0, "aeo": 0.95, "geo": 0.95, "competitor": 0.9, "automation": 0.9, "security": 0.8}
EFFORT_FACTOR = {"low": 1.0, "medium": 1.6, "high": 2.4}
PENALTY = {"critical": 25, "high": 12, "medium": 6, "low": 2, "info": 0}
AREAS = {
    "technical": ["technical_seo", "performance", "security"],
    "onpage_content": ["onpage_seo", "content"],
    "aeo": ["aeo"], "geo": ["geo"], "local": ["local_seo"], "conversion": ["conversion"],
}
METHODOLOGY = (
    "Priority = severity impact (critical 10, high 7, medium 4, low 2, info 1) × category business weight "
    "(conversion 1.25, local 1.15, technical/performance 1.1, content/on-page 1.0, AEO/GEO 0.95, competitor/automation 0.9, "
    "security 0.8) × confidence ÷ effort factor (low 1.0, medium 1.6, high 2.4), scaled to 0–100. "
    "Area scores start at 100 and subtract per open issue (critical 25, high 12, medium 6, low 2); opportunities do not "
    "reduce scores. These are internal prioritisation indices derived from this audit's findings — not search-engine metrics."
)


def score(f: dict) -> tuple[float, dict]:
    imp = SEVERITY_IMPACT.get(f["severity"], 2)
    w = CATEGORY_WEIGHT.get(f["category"], 1.0)
    eff = EFFORT_FACTOR.get(f["effort"], 1.6)
    conf = float(f.get("confidence") or 0.5)
    raw = imp * w * conf / eff
    val = round(min(100.0, raw / 10 * 100), 1)
    return val, {"impact": imp, "category_weight": w, "confidence": conf, "effort_factor": eff}


class RoadmapEntry(BaseModel):
    phase: Literal["immediate", "short", "medium", "long"] = Field(description="immediate=0-7d, short=8-30d, medium=31-60d, long=61-90d")
    objective: str
    finding_ids: list[str]
    work: str
    priority: Literal["high", "medium", "low"]
    effort: Literal["low", "medium", "high"]
    owner: str = Field(description="Role, e.g. 'Web developer', 'SEO specialist', 'Content writer'")
    dependencies: list[str] = Field(default_factory=list)
    expected_outcome: str = Field(description="Qualitative; no traffic/revenue numbers")


class Theme(BaseModel):
    theme: str
    finding_ids: list[str]


class CommercialOpp(BaseModel):
    service_category: str
    rationale: str
    finding_ids: list[str]


class Synthesis(BaseModel):
    executive_summary: str = Field(description="4-6 sentences for a business owner; reference only the findings")
    overall_assessment: str = Field(description="2-3 sentences")
    key_themes: list[Theme] = Field(description="3-5 themes")
    roadmap: list[RoadmapEntry] = Field(description="8-14 roadmap actions across the four phases")
    commercial_opportunities: list[CommercialOpp] = Field(description="Agency services this audit justifies")


def fallback_roadmap(findings: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for f in findings:
        if f["severity"] == "info":
            continue
        if f["effort"] == "low" and f["priority_score"] >= 35:
            phase = "immediate"
        elif f["effort"] == "low":
            phase = "short"
        elif f["effort"] == "medium":
            phase = "medium"
        else:
            phase = "long"
        groups[(phase, f["category"])].append(f)
    out = []
    labels = {"technical_seo": "Fix technical SEO issues", "onpage_seo": "Improve on-page SEO", "content": "Strengthen content",
              "aeo": "Improve answer coverage", "geo": "Strengthen entity & citation signals", "local_seo": "Improve local SEO",
              "conversion": "Improve enquiry conversion", "automation": "Implement AI automation", "performance": "Improve performance",
              "security": "Harden security headers", "competitor": "Close competitor gaps"}
    for (phase, cat), fs in groups.items():
        fs.sort(key=lambda x: -x["priority_score"])
        out.append({"phase": phase, "objective": labels.get(cat, cat), "finding_ids": [f["id"] for f in fs[:8]],
                    "work": "; ".join(f["title"] for f in fs[:4]), "priority": "high" if fs[0]["priority_score"] >= 45 else "medium",
                    "effort": fs[0]["effort"], "owner": "Agency team", "dependencies": [],
                    "expected_outcome": "Resolves: " + "; ".join(f["title"] for f in fs[:3])})
    return out


def search_visibility(s: SharedState) -> dict:
    """Compact SERP / keyword evidence for the synthesis (observed Google results only; no volumes)."""
    serp = (s.outputs.get("serp") or {}).get("data") or {}
    kw = (s.outputs.get("keywords") or {}).get("data") or {}
    if serp.get("status") != "available":
        return {"status": serp.get("status") or "not_run", "reason": serp.get("reason")}
    return {
        "status": "available", "source": serp.get("source"), "collected_at": serp.get("collected_at"),
        "searches": [{"query": q["query"], "kind": q["kind"], "own_position": q["own_position"]} for q in serp.get("queries", [])],
        "local_pack": serp.get("local"),
        "serp_competitors": [{"name": c.get("name"), "classification": c.get("classification"), "relevance": c.get("relevance")}
                             for c in ((s.outputs.get("competitor") or {}).get("data") or {}).get("competitors", [])
                             if c.get("source") == "serp"],
        "high_opportunity_keywords": [{"keyword": k["keyword"], "intent": k["intent"], "reason": k["opportunity_reason"]}
                                      for k in kw.get("keywords", []) if k.get("opportunity") == "high"][:12],
        "content_opportunities": [{"title": o["title"], "format": o["format"]} for o in kw.get("content_opportunities", [])][:8],
    }


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    await r.status("working", f"Scoring and prioritising {len(s.findings)} validated findings")
    findings = s.findings
    async with SessionLocal() as db:
        for f in findings:
            val, br = score(f)
            f["priority_score"] = val
            await db.execute(update(Finding).where(Finding.id == f["id"]).values(priority_score=val, priority_breakdown=br))
        await db.commit()

    area_scores = {}
    for area, cats in AREAS.items():
        issues = [f for f in findings if f["category"] in cats and f["kind"] == "issue"]
        area_scores[area] = max(0, 100 - sum(PENALTY.get(f["severity"], 0) for f in issues))
    overall = round(sum(area_scores.values()) / len(area_scores))
    area_agent = {"technical": "technical", "onpage_content": "content", "aeo": "aeo", "geo": "geo", "local": "local", "conversion": "conversion"}
    partial_areas = [a for a, ag in area_agent.items() if (s.outputs.get(ag) or {}).get("partial") or ag not in s.outputs]
    counts = {sev: sum(1 for f in findings if f["severity"] == sev) for sev in SEVERITY_IMPACT}

    ranked = sorted(findings, key=lambda f: -f["priority_score"])
    compact = [{"id": f["id"], "title": f["title"], "category": f["category"], "kind": f["kind"], "severity": f["severity"],
                "effort": f["effort"], "priority": f["priority_score"], "evidence_type": f["evidence_type"]} for f in ranked[:50]]
    visibility = search_visibility(s)
    if visibility["status"] == "available":
        await r.message("keywords", f"Using Google search evidence: {len(visibility['searches'])} searches, "
                        f"{len(visibility['high_opportunity_keywords'])} high-opportunity keywords.", kind="ack")
    await r.message("orchestrator", f"Received {len(findings)} findings from specialists; requesting synthesis.", kind="ack")
    syn = None
    model = None
    async with r.tool("llm_synthesis", "executive summary, themes and 90-day roadmap") as t:
        try:
            syn, res = await structured(
                Synthesis,
                "You are the Growth Strategist synthesising a multi-agent website investigation. Use ONLY the findings "
                "provided; reference them by id. Distinguish verified checks from AI interpretations. Never invent metrics, "
                "rankings, traffic or ROI. Roadmap must be specific to these findings, not generic advice. SEARCH VISIBILITY "
                "is observed Google results for this audit's searches (positions as collected, no search volumes): use it to "
                "prioritise service, location and content work, citing the relevant finding ids.",
                f"BUSINESS\n{business_brief(s)}\n\nAREA SCORES (internal index): {area_scores}\nSEVERITY COUNTS: {counts}\n\n"
                f"SEARCH VISIBILITY (SerpApi · Google)\n{json.dumps(visibility, default=str)[:4000]}\n\n"
                f"FINDINGS (ranked by priority)\n{json.dumps(compact)}",
                tier="smart", ctx=r.llm, purpose="strategist synthesis", max_tokens=7000)
            model = f"{res.provider}:{res.model}"
            t["summary"] = f"{len(syn.roadmap)} roadmap actions, {len(syn.key_themes)} themes ({model})"
        except LLMUnavailable as e:
            t["summary"] = f"LLM unavailable: {str(e)[:120]}"
            await r.warn("AI synthesis unavailable; using deterministic roadmap from priority scores.")

    valid = {f["id"] for f in findings}
    if syn:
        roadmap = [dict(e.model_dump(), finding_ids=[i for i in e.finding_ids if i in valid]) for e in syn.roadmap]
        roadmap = [e for e in roadmap if e["finding_ids"]] or fallback_roadmap(ranked)
        themes = [dict(t.model_dump(), finding_ids=[i for i in t.finding_ids if i in valid]) for t in syn.key_themes]
        commercial = [dict(c.model_dump(), finding_ids=[i for i in c.finding_ids if i in valid]) for c in syn.commercial_opportunities]
        summary_text, assessment = syn.executive_summary, syn.overall_assessment
    else:
        roadmap = fallback_roadmap(ranked)
        themes, commercial = [], []
        top = ranked[:3]
        summary_text = (f"The investigation of {s.inv.business_name} produced {len(findings)} findings "
                        f"({counts['critical']} critical, {counts['high']} high, {counts['medium']} medium). Highest priority: "
                        + "; ".join(f["title"] for f in top) + ". (Generated without AI synthesis — model unavailable.)")
        assessment = f"Internal overall index {overall}/100 based on open issues by severity."

    async with SessionLocal() as db:
        await db.execute(delete(RoadmapItem).where(RoadmapItem.investigation_id == s.inv.id))
        order = {"immediate": 0, "short": 1, "medium": 2, "long": 3}
        for i, e in enumerate(sorted(roadmap, key=lambda x: order[x["phase"]])):
            db.add(RoadmapItem(investigation_id=s.inv.id, workspace_id=s.inv.workspace_id, phase=e["phase"],
                               objective=e["objective"][:400], work=e["work"], finding_ids=e["finding_ids"],
                               priority=e["priority"], effort=e["effort"], owner=e["owner"], dependencies=e["dependencies"],
                               expected_outcome=e["expected_outcome"], position=i))
        await db.commit()
    await r.message("orchestrator", f"Synthesis complete: {len(roadmap)} roadmap actions; top priority “{ranked[0]['title'] if ranked else 'n/a'}”.",
                    kind="result", refs=[f["id"] for f in ranked[:5]])
    return AgentOutput(
        summary=f"Prioritised {len(findings)} findings into {len(roadmap)} roadmap actions.",
        data={"partial_areas": partial_areas, "executive_summary": summary_text, "overall_assessment": assessment, "themes": themes,
              "commercial_opportunities": commercial, "area_scores": area_scores, "overall_score": overall,
              "severity_counts": counts, "methodology": METHODOLOGY, "synthesis_model": model, "search_visibility": visibility,
              "top_findings": [f["id"] for f in ranked[:10]]},
        partial=syn is None,
    )
