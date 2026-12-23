"""White-label PDF generation (reports and proposals) via HTML templates printed by headless Chromium."""

from __future__ import annotations

import html
import logging
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.async_api import async_playwright
from sqlalchemy import func, select

from app.core.config import settings
from app.core.text import strip_refs
from app.core.db import SessionLocal, utcnow
from app.models import (
    AgentRun, BrowserArtifact, Client, Competitor, Finding, Investigation, Proposal, ProposalItem, Report, RoadmapItem,
    VisibilityProject, VisibilityResult, VisibilityRun, Workspace,
)

log = logging.getLogger("reports")
TEMPLATES = Path(__file__).parent / "templates"
env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html"]))

CATEGORY_LABEL = {"technical_seo": "Technical SEO", "onpage_seo": "On-page SEO", "content": "Content", "aeo": "AEO",
                  "geo": "GEO", "local_seo": "Local SEO", "competitor": "Competitors", "conversion": "Conversion",
                  "automation": "AI automation", "performance": "Performance", "security": "Security"}
EVIDENCE_LABEL = {"verified_check": "Verified check", "provider_measurement": "Provider measurement",
                  "ai_interpretation": "AI interpretation", "user_supplied": "User supplied", "missing_data": "Missing data"}
PHASE_LABEL = {"immediate": "Immediate · 0–7 days", "short": "Short term · 8–30 days", "medium": "Medium term · 31–60 days",
               "long": "Long term · 61–90 days"}
SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def money(v: float | None, cur: str) -> str:
    if v is None:
        return "—"
    sym = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "AUD": "A$"}.get(cur, cur + " ")
    if cur == "INR":
        s = f"{v:,.0f}"
        n = f"{int(round(v))}"
        if len(n) > 3:
            head, tail = n[:-3], n[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:])
                head = head[:-2]
            if head:
                parts.insert(0, head)
            s = ",".join(parts) + "," + tail
        return f"{sym}{s}"
    return f"{sym}{v:,.2f}"


env.filters["money"] = money
env.filters["norefs"] = strip_refs
env.filters["cat"] = lambda c: CATEGORY_LABEL.get(c, c)
env.filters["ev"] = lambda e: EVIDENCE_LABEL.get(e, e)
env.filters["phase"] = lambda p: PHASE_LABEL.get(p, p)
env.filters["date"] = lambda d: d.strftime("%d %b %Y") if d else "—"


def iso_date(v: str | None) -> str:
    """'2026-12-23T10:00:00+00:00' -> '23 Dec 2026' (collection dates of provider data)."""
    if not v:
        return "—"
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).strftime("%d %b %Y")
    except ValueError:
        return str(v)[:10]


env.filters["isodate"] = iso_date
SOURCE_LABEL = {"user_supplied": "User supplied", "serp": "Google results", "grounded_search": "Grounded search"}
env.filters["compsource"] = lambda s: SOURCE_LABEL.get(s, s)


