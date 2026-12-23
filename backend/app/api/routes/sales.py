"""Reports, proposals, service catalogue and secure client sharing."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.api.deps import Ctx, agency_ctx, ctx, not_found, rate_limit, row
from app.core.config import settings
from app.core.text import strip_refs
from app.core.db import SessionLocal, get_db, utcnow
from app.core.security import hash_password, hash_token, new_token, verify_password
from app.llm.router import LLMContext, LLMUnavailable, structured
from app.models import (
    AgentRun, Client, Finding, Investigation, Proposal, ProposalItem, Report, RoadmapItem, Service, ShareLink, Workspace,
)
from app.reports.service import create_report_record, proposal_totals, render_proposal_pdf, render_report_pdf
from app.workers.runner import enqueue

router = APIRouter(tags=["sales"])
public = APIRouter(prefix="/public", tags=["public"])


# ============================================================ services catalogue
class ServiceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    categories: list[str] = Field(default_factory=list)
    base_price: float = Field(ge=0, le=1e9)
    pricing_model: str = Field(pattern=r"^(one_time|monthly|hourly|project)$")
    delivery_time: str | None = Field(default=None, max_length=120)
    scope: str | None = Field(default=None, max_length=4000)
    deliverables: list[str] = Field(default_factory=list)
    maintenance_fee: float | None = Field(default=None, ge=0, le=1e9)
    is_active: bool = True


@router.get("/services")
async def list_services(c: Ctx = Depends(agency_ctx)):
    rows = (await c.db.scalars(select(Service).where(Service.workspace_id == c.ws_id).order_by(Service.created_at))).all()
    return [row(s) for s in rows]


@router.post("/services")
async def create_service(body: ServiceIn, c: Ctx = Depends(agency_ctx)):
    s = Service(workspace_id=c.ws_id, is_sample=False, **body.model_dump())
    c.db.add(s)
    await c.db.commit()
    return row(s)


@router.patch("/services/{sid}")
async def update_service(sid: str, body: ServiceIn, c: Ctx = Depends(agency_ctx)):
    s = await c.db.scalar(select(Service).where(Service.id == sid, Service.workspace_id == c.ws_id))
    if not s:
        raise not_found("Service")
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    s.is_sample = False  # edited by the agency: no longer sample pricing
    await c.audit("service.updated", "service", s.id)
    await c.db.commit()
    return row(s)


@router.delete("/services/{sid}")
async def delete_service(sid: str, c: Ctx = Depends(agency_ctx)):
    s = await c.db.scalar(select(Service).where(Service.id == sid, Service.workspace_id == c.ws_id))
    if not s:
        raise not_found("Service")
    await c.db.delete(s)
    await c.db.commit()
    return {"ok": True}


# ============================================================ reports
@router.get("/reports")
async def list_reports(client_id: str | None = None, c: Ctx = Depends(ctx)):
    stmt = select(Report, Investigation.business_name, Investigation.url).join(Investigation, Investigation.id == Report.investigation_id).where(Report.workspace_id == c.ws_id)
    if c.is_viewer:
        stmt = stmt.where(Report.client_id == c.member.client_id, Report.shared_with_client.is_(True), Report.status == "ready")
    elif client_id:
        stmt = stmt.where(Report.client_id == client_id)
    rows = (await c.db.execute(stmt.order_by(Report.created_at.desc()))).all()
    return [row(r, exclude={"pdf_path"}) | {"business_name": n, "url": u} for r, n, u in rows]


class ReportIn(BaseModel):
    investigation_id: str


@router.post("/reports")
async def generate_report(body: ReportIn, c: Ctx = Depends(agency_ctx)):
    inv = await c.db.scalar(select(Investigation).where(Investigation.id == body.investigation_id, Investigation.workspace_id == c.ws_id))
    if not inv:
        raise not_found("Investigation")
    if inv.status not in ("completed", "partially_completed"):
        raise HTTPException(400, "The investigation must be completed first")
    rid = await create_report_record(inv.id, c.user.id)
    await c.audit("report.generated", "report", rid, client_id=inv.client_id)
    await c.db.commit()
    await enqueue("report_pdf", rid, c.ws_id)
    return {"id": rid, "status": "pending"}


async def get_report(c: Ctx, rid: str) -> Report:
    r = await c.db.scalar(select(Report).where(Report.id == rid, Report.workspace_id == c.ws_id))
    if not r or (c.is_viewer and (r.client_id != c.member.client_id or not r.shared_with_client)):
        raise not_found("Report")
    return r


@router.get("/reports/{rid}")
async def report_detail(rid: str, c: Ctx = Depends(ctx)):
    r = await get_report(c, rid)
    return row(r, exclude={"pdf_path"})


@router.get("/reports/{rid}/pdf")
async def report_pdf(rid: str, c: Ctx = Depends(ctx)):
    r = await get_report(c, rid)
    if r.status != "ready" or not r.pdf_path or not Path(r.pdf_path).exists():
        raise HTTPException(409, "PDF is not ready")
    await c.audit("report.downloaded", "report", r.id, client_id=r.client_id)
    await c.db.commit()
    return FileResponse(r.pdf_path, media_type="application/pdf", filename=f"{r.number}.pdf")


class ReportPatch(BaseModel):
    shared_with_client: bool


@router.patch("/reports/{rid}")
async def patch_report(rid: str, body: ReportPatch, c: Ctx = Depends(agency_ctx)):
    r = await get_report(c, rid)
    r.shared_with_client = body.shared_with_client
    await c.audit("report.share_toggled", "report", r.id, client_id=r.client_id, shared=body.shared_with_client)
    await c.db.commit()
    return row(r, exclude={"pdf_path"})


@router.post("/reports/{rid}/regenerate")
async def regenerate(rid: str, c: Ctx = Depends(agency_ctx)):
    r = await get_report(c, rid)
    r.status = "pending"
    await c.db.commit()
    await enqueue("report_pdf", r.id, c.ws_id)
    return {"ok": True}


# ============================================================ proposals
CATEGORY_SERVICE_HINT = {
    "technical_seo": "Technical SEO issues", "performance": "Performance issues", "security": "Security headers",
    "onpage_seo": "On-page SEO gaps", "content": "Content gaps", "aeo": "Answer coverage gaps", "geo": "Entity & citation gaps",
    "local_seo": "Local SEO gaps", "conversion": "Enquiry-flow gaps", "automation": "Automation opportunities",
    "competitor": "Competitive gaps",
}


class ProposalDraft(BaseModel):
    title: str
    overview: str = Field(description="2-3 sentences about the client's business from the investigation context")
    investigation_summary: str = Field(description="3-4 sentences summarising the audit, evidence-based, no invented metrics")
    problems: list[str] = Field(description="4-7 main problems, plain language, each grounded in a finding")
    opportunities: list[str] = Field(description="3-6 growth opportunities")
    next_steps: str


def _next_number(n: int) -> str:
    return f"P-{utcnow():%Y%m}-{n + 1:04d}"


class ProposalCreate(BaseModel):
    investigation_id: str


@router.post("/proposals")
async def create_proposal(body: ProposalCreate, c: Ctx = Depends(agency_ctx)):
    inv = await c.db.scalar(select(Investigation).where(Investigation.id == body.investigation_id, Investigation.workspace_id == c.ws_id))
    if not inv:
        raise not_found("Investigation")
    if inv.status not in ("completed", "partially_completed"):
        raise HTTPException(400, "The investigation must be completed first")
    findings = (await c.db.scalars(select(Finding).where(Finding.investigation_id == inv.id, Finding.status != "dismissed")
                                   .order_by(Finding.priority_score.desc()))).all()
    services = (await c.db.scalars(select(Service).where(Service.workspace_id == c.ws_id, Service.is_active.is_(True)))).all()
    ws: Workspace = c.workspace
    # service matching: each finding category -> catalogue services covering it
    by_cat: dict[str, list[Finding]] = {}
    for f in findings:
        if f.severity == "info":
            continue
        by_cat.setdefault(f.category, []).append(f)
    auto = await c.db.scalar(select(AgentRun).where(AgentRun.investigation_id == inv.id, AgentRun.agent_key == "automation"))
    auto_opps = ((auto.output or {}).get("data", {}) if auto else {}).get("opportunities", [])
    chosen: dict[str, dict] = {}
    for cat, fs in sorted(by_cat.items(), key=lambda kv: -max(f.priority_score for f in kv[1])):
        for s in services:
            if cat in (s.categories or []) and s.id not in chosen:
                if cat == "automation":
                    if not any((o.get("catalogue_service") or {}).get("id") == s.id for o in auto_opps):
                        continue
                chosen[s.id] = {"service": s, "findings": fs[:6]}
                break
    n = await c.db.scalar(select(func.count(Proposal.id)).where(Proposal.workspace_id == c.ws_id)) or 0
    client = await c.db.get(Client, inv.client_id) if inv.client_id else None
    summary = inv.summary or {}
    draft = None
    try:
        draft, _ = await structured(
            ProposalDraft,
            "You are drafting a client proposal for a digital agency from an evidence-backed audit. Use only the findings "
            "given. Never promise rankings, traffic or revenue. Professional, concise, client-friendly.",
            f"CLIENT: {inv.business_name} ({inv.url}), {inv.city or ''} {inv.country or ''}, industry {inv.industry}\n"
            f"AUDIT SUMMARY: {strip_refs(summary.get('executive_summary'))}\n"
            f"TOP FINDINGS: {json.dumps([{'title': f.title, 'severity': f.severity, 'category': f.category} for f in findings[:20]])}\n"
            f"PROPOSED SERVICES: {[v['service'].name for v in chosen.values()]}",
            tier="fast", ctx=LLMContext(c.ws_id, inv.id, "proposal"), purpose="proposal draft", max_tokens=2500,
            wait_budget_s=20)
    except LLMUnavailable:
        draft = None
    p = Proposal(
        workspace_id=c.ws_id, client_id=inv.client_id, investigation_id=inv.id, number=_next_number(n),
        title=draft.title if draft else f"Digital growth proposal for {inv.business_name}", status="draft",
        currency=ws.currency, tax_rate=ws.default_tax_rate or 0, validity_days=30, valid_until=utcnow() + timedelta(days=30),
        client_info={"name": inv.business_name, "website": inv.url, "location": ", ".join(x for x in [inv.city, inv.country] if x),
                     "contact": client.contact_name if client else None},
        overview=draft.overview if draft else (inv.business_context or {}).get("summary"),
        investigation_summary=draft.investigation_summary if draft else strip_refs(summary.get("executive_summary")),
        problems=draft.problems if draft else [f.title for f in findings if f.kind == "issue"][:6],
        opportunities=draft.opportunities if draft else [f.title for f in findings if f.kind == "opportunity"][:5],
        terms=ws.default_terms, next_steps=draft.next_steps if draft else "Approve this proposal to schedule a kickoff call.",
        milestones=[{"name": "On acceptance (kickoff)", "percent": 50, "due": "Before work begins"},
                    {"name": "On delivery of phase 1", "percent": 30, "due": "Within 30 days"},
                    {"name": "On completion", "percent": 20, "due": "At handover"}],
        created_by=c.user.id,
    )
    c.db.add(p)
    await c.db.flush()
    roadmap = (await c.db.scalars(select(RoadmapItem).where(RoadmapItem.investigation_id == inv.id).order_by(RoadmapItem.position))).all()
    phases = {"immediate": "Week 1", "short": "Weeks 2–4", "medium": "Weeks 5–8", "long": "Weeks 9–12"}
    p.timeline = [{"phase": phases[ph], "duration": ph, "activities": "; ".join(r.objective for r in roadmap if r.phase == ph)[:600]}
                  for ph in phases if any(r.phase == ph for r in roadmap)]
    for i, (sid, v) in enumerate(chosen.items()):
        s: Service = v["service"]
        c.db.add(ProposalItem(proposal_id=p.id, service_id=s.id, name=s.name, description=s.description, scope=s.scope,
                              deliverables=s.deliverables or [], quantity=1, unit_price=s.base_price, pricing_model=s.pricing_model,
                              delivery_time=s.delivery_time, maintenance_fee=s.maintenance_fee,
                              related_finding_ids=[f.id for f in v["findings"]],
                              rationale=f"{CATEGORY_SERVICE_HINT.get(v['findings'][0].category, '')}: " + "; ".join(f.title for f in v["findings"][:3]),
                              position=i))
    await c.audit("proposal.created", "proposal", p.id, client_id=inv.client_id, investigation_id=inv.id)
    await c.db.commit()
    return await proposal_detail(p.id, c)


async def get_proposal(c: Ctx, pid: str) -> Proposal:
    p = await c.db.scalar(select(Proposal).where(Proposal.id == pid, Proposal.workspace_id == c.ws_id))
    if not p or (c.is_viewer and (p.client_id != c.member.client_id or p.status == "draft")):
        raise not_found("Proposal")
    return p


@router.get("/proposals")
async def list_proposals(client_id: str | None = None, status: str | None = None, c: Ctx = Depends(ctx)):
    stmt = select(Proposal).where(Proposal.workspace_id == c.ws_id)
    if c.is_viewer:
        stmt = stmt.where(Proposal.client_id == c.member.client_id, Proposal.status != "draft")
    elif client_id:
        stmt = stmt.where(Proposal.client_id == client_id)
    if status:
        stmt = stmt.where(Proposal.status.in_(status.split(",")))
    props = (await c.db.scalars(stmt.order_by(Proposal.created_at.desc()))).all()
    out = []
    for p in props:
        await _expire(p)
        items = (await c.db.scalars(select(ProposalItem).where(ProposalItem.proposal_id == p.id))).all()
        out.append(row(p, exclude={"pdf_path"}) | {"totals": proposal_totals(p, items), "items_count": len(items)})
    await c.db.commit()
    return out


async def _expire(p: Proposal) -> None:
    if p.status in ("sent", "viewed") and p.valid_until and p.valid_until < utcnow():
        p.status = "expired"


@router.get("/proposals/{pid}")
async def proposal_detail(pid: str, c: Ctx = Depends(ctx)):
    p = await get_proposal(c, pid)
    await _expire(p)
    items = (await c.db.scalars(select(ProposalItem).where(ProposalItem.proposal_id == p.id).order_by(ProposalItem.position))).all()
    links = (await c.db.scalars(select(ShareLink).where(ShareLink.resource_type == "proposal", ShareLink.resource_id == p.id,
                                                        ShareLink.workspace_id == c.ws_id))).all() if not c.is_viewer else []
    await c.db.commit()
    return {"proposal": row(p, exclude={"pdf_path"}) | {"has_pdf": bool(p.pdf_path)}, "items": [row(i) for i in items],
            "totals": proposal_totals(p, items),
            "shares": [row(l, exclude={"token_hash", "passcode_hash"}) | {"has_passcode": bool(l.passcode_hash)} for l in links]}


class ProposalPatch(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    discount_pct: float | None = Field(default=None, ge=0, le=100)
    tax_rate: float | None = Field(default=None, ge=0, le=100)
    tax_label: str | None = Field(default=None, max_length=40)
    validity_days: int | None = Field(default=None, ge=1, le=365)
    overview: str | None = None
    investigation_summary: str | None = None
    problems: list[str] | None = None
    opportunities: list[str] | None = None
    timeline: list[dict] | None = None
    milestones: list[dict] | None = None
    terms: str | None = None
    next_steps: str | None = None
    client_info: dict | None = None


@router.patch("/proposals/{pid}")
async def patch_proposal(pid: str, body: ProposalPatch, c: Ctx = Depends(agency_ctx)):
    p = await get_proposal(c, pid)
    _editable(p)
    data = body.model_dump(exclude_unset=True)
    if "milestones" in data:
        total = sum(float(m.get("percent") or 0) for m in data["milestones"])
        if data["milestones"] and abs(total - 100) > 0.01:
            raise HTTPException(400, f"Payment milestones must add up to 100% (currently {total}%)")
    for k, v in data.items():
        setattr(p, k, v)
    if "validity_days" in data:
        p.valid_until = (p.sent_at or utcnow()) + timedelta(days=p.validity_days)
    p.pdf_path = None
    await c.db.commit()
    return await proposal_detail(pid, c)


class ItemIn(BaseModel):
    service_id: str | None = None
    name: str = Field(min_length=1, max_length=300)
    description: str | None = None
    scope: str | None = None
    deliverables: list[str] = Field(default_factory=list)
    quantity: float = Field(default=1, gt=0, le=10000)
    unit_price: float = Field(ge=0, le=1e9)
    pricing_model: str = Field(default="one_time", pattern=r"^(one_time|monthly|hourly|project)$")
    delivery_time: str | None = None
    maintenance_fee: float | None = Field(default=None, ge=0)
    rationale: str | None = None


def _editable(p: Proposal) -> None:
    if p.status in ("accepted", "rejected"):
        raise HTTPException(400, "Decided proposals cannot be edited")


@router.post("/proposals/{pid}/items")
async def add_item(pid: str, body: ItemIn, c: Ctx = Depends(agency_ctx)):
    p = await get_proposal(c, pid)
    _editable(p)
    if body.service_id and not await c.db.scalar(select(Service.id).where(Service.id == body.service_id, Service.workspace_id == c.ws_id)):
        raise not_found("Service")
    n = await c.db.scalar(select(func.count(ProposalItem.id)).where(ProposalItem.proposal_id == p.id)) or 0
    c.db.add(ProposalItem(proposal_id=p.id, position=n, **body.model_dump()))
    p.pdf_path = None
    await c.db.commit()
    return await proposal_detail(pid, c)


@router.patch("/proposals/{pid}/items/{item_id}")
async def update_item(pid: str, item_id: str, body: ItemIn, c: Ctx = Depends(agency_ctx)):
    p = await get_proposal(c, pid)
    _editable(p)
    it = await c.db.scalar(select(ProposalItem).where(ProposalItem.id == item_id, ProposalItem.proposal_id == p.id))
    if not it:
        raise not_found("Item")
    for k, v in body.model_dump().items():
        setattr(it, k, v)
    p.pdf_path = None
    await c.db.commit()
    return await proposal_detail(pid, c)


@router.delete("/proposals/{pid}/items/{item_id}")
async def delete_item(pid: str, item_id: str, c: Ctx = Depends(agency_ctx)):
    p = await get_proposal(c, pid)
    _editable(p)
    await c.db.execute(delete(ProposalItem).where(ProposalItem.id == item_id, ProposalItem.proposal_id == p.id))
    p.pdf_path = None
    await c.db.commit()
    return await proposal_detail(pid, c)


class StatusIn(BaseModel):
    status: str = Field(pattern=r"^(draft|sent|accepted|rejected)$")
    note: str | None = None


@router.post("/proposals/{pid}/status")
async def set_status(pid: str, body: StatusIn, c: Ctx = Depends(agency_ctx)):
    """Manual status updates by the agency. 'viewed' is set only by actual share-link access."""
    p = await get_proposal(c, pid)
    if body.status == "sent":
        p.sent_at = utcnow()
        p.valid_until = utcnow() + timedelta(days=p.validity_days)
    if body.status in ("accepted", "rejected"):
        p.decided_at = utcnow()
        p.decision_note = (body.note or "") + " (recorded by agency)"
    p.status = body.status
    await c.audit(f"proposal.{body.status}", "proposal", p.id, client_id=p.client_id)
    await c.db.commit()
    return await proposal_detail(pid, c)


@router.post("/proposals/{pid}/pdf")
async def proposal_pdf_build(pid: str, c: Ctx = Depends(agency_ctx)):
    p = await get_proposal(c, pid)
    info = await render_proposal_pdf(p.id)
    return {"ok": True, **info}


@router.get("/proposals/{pid}/pdf")
async def proposal_pdf(pid: str, c: Ctx = Depends(ctx)):
    p = await get_proposal(c, pid)
    if not p.pdf_path or not Path(p.pdf_path).exists():
        await render_proposal_pdf(p.id)
        await c.db.refresh(p)
    return FileResponse(p.pdf_path, media_type="application/pdf", filename=f"{p.number}.pdf")


@router.delete("/proposals/{pid}")
async def delete_proposal(pid: str, c: Ctx = Depends(agency_ctx)):
    p = await get_proposal(c, pid)
    await c.db.delete(p)
    await c.db.commit()
    return {"ok": True}


# ============================================================ share links
class ShareIn(BaseModel):
    resource_type: str = Field(pattern=r"^(report|proposal)$")
    resource_id: str
    expires_days: int = Field(default=14, ge=1, le=90)
    passcode: str | None = Field(default=None, min_length=4, max_length=64)
    allow_download: bool = True
    allow_decision: bool = True


@router.post("/shares")
async def create_share(body: ShareIn, c: Ctx = Depends(agency_ctx)):
    if body.resource_type == "report":
        r = await get_report(c, body.resource_id)
        if r.status != "ready":
            raise HTTPException(400, "Report PDF is not ready yet")
    else:
        p = await get_proposal(c, body.resource_id)
        if p.status == "draft":
            p.status, p.sent_at = "sent", utcnow()
            p.valid_until = utcnow() + timedelta(days=p.validity_days)
    tok = new_token()
    link = ShareLink(workspace_id=c.ws_id, resource_type=body.resource_type, resource_id=body.resource_id,
                     token_hash=hash_token(tok), token_hint=tok[:6], expires_at=utcnow() + timedelta(days=body.expires_days),
                     passcode_hash=hash_password(body.passcode) if body.passcode else None,
                     allow_download=body.allow_download, allow_decision=body.allow_decision and body.resource_type == "proposal",
                     created_by=c.user.id)
    c.db.add(link)
    await c.audit("share.created", body.resource_type, body.resource_id, expires_days=body.expires_days, passcode=bool(body.passcode))
    await c.db.commit()
    return {"id": link.id, "url": f"{settings.web_base_url}/share/{tok}", "expires_at": link.expires_at.isoformat(),
            "note": "Copy this link now — only a hash is stored and it cannot be shown again."}


@router.get("/shares")
async def list_shares(resource_type: str, resource_id: str, c: Ctx = Depends(agency_ctx)):
    rows = (await c.db.scalars(select(ShareLink).where(ShareLink.workspace_id == c.ws_id, ShareLink.resource_type == resource_type,
                                                       ShareLink.resource_id == resource_id).order_by(ShareLink.created_at.desc()))).all()
    return [row(l, exclude={"token_hash", "passcode_hash"}) | {"has_passcode": bool(l.passcode_hash)} for l in rows]


@router.delete("/shares/{sid}")
async def revoke_share(sid: str, c: Ctx = Depends(agency_ctx)):
    l = await c.db.scalar(select(ShareLink).where(ShareLink.id == sid, ShareLink.workspace_id == c.ws_id))
    if not l:
        raise not_found("Share link")
    l.revoked_at = utcnow()
    await c.audit("share.revoked", l.resource_type, l.resource_id)
    await c.db.commit()
    return {"ok": True}


async def _resolve_share(token: str, passcode: str | None) -> ShareLink:
    async with SessionLocal() as db:
        l = await db.scalar(select(ShareLink).where(ShareLink.token_hash == hash_token(token)))
    if not l or l.revoked_at or l.expires_at < utcnow():
        raise HTTPException(404, "This link is invalid, expired or has been revoked")
    if l.passcode_hash and not (passcode and verify_password(passcode, l.passcode_hash)):
        raise HTTPException(401, "Passcode required")
    return l


@public.get("/shares/{token}", dependencies=[Depends(rate_limit("share_view", 120, 600))])
async def public_share(token: str, x_share_passcode: str | None = Header(default=None)):
    l = await _resolve_share(token, x_share_passcode)
    async with SessionLocal() as db:
        ws = await db.get(Workspace, l.workspace_id)
        brand = {"name": ws.brand_name or ws.name, "color": ws.brand_color, "website": ws.website, "email": ws.contact_email,
                 "phone": ws.contact_phone, "has_logo": bool(ws.logo_path)}
        link = await db.get(ShareLink, l.id)
        link.view_count += 1
        link.last_viewed_at = utcnow()
        payload: dict
        if l.resource_type == "report":
            r = await db.get(Report, l.resource_id)
            inv = await db.get(Investigation, r.investigation_id)
            fs = (await db.scalars(select(Finding).where(Finding.investigation_id == inv.id, Finding.status != "dismissed",
                                                         Finding.client_visible.is_(True)).order_by(Finding.priority_score.desc()))).all()
            payload = {"type": "report", "title": r.title, "number": r.number, "generated_at": r.created_at.isoformat(),
                       "business_name": inv.business_name, "url": inv.url, "summary": strip_refs((inv.summary or {}).get("executive_summary")),
                       "scores": inv.scores, "findings": [{"title": f.title, "severity": f.severity, "category": f.category, "kind": f.kind,
                                                           "evidence_type": f.evidence_type, "recommended_action": f.recommended_action,
                                                           "affected_url": f.affected_url} for f in fs[:60]],
                       "allow_download": l.allow_download}
        else:
            p = await db.get(Proposal, l.resource_id)
            await _expire(p)
            if p.status == "sent":
                p.status, p.viewed_at = "viewed", utcnow()  # real view via the share link
            elif not p.viewed_at:
                p.viewed_at = utcnow()
            items = (await db.scalars(select(ProposalItem).where(ProposalItem.proposal_id == p.id).order_by(ProposalItem.position))).all()
            payload = {"type": "proposal", "proposal": row(p, exclude={"pdf_path", "created_by", "workspace_id"}),
                       "items": [row(i, exclude={"related_finding_ids"}) for i in items], "totals": proposal_totals(p, items),
                       "allow_download": l.allow_download, "allow_decision": l.allow_decision and p.status in ("sent", "viewed")}
        await db.commit()
    return {"brand": brand, "expires_at": l.expires_at.isoformat(), **payload}


@public.get("/shares/{token}/logo")
async def public_logo(token: str):
    async with SessionLocal() as db:
        l = await db.scalar(select(ShareLink).where(ShareLink.token_hash == hash_token(token)))
        if not l or l.revoked_at or l.expires_at < utcnow():
            raise HTTPException(404, "Not found")
        ws = await db.get(Workspace, l.workspace_id)
    if not ws.logo_path:
        raise HTTPException(404, "No logo")
    return FileResponse(ws.logo_path)


@public.get("/shares/{token}/pdf", dependencies=[Depends(rate_limit("share_pdf", 30, 600))])
async def public_pdf(token: str, passcode: str | None = None, x_share_passcode: str | None = Header(default=None)):
    l = await _resolve_share(token, x_share_passcode or passcode)
    if not l.allow_download:
        raise HTTPException(403, "Download is disabled for this link")
    async with SessionLocal() as db:
        if l.resource_type == "report":
            r = await db.get(Report, l.resource_id)
            if not r.pdf_path or not Path(r.pdf_path).exists():
                raise HTTPException(409, "PDF not available")
            return FileResponse(r.pdf_path, media_type="application/pdf", filename=f"{r.number}.pdf")
        p = await db.get(Proposal, l.resource_id)
    if not p.pdf_path or not Path(p.pdf_path).exists():
        await render_proposal_pdf(p.id)
        async with SessionLocal() as db:
            p = await db.get(Proposal, l.resource_id)
    return FileResponse(p.pdf_path, media_type="application/pdf", filename=f"{p.number}.pdf")


class DecisionIn(BaseModel):
    decision: str = Field(pattern=r"^(accept|reject)$")
    name: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=2000)


@public.post("/shares/{token}/decision", dependencies=[Depends(rate_limit("share_decision", 10, 3600))])
async def public_decision(token: str, body: DecisionIn, request: Request, x_share_passcode: str | None = Header(default=None)):
    l = await _resolve_share(token, x_share_passcode)
    if l.resource_type != "proposal" or not l.allow_decision:
        raise HTTPException(403, "Decisions are not enabled for this link")
    async with SessionLocal() as db:
        p = await db.get(Proposal, l.resource_id)
        await _expire(p)
        if p.status not in ("sent", "viewed"):
            raise HTTPException(400, f"This proposal is {p.status} and can no longer be decided")
        p.status = "accepted" if body.decision == "accept" else "rejected"
        p.decided_at = utcnow()
        p.decision_note = f"{body.name}: {body.note or ''} (via client link from {request.client.host if request.client else '?'})"
        from app.models import AuditLog
        db.add(AuditLog(workspace_id=p.workspace_id, client_id=p.client_id, action=f"proposal.{p.status}_by_client",
                        target_type="proposal", target_id=p.id, meta={"name": body.name}, created_at=utcnow()))
        await db.commit()
        return {"status": p.status}
