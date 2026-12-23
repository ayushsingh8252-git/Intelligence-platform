"""Search evidence of one audit: SERP Intelligence output, keyword research, SERP competitors and the raw snapshots."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.api.deps import Ctx, agency_ctx, not_found
from app.integrations.serpapi import domain_of
from app.models import AgentRun, Competitor, Investigation, SerpSnapshot

router = APIRouter(tags=["serp_audit"])

SECRET_KEYS = {"api_key", "apikey", "serp_api_key", "serpapi_api_key"}


def _scrub(v: Any) -> Any:
    """Defence in depth: snapshots are stored without credentials, but never echo one even if a field slipped in."""
    if isinstance(v, dict):
        return {k: _scrub(x) for k, x in v.items() if str(k).lower() not in SECRET_KEYS and k != "search_parameters"}
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    return v


def _competitor(c: Competitor) -> dict[str, Any]:
    ev = c.evidence or {}
    serp_ev = ev.get("type") == "serp"
    return {"id": c.id, "name": c.name, "domain": domain_of(c.website), "website": c.website, "source": c.source,
            "relevance": ev.get("relevance") if serp_ev else None, "confidence": ev.get("confidence") if serp_ev else None,
            "classification": ev.get("classification") if serp_ev else None, "reason": c.reason,
            "shared_queries": ev.get("shared_queries", []) if serp_ev else [],
            "collected_at": ev.get("collected_at") if serp_ev else None, "crawl_status": c.crawl_status}


@router.get("/investigations/{inv_id}/serp")
async def investigation_serp(inv_id: str, c: Ctx = Depends(agency_ctx)):
    inv = await c.db.scalar(select(Investigation).where(Investigation.id == inv_id, Investigation.workspace_id == c.ws_id))
    if not inv:
        raise not_found("Investigation")
    runs = {r.agent_key: r for r in (await c.db.scalars(select(AgentRun).where(
        AgentRun.investigation_id == inv.id, AgentRun.agent_key.in_(["serp", "keywords"])))).all()}

    def data(key: str) -> dict[str, Any]:
        r = runs.get(key)
        d = ((r.output or {}).get("data") if r and r.output else None)
        if d:
            return _scrub(d)
        if r and r.status == "skipped":
            return {"status": "not_run", "reason": "Module not selected for this investigation"}
        if r and r.status == "failed":
            return {"status": "unavailable", "reason": r.error or "Agent failed"}
        return {"status": "not_run", **({"agent_status": r.status} if r else {})}

    comps = (await c.db.scalars(select(Competitor).where(Competitor.investigation_id == inv.id,
                                                         Competitor.workspace_id == c.ws_id).order_by(Competitor.created_at))).all()
    snaps = (await c.db.scalars(select(SerpSnapshot).where(SerpSnapshot.investigation_id == inv.id,
                                                           SerpSnapshot.workspace_id == c.ws_id).order_by(SerpSnapshot.created_at))).all()
    return {
        "serp": data("serp"),
        "keywords": data("keywords"),
        "competitors": [_competitor(x) for x in comps],
        "snapshots": [{"id": x.id, "query": x.query, "location": x.location,
                       "fetched_at": (x.result or {}).get("fetched_at") or (x.created_at.isoformat() if x.created_at else None),
                       "cached": x.cached, "result": _scrub(x.result or {})} for x in snaps],
    }