async def _print_pdf(html_doc: str, out: Path, header_left: str, footer_left: str, color: str) -> dict[str, Any]:
    footer = (
        f'<div style="font-family:Segoe UI,Arial,sans-serif;font-size:7.5px;color:#6b7280;width:100%;padding:0 14mm;'
        f'display:flex;justify-content:space-between;"><span>{html.escape(footer_left)}</span>'
        '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>'
    )
    header = (
        f'<div style="font-family:Segoe UI,Arial,sans-serif;font-size:7.5px;color:#9ca3af;width:100%;padding:0 14mm;'
        f'display:flex;justify-content:space-between;"><span>{html.escape(header_left)}</span>'
        f'<span style="color:{html.escape(color)}">■</span></div>'
    )
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(java_script_enabled=False)
        page = await ctx.new_page()

        async def block_remote(route):
            if route.request.url.startswith(("data:", "file:", "about:")):
                await route.continue_()
            else:
                await route.abort()
        await page.route("**/*", block_remote)
        await page.set_content(html_doc, wait_until="load")
        await page.pdf(path=str(out), format="A4", print_background=True, display_header_footer=True,
                       header_template=header, footer_template=footer,
                       margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"})
        await browser.close()
    data = out.read_bytes()
    pages = data.count(b"/Type /Page") - data.count(b"/Type /Pages")
    return {"bytes": len(data), "pages": pages}


def _logo_data_uri(ws: Workspace) -> str | None:
    if not ws.logo_path:
        return None
    p = Path(ws.logo_path)
    if not p.exists():
        return None
    import base64
    mime = "image/png" if p.suffix.lower() == ".png" else "image/svg+xml" if p.suffix.lower() == ".svg" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


def _shot_uri(path: str) -> str | None:
    import base64
    p = Path(path)
    if p.exists() and p.stat().st_size < 600_000:
        return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()
    return None


async def create_report_record(investigation_id: str, user_id: str | None = None) -> str:
    async with SessionLocal() as db:
        inv = await db.get(Investigation, investigation_id)
        n = await db.scalar(select(func.count(Report.id)).where(Report.workspace_id == inv.workspace_id)) or 0
        rep = Report(workspace_id=inv.workspace_id, client_id=inv.client_id, investigation_id=inv.id,
                     number=f"GI-{utcnow():%Y%m}-{n + 1:04d}", title=f"Growth Intelligence Report — {inv.business_name}",
                     status="pending", created_by=user_id or inv.created_by)
        db.add(rep)
        await db.commit()
        return rep.id


async def report_context(report_id: str) -> dict[str, Any]:
    async with SessionLocal() as db:
        rep = await db.get(Report, report_id)
        inv = await db.get(Investigation, rep.investigation_id)
        ws = await db.get(Workspace, rep.workspace_id)
        findings = (await db.scalars(select(Finding).where(Finding.investigation_id == inv.id, Finding.status != "dismissed",
                                                           Finding.client_visible.is_(True)))).all()
        roadmap = (await db.scalars(select(RoadmapItem).where(RoadmapItem.investigation_id == inv.id).order_by(RoadmapItem.position))).all()
        comps = (await db.scalars(select(Competitor).where(Competitor.investigation_id == inv.id))).all()
        runs = {r.agent_key: r for r in (await db.scalars(select(AgentRun).where(AgentRun.investigation_id == inv.id))).all()}
        shots = (await db.scalars(select(BrowserArtifact).where(BrowserArtifact.investigation_id == inv.id,
                                                                BrowserArtifact.kind == "screenshot").order_by(BrowserArtifact.created_at))).all()
        vis = None
        if inv.client_id:
            proj = await db.scalar(select(VisibilityProject).where(VisibilityProject.client_id == inv.client_id))
            if proj:
                run = await db.scalar(select(VisibilityRun).where(VisibilityRun.project_id == proj.id, VisibilityRun.status == "completed")
                                      .order_by(VisibilityRun.completed_at.desc()))
                if run:
                    results = (await db.scalars(select(VisibilityResult).where(VisibilityResult.run_id == run.id))).all()
                    vis = {"run": run, "results": results, "project": proj}
    fs = sorted(findings, key=lambda f: (-f.priority_score, SEV_ORDER.get(f.severity, 5)))
    by_cat: dict[str, list] = defaultdict(list)
    for f in fs:
        by_cat[f.category].append(f)
    outputs = {k: (r.output or {}).get("data", {}) for k, r in runs.items()}
    phases = defaultdict(list)
    for item in roadmap:
        phases[item.phase].append(item)
    findex = {f.id: i + 1 for i, f in enumerate(fs)}
    home_shot = next((s for s in shots if "Homepage" in (s.step or "")), shots[0] if shots else None)
    mobile_shot = next((s for s in shots if "Mobile" in (s.step or "")), None)
    return {
        "rep": rep, "inv": inv, "ws": ws, "brand": ws.brand_name or ws.name, "color": ws.brand_color or "#0F766E",
        "logo": _logo_data_uri(ws), "findings": fs, "by_cat": by_cat, "outputs": outputs, "phases": phases,
        "competitors": comps, "runs": runs, "findex": findex, "vis": vis,
        "home_shot": _shot_uri(home_shot.path) if home_shot else None,
        "mobile_shot": _shot_uri(mobile_shot.path) if mobile_shot else None,
        "generated": datetime.now(timezone.utc), "summary": inv.summary or {}, "scores": inv.scores or {},
        "availability": inv.data_availability or {},
        "counts": {s: sum(1 for f in fs if f.severity == s) for s in SEV_ORDER},
        "issues": [f for f in fs if f.kind == "issue"], "opps": [f for f in fs if f.kind == "opportunity"],
        "product": settings.product_name,
    }


async def render_report_pdf(report_id: str) -> dict[str, Any]:
    ctx = await report_context(report_id)
    rep = ctx["rep"]
    doc = env.get_template("report.html").render(**ctx)
    out = settings.reports_dir / f"report-{rep.id}.pdf"
    try:
        info = await _print_pdf(doc, out, f"{ctx['brand']} · {rep.title}",
                                f"{rep.number} · Generated {ctx['generated']:%d %b %Y} · {ctx['ws'].report_footer or ctx['brand']}",
                                ctx["color"])
    except Exception as e:
        async with SessionLocal() as db:
            r = await db.get(Report, report_id)
            r.status, r.error = "failed", str(e)[:500]
            await db.commit()
        raise
    async with SessionLocal() as db:
        r = await db.get(Report, report_id)
        r.status, r.pdf_path, r.pdf_bytes, r.page_count, r.error = "ready", str(out), info["bytes"], info["pages"], None
        await db.commit()
    return info


async def render_proposal_pdf(proposal_id: str) -> dict[str, Any]:
    async with SessionLocal() as db:
        p = await db.get(Proposal, proposal_id)
        ws = await db.get(Workspace, p.workspace_id)
        items = (await db.scalars(select(ProposalItem).where(ProposalItem.proposal_id == p.id).order_by(ProposalItem.position))).all()
        client = await db.get(Client, p.client_id) if p.client_id else None
        inv = await db.get(Investigation, p.investigation_id) if p.investigation_id else None
    totals = proposal_totals(p, items)
    doc = env.get_template("proposal.html").render(
        p=p, ws=ws, items=items, client=client, inv=inv, totals=totals, brand=ws.brand_name or ws.name,
        color=ws.brand_color or "#0F766E", logo=_logo_data_uri(ws), generated=datetime.now(timezone.utc))
    out = settings.reports_dir / f"proposal-{p.id}.pdf"
    info = await _print_pdf(doc, out, f"{ws.brand_name or ws.name} · Proposal {p.number}",
                            f"{p.number} · {ws.proposal_footer or (ws.brand_name or ws.name)}", ws.brand_color or "#0F766E")
    async with SessionLocal() as db:
        pp = await db.get(Proposal, proposal_id)
        pp.pdf_path = str(out)
        await db.commit()
    return info


def proposal_totals(p: Proposal, items: list[ProposalItem]) -> dict[str, float]:
    one_time = sum(float(i.unit_price) * float(i.quantity) for i in items if i.pricing_model != "monthly")
    monthly = sum(float(i.unit_price) * float(i.quantity) for i in items if i.pricing_model == "monthly")
    maintenance = sum(float(i.maintenance_fee or 0) for i in items)
    disc = float(p.discount_pct or 0) / 100
    sub = one_time + monthly
    discount = round(sub * disc, 2)
    taxable = sub - discount
    tax = round(taxable * float(p.tax_rate or 0) / 100, 2)
    return {"one_time": one_time, "monthly": monthly, "maintenance": maintenance, "subtotal": sub, "discount": discount,
            "taxable": taxable, "tax": tax, "total": round(taxable + tax, 2),
            "monthly_after_discount": round(monthly * (1 - disc), 2)}
