"""Orchestrator: plans the investigation, runs the dependency graph, validates evidence and coordinates synthesis.

Execution model
---------------
A durable dependency DAG executed with asyncio. Each agent's state lives in `agent_runs` (a checkpoint): when a
job is retried after a worker crash, completed agents are restored from the database instead of re-run. Every
state change, delegation, hand-off, tool call and finding is emitted as a persisted event.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import traceback
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from app.agents import (
    aeo, automation, competitor, content, conversion, crawler_agent, geo, keywords, local, strategist, technical,
)
from app.agents import serp as serp_agent
from app.agents.base import (
    AGENTS, CONTEXT_FREE, DEPENDENCIES, MODULE_AGENT, AgentOutput, AgentReporter, InvestigationInput, SharedState,
    domain_placeholder, short,
)
from app.agents.common import digest_pages
from app.core.db import SessionLocal, utcnow
from app.core.events import EventEmitter
from app.crawler.safe_http import SafeHttpClient, UnsafeURLError, validate_url
from app.crawler.parse import parse_page
from app.llm.router import LLMContext, LLMUnavailable, structured
from app.models import (
    AgentRun, BrowserArtifact, Client, Competitor, Finding, Investigation, InvestigationPage, UsageRecord,
)

log = logging.getLogger("orchestrator")
SPECIALISTS = {"technical": technical, "content": content, "serp": serp_agent, "keywords": keywords, "aeo": aeo, "geo": geo,
               "local": local, "competitor": competitor, "conversion": conversion, "automation": automation}
TASKS = {
    "technical": "Inspect crawlability, indexability, metadata, redirects, links, structured data and performance across the crawled pages.",
    "content": "Assess content depth, search intent and service-page coverage; map offered services to landing pages.",
    "serp": "Search Google for the business's services, brand and places within the audit's search budget; share the results.",
    "keywords": "Discover keywords from the audit's Google results, classify intent and rank content opportunities.",
    "aeo": "Measure question/answer coverage and FAQ structure; draft missing customer questions from on-site facts.",
    "geo": "Assess entity clarity, brand consistency, AI-crawler access and third-party citation footprint.",
    "local": "Check NAP consistency, local markup, map presence, service-area pages and Google's local pack.",
    "competitor": "Find competitors that share the business's Google results, crawl each one and build a comparison matrix.",
    "conversion": "Audit CTAs, enquiry paths, forms and trust signals using the rendered browser session.",
    "automation": "Map observed enquiry-handling gaps to AI automation opportunities.",
}
AGENT_TIMEOUT = 420


class Cancelled(Exception):
    pass


class BusinessContext(BaseModel):
    summary: str = Field(description="2-3 sentences: what the business does, for whom, where — from site evidence only")
    offerings: list[str] = Field(description="Services/products explicitly offered on the site")
    audience: str = Field(description="Who the site addresses, from evidence")
    locations_mentioned: list[str] = Field(default_factory=list)
    discrepancies: list[str] = Field(default_factory=list, description="Where the brief and the site disagree")
    business_name: str | None = Field(None, description="The business's own name exactly as the site presents it")
    city: str | None = Field(None, description="City of the business's main location, only if the site states it")
    country: str | None = Field(None, description="Country of the business, only if the site states or clearly implies it")
    industry: str | None = Field(None, description="Short industry label, e.g. 'Plumbing' or 'Digital marketing agency'")
    language: str | None = Field(None, description="Main language of the site's content, e.g. 'English'")


COUNTRY_CODES = {"in": "India", "us": "United States", "gb": "United Kingdom", "uk": "United Kingdom", "au": "Australia",
                 "ca": "Canada", "ae": "United Arab Emirates", "sg": "Singapore", "nz": "New Zealand", "ie": "Ireland",
                 "za": "South Africa", "de": "Germany", "fr": "France", "es": "Spain", "it": "Italy", "nl": "Netherlands"}
LANG_NAMES = {"en": "English", "hi": "Hindi", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian",
              "pt": "Portuguese", "nl": "Dutch", "ar": "Arabic", "mr": "Marathi", "ta": "Tamil", "te": "Telugu",
              "bn": "Bengali", "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi", "ur": "Urdu"}
ORG_TYPES = {"Organization", "Corporation", "LocalBusiness", "ProfessionalService", "MarketingAgency", "Store",
             "HomeAndConstructionBusiness", "Restaurant", "MedicalBusiness", "LegalService", "FinancialService",
             "AutomotiveBusiness", "Dentist", "Physician", "RealEstateAgent", "TravelAgency", "EducationalOrganization"}


def site_details(s: SharedState) -> dict[str, tuple[str, str]]:
    """Business details stated in the site's own markup: field -> (value, source). Deterministic."""
    from app.agents.local import _addr_str, _find  # noqa: F401  (shared JSON-LD walker)

    html = s.html_pages()
    out: dict[str, tuple[str, str]] = {}
    if not html:
        return out
    nodes: list[dict] = []
    for p in html[:6]:
        _find(p.get("jsonld") or [], ORG_TYPES, nodes)
    for n in nodes:
        name = n.get("name")
        if isinstance(name, str) and 1 < len(name.strip()) <= 120 and "name" not in out:
            out["name"] = (name.strip(), "schema.org Organization name")
        addr = n.get("address")
        addr = addr[0] if isinstance(addr, list) and addr else addr
        if isinstance(addr, dict):
            loc = addr.get("addressLocality")
            ctry = addr.get("addressCountry")
            ctry = ctry.get("name") if isinstance(ctry, dict) else ctry
            if isinstance(loc, str) and loc.strip() and "city" not in out:
                out["city"] = (loc.strip()[:120], "schema.org address")
            if isinstance(ctry, str) and ctry.strip() and "country" not in out:
                c = ctry.strip()
                out["country"] = (COUNTRY_CODES.get(c.lower(), c)[:120], "schema.org address")
    home = html[0]
    og = home.get("open_graph") or {}
    site_name = og.get("og:site_name") or og.get("site_name") if isinstance(og, dict) else None
    if "name" not in out and isinstance(site_name, str) and 1 < len(site_name.strip()) <= 120:
        out["name"] = (site_name.strip(), "og:site_name")
    lang = (home.get("lang") or "").strip().lower()
    if lang and LANG_NAMES.get(lang[:2]):
        out["language"] = (LANG_NAMES[lang[:2]], "html lang attribute")
    if "name" not in out and home.get("title"):
        segs = [x.strip() for x in re.split(r"\s+[|\-–—:·]\s+", home["title"]) if x.strip()]
        label = re.sub(r"[^a-z0-9]", "", domain_placeholder(s.inv.url).split(".")[0])
        pick = next((x for x in segs if label and (label in re.sub(r"[^a-z0-9]", "", x.lower())
                                                    or re.sub(r"[^a-z0-9]", "", x.lower()) in label)), None)
        if pick and len(pick) <= 80:
            out["name"] = (pick, "homepage title")
    return out


def _inv_input(inv: Investigation) -> InvestigationInput:
    return InvestigationInput(
        id=inv.id, workspace_id=inv.workspace_id, client_id=inv.client_id, url=inv.url, business_name=inv.business_name,
        industry=inv.industry, business_type=inv.business_type, country=inv.country, city=inv.city,
        service_areas=inv.service_areas or [], language=inv.language, services=inv.services or [],
        products=inv.products or [], target_audience=inv.target_audience, competitors=inv.competitors or [],
        objective=inv.objective, conversion_goal=inv.conversion_goal, modules=inv.modules or [], depth=inv.depth,
    )


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", (t or "").lower())).strip()


class Orchestrator:
    def __init__(self, investigation_id: str):
        self.inv_id = investigation_id
        self.emitter: EventEmitter | None = None
        self.state: SharedState | None = None
        self._cancel_checked = 0.0
        self._cancel_cached = False
        self.selected: list[str] = []
        self.context_ready = asyncio.Event()

    # ------------------------------------------------------------------ helpers
    async def _set_inv(self, **values: Any) -> None:
        async with SessionLocal() as db:
            await db.execute(update(Investigation).where(Investigation.id == self.inv_id).values(**values, updated_at=utcnow()))
            await db.commit()

    async def _phase(self, status: str, detail: str) -> None:
        await self._set_inv(status=status, phase_detail=detail)
        await self.emitter.emit("investigation.status_changed", "orchestrator", status=status, detail=detail)

    async def cancelled(self) -> bool:
        if time.time() - self._cancel_checked < 2:
            return self._cancel_cached
        self._cancel_checked = time.time()
        async with SessionLocal() as db:
            self._cancel_cached = bool(await db.scalar(select(Investigation.cancel_requested).where(Investigation.id == self.inv_id)))
        return self._cancel_cached

    async def _check_cancel(self) -> None:
        self._cancel_checked = 0
        if await self.cancelled():
            raise Cancelled()

    # ------------------------------------------------------------------ main
    async def run(self) -> str:
        async with SessionLocal() as db:
            inv = await db.get(Investigation, self.inv_id)
            if inv is None:
                return "missing"
            if inv.status in ("completed", "partially_completed", "cancelled"):
                return inv.status
            self.emitter = EventEmitter(inv.id, inv.workspace_id)
            self.state = SharedState(inv=_inv_input(inv))
            runs = {r_.agent_key: r_ for r_ in (await db.scalars(select(AgentRun).where(AgentRun.investigation_id == inv.id))).all()}
            selected = self.selected_agents()
            for key in AGENTS:
                deps = [d for d in DEPENDENCIES.get(key, []) if d == "crawler" or d in selected]
                if key not in runs:
                    db.add(AgentRun(investigation_id=inv.id, agent_key=key, status="idle", depends_on=deps))
            resumed = bool(runs)
            await db.commit()
            if not inv.started_at:
                inv.started_at = utcnow()
                await db.commit()

        orch = AgentReporter("orchestrator", self.emitter, self.state)
        try:
            await self.emitter.emit("investigation.started" if not resumed else "investigation.resumed", "orchestrator",
                                    url=self.state.inv.url, modules=self.state.inv.modules, depth=self.state.inv.depth)
            # 1. validate
            await self._phase("validating", "Validating target URL")
            await orch.status("planning", "Validating the target URL against the network safety policy")
            async with orch.tool("url_validator", self.state.inv.url) as t:
                try:
                    safe = await validate_url(self.state.inv.url)
                    t["summary"] = f"Allowed: {safe}"
                except UnsafeURLError as e:
                    t["summary"] = f"Rejected: {e}"
                    raise
            # 2. plan
            selected = self.selected_agents()
            plan = {"agents": ["crawler", *[k for k in SPECIALISTS if k in selected], "strategist"],
                    "dependencies": {k: [d for d in DEPENDENCIES.get(k, []) if d == "crawler" or d in selected] for k in selected},
                    "depth": self.state.inv.depth}
            await self._set_inv(plan=plan)
            await orch.message("all", f"Investigation plan: crawler → {len(selected)} specialists ({', '.join(AGENTS[k]['name'] for k in selected)}) → validation → Growth Strategist.",
                               kind="plan", data=plan)
            for k in AGENTS:
                if k in ("orchestrator", "crawler", "strategist"):
                    continue
                if k not in selected:
                    await self._agent_status(k, "skipped", "Module not selected for this investigation")
            # 3. crawl
            await self._check_cancel()
            await self._phase("crawling", "Crawling the website and inspecting it in a live browser")
            await self.run_crawler(orch)
            if not self.state.html_pages():
                raise RuntimeError("No HTML pages could be retrieved from the website; nothing to investigate.")
            # 4 + 5. business context and specialists run concurrently: agents that need the context wait for it,
            # the others (CONTEXT_FREE) start straight after the crawl.
            await self._check_cancel()
            await self._phase("investigating", f"{len(selected)} specialist agents investigating")
            done = {k: asyncio.Event() for k in AGENTS}
            done["crawler"].set()
            for k in AGENTS:
                if k not in selected and k not in ("orchestrator", "crawler", "strategist"):
                    done[k].set()
            ctx_task = asyncio.create_task(self._business_context_safe(orch))
            try:
                results = await asyncio.gather(*(self.run_specialist(k, done) for k in SPECIALISTS if k in selected))
                await ctx_task
            finally:
                if not ctx_task.done():
                    ctx_task.cancel()
            failed = [k for k, ok in zip([k for k in SPECIALISTS if k in selected], results) if not ok]
            # 6. validation
            await self._check_cancel()
            await self._phase("synthesising", "Validating evidence and synthesising")
            await self.validate(orch)
            # 7. strategist
            await self.run_strategist()
            # 8. report
            await self._check_cancel()
            await self._phase("generating_report", "Generating the white-label report")
            await self.generate_report(orch)
            # finish
            final_status = "partially_completed" if failed or any(
                (self.state.outputs.get(k) or {}).get("partial") for k in self.state.outputs) else "completed"
            await self.finish(final_status, failed)
            await orch.status("completed", "Investigation complete")
            return final_status
        except Cancelled:
            await self._mark_running_agents("failed", "Cancelled by user")
            await self._set_inv(status="cancelled", phase_detail="Cancelled by user", completed_at=utcnow())
            await self.emitter.emit("investigation.cancelled", "orchestrator")
            await orch.status("failed", "Cancelled by user")
            return "cancelled"
        except UnsafeURLError as e:
            await self._fail(orch, f"URL rejected by safety policy: {e}")
            return "failed"
        except Exception as e:
            log.exception("investigation failed")
            await self._fail(orch, f"{type(e).__name__}: {str(e)[:400]}", tb=traceback.format_exc()[-2000:])
            return "failed"

    def selected_agents(self) -> list[str]:
        mods = self.state.inv.modules or []
        keys = {MODULE_AGENT[m] for m in mods if m in MODULE_AGENT}
        if "automation" in keys:
            keys |= {"conversion", "content"}  # automation depends on these
        if "keywords" in keys:
            keys |= {"serp", "content"}  # keyword research is built on the audit's SERP snapshots
        if "aeo" in keys or "competitor" in keys or "serp" in keys:
            keys.add("content")
        if "geo" in keys:
            keys.add("technical")
        self.selected = [k for k in SPECIALISTS if k in keys]
        return self.selected

    async def _agent_status(self, key: str, status: str, task: str | None = None) -> None:
        async with SessionLocal() as db:
            await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == key)
                             .values(status=status, current_task=task, updated_at=utcnow()))
            await db.commit()
        await self.emitter.emit("agent.status_changed", key, status=status, task=task)

    async def _mark_running_agents(self, status: str, reason: str) -> None:
        async with SessionLocal() as db:
            await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id,
                                                    AgentRun.status.notin_(["completed", "skipped", "failed", "idle"]))
                             .values(status=status, error=reason, updated_at=utcnow()))
            await db.commit()

    async def _fail(self, orch: AgentReporter, error: str, tb: str | None = None) -> None:
        await self._mark_running_agents("failed", error)
        await self._set_inv(status="failed", error=error, phase_detail="Failed", completed_at=utcnow())
        await self.emitter.emit("investigation.failed", "orchestrator", error=error, traceback=tb)
        await orch.status("failed", error[:200])

    async def _load_checkpoint(self, key: str) -> AgentRun | None:
        async with SessionLocal() as db:
            run = await db.scalar(select(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == key))
            if run and run.status == "completed":
                return run
        return None

    async def _complete_run(self, key: str, r: AgentReporter, out: AgentOutput) -> None:
        async with SessionLocal() as db:
            await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == key).values(
                status="completed", completed_at=utcnow(), output=out.model_dump(mode="json"), tools_used=r.tools_used,
                findings_count=r.findings_count, pages_checked=out.pages_checked, warnings=r.warnings,
                current_task=out.summary[:500], error=None, updated_at=utcnow()))
            await db.commit()
        self.state.outputs[key] = out.model_dump(mode="json")
        await self.emitter.emit("agent.completed", key, summary=out.summary, findings=r.findings_count,
                                pages_checked=out.pages_checked, partial=out.partial, tools=r.tools_used)
        await r.status("completed", out.summary)

    # ------------------------------------------------------------------ crawler
    async def run_crawler(self, orch: AgentReporter) -> None:
        s = self.state
        ck = await self._load_checkpoint("crawler")
        if ck:
            async with SessionLocal() as db:
                rows = (await db.scalars(select(InvestigationPage).where(InvestigationPage.investigation_id == self.inv_id))).all()
            s.pages = [crawler_agent.page_from_row(r_) for r_ in rows]
            s.pages.sort(key=lambda p: p.get("depth") or 0)
            data = (ck.output or {}).get("data", {})
            s.crawl = {k: data.get(k) for k in ("final_root_url", "robots", "sitemap", "link_checks", "site_checks", "errors", "discovered_not_crawled")}
            s.browser = data.get("browser") or {}
            s.outputs["crawler"] = ck.output
            await self.emitter.emit("agent.restored", "crawler", reason="checkpoint", pages=len(s.pages))
            return
        r = AgentReporter("crawler", self.emitter, s)
        await self.emitter.emit("agent.assigned", "crawler", by="orchestrator", task="Crawl the site and inspect key pages in a real browser")
        await orch.message("crawler", f"Crawl {s.inv.url} within the {s.inv.depth} depth limits and inspect the key pages in the live browser.", kind="delegation")
        async with SessionLocal() as db:
            await db.execute(delete(InvestigationPage).where(InvestigationPage.investigation_id == self.inv_id))
            await db.execute(delete(BrowserArtifact).where(BrowserArtifact.investigation_id == self.inv_id))
            await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == "crawler")
                             .values(started_at=utcnow(), attempts=AgentRun.attempts + 1))
            await db.commit()
        out = await crawler_agent.run(r, s, self.cancelled)
        await self._set_inv(pages_crawled=len(s.pages))
        await self._complete_run("crawler", r, out)
        await r.message("orchestrator", out.summary, kind="result", data={"pages": len(s.pages), "html_pages": len(s.html_pages())})

    # ------------------------------------------------------------------ business context
    async def _business_context_safe(self, orch: AgentReporter) -> None:
        """Business context never blocks the audit: on any failure, agents continue with the brief."""
        try:
            await self.business_context(orch)
        except Exception as e:  # noqa: BLE001 — degrade, don't fail the investigation
            log.exception("business context failed")
            await orch.warn(f"Business context step failed ({type(e).__name__}); agents continue with the brief only.")
        finally:
            self.context_ready.set()
            await orch.status("communicating", "Delegating tasks to specialists and tracking dependencies")

    async def business_context(self, orch: AgentReporter) -> None:
        s = self.state
        async with SessionLocal() as db:
            inv = await db.get(Investigation, self.inv_id)
            if inv.business_context:
                s.business_context = inv.business_context
                return
        await orch.status("working", "Deriving business context from the homepage and about pages")
        async with orch.tool("llm_business_context", "summarise what the business does from site evidence") as t:
            try:
                bc, res = await structured(
                    BusinessContext,
                    "You are the orchestrator of a website investigation. Summarise the business strictly from the evidence. "
                    "Note discrepancies between the agency's brief and the site.",
                    f"BRIEF: business={s.inv.business_name}"
                    + (" (placeholder from the domain: read the real name from the site)" if self._needs("business_name") else "")
                    + f"; industry={s.inv.industry}; city={s.inv.city}; country={s.inv.country}; services={s.inv.services}\n\n"
                    f"{digest_pages(s, 5, 1200, prefer='about|home|service')}",
                    tier="fast", ctx=LLMContext(s.inv.workspace_id, s.inv.id, "orchestrator"), purpose="business context",
                    max_tokens=2000)
                s.business_context = bc.model_dump() | {"model": f"{res.provider}:{res.model}"}
                t["summary"] = short(bc.summary, 160)
            except LLMUnavailable as e:
                s.business_context = {"summary": None, "offerings": s.inv.services, "note": f"AI unavailable: {str(e)[:120]}"}
                t["summary"] = "LLM unavailable; using the brief as context"
        await self.infer_details(orch)
        await self._set_inv(business_context=s.business_context)
        if s.business_context.get("summary"):
            await orch.message("all", f"Shared business context: {short(s.business_context['summary'], 280)}", kind="context",
                               data={"offerings": s.business_context.get("offerings", [])[:12]})

    def _needs(self, field: str) -> bool:
        """True when the investigation was started without this business detail (one-URL start)."""
        i = self.state.inv
        if field == "business_name":
            return not (i.business_name or "").strip() or i.business_name == domain_placeholder(i.url)
        val = getattr(i, field)
        return not val

    async def infer_details(self, orch: AgentReporter) -> None:
        """Fill business details the brief left out from the site itself (markup first, then the AI context)."""
        s = self.state
        bc = s.business_context or {}
        site = site_details(s)
        found: dict[str, tuple[Any, str]] = {}
        if self._needs("business_name"):
            if "name" in site:
                found["business_name"] = site["name"]
            elif (bc.get("business_name") or "").strip():
                found["business_name"] = (bc["business_name"].strip()[:200], "AI business context")
        for f in ("city", "country"):
            if self._needs(f):
                if f in site:
                    found[f] = site[f]
                elif (bc.get(f) or "").strip():
                    found[f] = (bc[f].strip()[:120], "AI business context")
        if self._needs("industry") and (bc.get("industry") or "").strip():
            found["industry"] = (bc["industry"].strip()[:200], "AI business context")
        if self._needs("language"):
            if "language" in site:
                found["language"] = site["language"]
            elif (bc.get("language") or "").strip():
                found["language"] = (bc["language"].strip()[:40], "AI business context")
        if self._needs("services") and bc.get("offerings"):
            found["services"] = ([str(o)[:200] for o in bc["offerings"] if str(o).strip()][:10], "AI business context (site offerings)")
        found = {k: v for k, v in found.items() if v[0]}
        if not found:
            return
        values = {k: v[0] for k, v in found.items()}
        for k, v in values.items():
            setattr(s.inv, k, v)
        s.business_context = {**bc, "inferred": {k: {"value": v[0], "source": v[1]} for k, v in found.items()}}
        await self._set_inv(**values)
        if "business_name" in values and s.inv.client_id:
            async with SessionLocal() as db:  # an auto-created client still carrying the placeholder takes the real name
                cl = await db.get(Client, s.inv.client_id)
                if cl and cl.workspace_id == s.inv.workspace_id:
                    if cl.name == domain_placeholder(s.inv.url):
                        cl.name = values["business_name"]
                    for f in ("city", "country", "industry"):
                        if f in values and not getattr(cl, f):
                            setattr(cl, f, values[f])
                    await db.commit()
        text = "Inferred business details from the site: " + "; ".join(
            f"{k.replace('_', ' ')} = {', '.join(v) if isinstance(v, list) else v}" for k, v in values.items())
        await self.emitter.emit("investigation.details_inferred", "orchestrator", text="Inferred business details from the site",
                                fields={k: {"value": v[0], "source": v[1]} for k, v in found.items()})
        await orch.message("all", short(text, 400), kind="context", data={"inferred": {k: v[1] for k, v in found.items()}})

    # ------------------------------------------------------------------ specialists
    async def run_specialist(self, key: str, done: dict[str, asyncio.Event]) -> bool:
        s = self.state
        mod = SPECIALISTS[key]
        r = AgentReporter(key, self.emitter, s)
        ck = await self._load_checkpoint(key)
        if ck:
            s.outputs[key] = ck.output
            async with SessionLocal() as db:
                rows = (await db.scalars(select(Finding).where(Finding.investigation_id == self.inv_id, Finding.agent_key == key))).all()
            for f in rows:
                s.findings.append({"id": f.id, "fingerprint": f.fingerprint, "agent_key": key, "category": f.category,
                                   "check_id": f.check_id, "kind": f.kind, "title": f.title, "description": f.description,
                                   "severity": f.severity, "confidence": f.confidence, "affected_url": f.affected_url,
                                   "affected_urls": f.affected_urls, "evidence_type": f.evidence_type, "evidence": f.evidence,
                                   "business_impact": f.business_impact, "recommended_action": f.recommended_action,
                                   "effort": f.effort, "validated": f.validated})
            if key == "serp":
                await serp_agent.restore(s, (ck.output or {}).get("data", {}))
            await self.emitter.emit("agent.restored", key, reason="checkpoint", findings=len(rows))
            done[key].set()
            return True

        # only dependencies that run in this investigation (an unselected module is not a missing input)
        deps = [d for d in DEPENDENCIES.get(key, []) if d in done and (d == "crawler" or d in self.selected)]
        await self.emitter.emit("agent.assigned", key, by="orchestrator", task=TASKS[key])
        await r.status("assigned", TASKS[key])
        await self.emitter.emit("agent.message_sent", "orchestrator", to=key, text=TASKS[key], kind="delegation", refs=[], data={})
        pending = [d for d in deps if not done[d].is_set()]
        if pending:
            await r.status("waiting_for_dependency", "Waiting for " + ", ".join(AGENTS[d]["name"] for d in pending), waiting_on=pending)
            await asyncio.gather(*(done[d].wait() for d in pending))
        if key not in CONTEXT_FREE and not self.context_ready.is_set():
            await r.status("waiting_for_dependency", "Waiting for the Orchestrator's business context", waiting_on=["orchestrator"])
            await self.context_ready.wait()
        for d in deps:
            if d == "crawler":
                continue
            out = s.outputs.get(d)
            if out:
                await self.emitter.emit("agent.message_sent", d, to=key, kind="handoff",
                                        text=f"Handing off structured output: {short(out.get('summary'), 200)}",
                                        refs=[], data={"keys": sorted((out.get("data") or {}).keys())[:12]})
            else:
                await r.warn(f"{AGENTS[d]['name']} produced no output; continuing with partial inputs.")
        await r.status("planning", f"Planning checks with {len(s.html_pages())} crawled pages" + (f" and inputs from {', '.join(AGENTS[d]['name'] for d in deps if d != 'crawler')}" if len(deps) > 1 else ""))
        async with SessionLocal() as db:
            await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == key)
                             .values(started_at=utcnow(), waiting_on=[]))
            await db.commit()
        ok = False
        for attempt in (1, 2):
            async with SessionLocal() as db:
                await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == key)
                                 .values(attempts=attempt))
                await db.commit()
            try:
                await self._check_cancel()
                out = await asyncio.wait_for(mod.run(r, s), timeout=AGENT_TIMEOUT)
                await r.status("validating", f"Self-check: {r.findings_count} findings with evidence")
                await self._complete_run(key, r, out)
                await r.message("orchestrator", out.summary, kind="result",
                                refs=[f["id"] for f in s.findings if f["agent_key"] == key][:12],
                                data={"findings": r.findings_count, "partial": out.partial})
                ok = True
                break
            except Cancelled:
                raise
            except Exception as e:
                err = f"{type(e).__name__}: {str(e)[:300]}" if not isinstance(e, asyncio.TimeoutError) else f"Timed out after {AGENT_TIMEOUT}s"
                log.exception("agent %s failed (attempt %s)", key, attempt)
                if attempt == 1:
                    await self.emitter.emit("agent.retrying", key, attempt=2, error=err)
                    await r.status("retrying", f"Retrying after error: {err[:150]}")
                    await asyncio.sleep(3)
                else:
                    async with SessionLocal() as db:
                        await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == key)
                                         .values(status="failed", error=err, completed_at=utcnow(), tools_used=r.tools_used,
                                                 findings_count=r.findings_count, warnings=r.warnings))
                        await db.commit()
                    await self.emitter.emit("agent.failed", key, error=err, findings_kept=r.findings_count)
                    await r.status("failed", err[:200])
                    await self.emitter.emit("agent.message_sent", key, to="orchestrator", kind="failure",
                                            text=f"Failed after 2 attempts: {err[:200]}. {r.findings_count} findings were saved before failure.",
                                            refs=[], data={})
        done[key].set()
        return ok

    # ------------------------------------------------------------------ validation
    async def validate(self, orch: AgentReporter) -> None:
        s = self.state
        await orch.status("validating", f"Validating evidence for {len(s.findings)} findings")
        await self.emitter.emit("agent.validation_started", "orchestrator", findings=len(s.findings))
        verified = downgraded = dismissed = merged = followups = 0
        to_verify_live: list[dict] = []
        updates: dict[str, dict[str, Any]] = {}
        dismissed_ids: set[str] = set()

        # (a) verbatim-quote verification for AI interpretations
        for f in s.findings:
            if f["evidence_type"] != "ai_interpretation":
                continue
            quote = (f.get("evidence") or {}).get("snippet")
            page = s.page_by_url(f.get("affected_url"))
            if not page:
                to_verify_live.append(f)
                continue
            if quote:
                if _norm(quote)[:120] and _norm(quote)[:120] in _norm(page.get("text") or page.get("main_text") or ""):
                    updates[f["id"]] = {"validated": True, "validation_note": "Quoted evidence verified verbatim in the crawled page text."}
                    verified += 1
                else:
                    updates[f["id"]] = {"validated": False, "confidence": min(f["confidence"], 0.4),
                                        "validation_note": "Quoted text was not found verbatim in the crawled page; treat as interpretation."}
                    downgraded += 1
            else:
                updates[f["id"]] = {"validated": False, "validation_note": "Absence-based interpretation; not verbatim-verifiable. Review before sharing."}

        # (b) follow-up checks: AI findings citing URLs that were not crawled -> ask the crawler to fetch them
        if to_verify_live:
            await orch.message("crawler", f"Requesting verification fetch for {min(5, len(to_verify_live))} URL(s) cited by specialists but not in the crawl.", kind="request")
            await self._agent_status("crawler", "working", "Verification fetch requested by Orchestrator")
            async def verify(http: SafeHttpClient, f: dict) -> tuple[str, bool]:
                url = f.get("affected_url") or ""
                async with orch.tool("verification_fetch", url) as t:
                    try:
                        res = await http.fetch(url)
                        if res.status_code == 200 and "html" in res.content_type:
                            parsed = await asyncio.to_thread(parse_page, res.final_url, res.text, res.headers)
                            quote = (f.get("evidence") or {}).get("snippet")
                            if quote and _norm(quote)[:120] in _norm(parsed["text"]):
                                updates[f["id"]] = {"validated": True, "validation_note": "Verified by follow-up fetch."}
                                t["summary"] = "quote verified"
                                return "verified", True
                            updates[f["id"]] = {"validated": False, "confidence": min(f["confidence"], 0.4),
                                                "validation_note": "Follow-up fetch did not confirm the quoted evidence."}
                            t["summary"] = "not confirmed"
                            return "downgraded", True
                        updates[f["id"]] = {"status": "dismissed", "validation_note": f"Cited URL returned HTTP {res.status_code}; finding dismissed."}
                        dismissed_ids.add(f["id"])
                        t["summary"] = f"HTTP {res.status_code} → dismissed"
                        return "dismissed", True
                    except Exception as e:
                        updates[f["id"]] = {"status": "dismissed", "validation_note": f"Cited URL could not be fetched ({str(e)[:80]}); dismissed."}
                        dismissed_ids.add(f["id"])
                        t["summary"] = "unreachable → dismissed"
                        return "dismissed", False

            async with SafeHttpClient() as http:  # the follow-up fetches are independent: run them together
                outcomes = await asyncio.gather(*(verify(http, f) for f in to_verify_live[:5]))
            followups += sum(1 for _, fetched in outcomes if fetched)
            verified += sum(1 for o, _ in outcomes if o == "verified")
            downgraded += sum(1 for o, _ in outcomes if o == "downgraded")
            await self._agent_status("crawler", "completed", "Verification fetches returned to Orchestrator")
            await self.emitter.emit("agent.message_sent", "crawler", to="orchestrator", kind="result",
                                    text=f"Verification fetches complete for {followups} URL(s).", refs=[], data={})

        # (c) contradiction resolution: AI absence claims vs verified signals
        sigs = [p.get("signals") or {} for p in s.html_pages()]
        facts = {
            r"\bfaq|frequently asked": any(sg.get("question_headings") for sg in sigs) or any("FAQPage" in (p.get("schema_types") or []) for p in s.html_pages()),
            r"testimonial": any((sg.get("trust") or {}).get("testimonials") for sg in sigs),
            r"case stud": any((sg.get("trust") or {}).get("case_studies") for sg in sigs),
            r"whatsapp": any(sg.get("whatsapp_links") for sg in sigs),
            r"contact form|enquiry form|inquiry form": any(sg.get("forms") for sg in sigs),
            r"structured data|schema markup": any(p.get("schema_types") for p in s.html_pages()),
            r"meta description": all(p.get("meta_description") for p in s.html_pages()),
            r"phone number|click.to.call": any(sg.get("tel_links") for sg in sigs),
        }
        for f in s.findings:
            if f["evidence_type"] != "ai_interpretation" or f["id"] in dismissed_ids:
                continue
            title = f["title"].lower()
            page = s.page_by_url(f.get("affected_url"))
            if page and re.search(r"\b(missing|no|lacks?)\b.*\bh1\b", title) and page.get("h1"):
                updates[f["id"]] = {"status": "dismissed",
                                    "validation_note": f"Contradicted by a verified check: the page's HTML contains H1 “{short(page['h1'][0], 80)}”."}
                dismissed_ids.add(f["id"])
                dismissed += 1
                await orch.message(f["agent_key"], f"Resolved contradiction: “{short(f['title'], 90)}” — server HTML has an H1; dismissed.",
                                   kind="resolution", refs=[f["id"]])
                continue
            if not re.search(r"\b(no|missing|lack|lacks|absent|without|not found|does not have)\b", title):
                continue
            for pat, present in facts.items():
                if present and re.search(pat, title):
                    updates[f["id"]] = {"status": "dismissed",
                                        "validation_note": f"Contradicted by a verified check: '{pat.strip(chr(92) + 'b')}' was detected on crawled pages."}
                    dismissed_ids.add(f["id"])
                    dismissed += 1
                    await orch.message(f["agent_key"], f"Resolved contradiction: “{short(f['title'], 90)}” conflicts with a verified crawl signal; dismissed.",
                                       kind="resolution", refs=[f["id"]])
                    break

        # (d) de-duplicate overlapping findings across agents (same URL, overlapping titles)
        live = [f for f in s.findings if f["id"] not in dismissed_ids]
        for i, a in enumerate(live):
            if a["id"] in dismissed_ids:
                continue
            ta = set(_norm(a["title"]).split())
            for b in live[i + 1:]:
                if b["id"] in dismissed_ids or a["agent_key"] == b["agent_key"]:
                    continue
                if (a.get("affected_url") or "").rstrip("/") != (b.get("affected_url") or "").rstrip("/"):
                    continue
                tb = set(_norm(b["title"]).split())
                if ta and tb and len(ta & tb) / len(ta | tb) >= 0.55:
                    keep, drop = (a, b) if a["evidence_type"] != "ai_interpretation" or b["evidence_type"] == "ai_interpretation" else (b, a)
                    updates[drop["id"]] = {"status": "dismissed", "validation_note": f"Merged into overlapping finding {keep['id']}."}
                    updates.setdefault(keep["id"], {})["merged_from"] = [drop["id"]]
                    dismissed_ids.add(drop["id"])
                    merged += 1
                    await orch.message("all", f"Merged overlapping findings from {AGENTS[a['agent_key']]['name']} and {AGENTS[b['agent_key']]['name']}: “{short(keep['title'], 80)}”.",
                                       kind="resolution", refs=[keep["id"], drop["id"]])

        async with SessionLocal() as db:
            for fid, vals in updates.items():
                await db.execute(update(Finding).where(Finding.id == fid).values(**vals))
            await db.commit()
        for f in s.findings:
            if f["id"] in updates:
                f.update({k: v for k, v in updates[f["id"]].items() if k in ("validated", "confidence")})
        s.findings = [f for f in s.findings if f["id"] not in dismissed_ids]
        await self.emitter.emit("agent.validation_completed", "orchestrator", verified=verified, downgraded=downgraded,
                                dismissed=dismissed + len([1 for f in to_verify_live if f["id"] in dismissed_ids]),
                                merged=merged, followups=followups, remaining=len(s.findings))
        await orch.message("strategist", f"Validated findings handed off: {len(s.findings)} remain ({verified} quotes verified, {downgraded} downgraded, {merged} merged, {dismissed} contradictions dismissed).",
                           kind="handoff")

    # ------------------------------------------------------------------ strategist
    async def run_strategist(self) -> None:
        s = self.state
        r = AgentReporter("strategist", self.emitter, s)
        await self.emitter.emit("agent.assigned", "strategist", by="orchestrator", task="Synthesise validated findings into priorities and a 90-day roadmap")
        await r.status("assigned", "Synthesise findings, prioritise and build the roadmap")
        async with SessionLocal() as db:
            await db.execute(update(AgentRun).where(AgentRun.investigation_id == self.inv_id, AgentRun.agent_key == "strategist")
                             .values(started_at=utcnow(), attempts=AgentRun.attempts + 1))
            await db.commit()
        try:
            out = await asyncio.wait_for(strategist.run(r, s), timeout=AGENT_TIMEOUT)
        except Exception as e:
            await self.emitter.emit("agent.retrying", "strategist", attempt=2, error=str(e)[:200])
            out = await strategist.run(r, s)
        await self._complete_run("strategist", r, out)
        d = out.data
        await self._set_inv(summary={k: d.get(k) for k in ("executive_summary", "overall_assessment", "themes", "commercial_opportunities",
                                                         "methodology", "synthesis_model", "top_findings", "severity_counts")},
                            scores={"areas": d["area_scores"], "overall": d["overall_score"], "partial_areas": d.get("partial_areas", [])})

    # ------------------------------------------------------------------ report
    async def generate_report(self, orch: AgentReporter) -> None:
        from app.reports.service import create_report_record, render_report_pdf
        await self.emitter.emit("report.generation_started", "orchestrator")
        try:
            rep_id = await create_report_record(self.inv_id)
            async with orch.tool("pdf_renderer", "white-label investigation report") as t:
                info = await render_report_pdf(rep_id)
                t["summary"] = f"{info.get('pages', '?')} pages, {round((info.get('bytes') or 0) / 1024)} KB"
            await self.emitter.emit("report.completed", "orchestrator", report_id=rep_id, **info)
        except Exception as e:
            log.exception("report failed")
            await self.emitter.emit("report.failed", "orchestrator", error=str(e)[:300])
            await orch.warn(f"Report PDF generation failed: {str(e)[:150]}. It can be regenerated from the Reports page.")

    async def finish(self, status: str, failed: list[str]) -> None:
        s = self.state
        async with SessionLocal() as db:
            usage = (await db.scalars(select(UsageRecord).where(UsageRecord.investigation_id == self.inv_id))).all()
            n_comp = len((await db.scalars(select(Competitor.id).where(Competitor.investigation_id == self.inv_id))).all())
        cost = {"llm_calls": sum(1 for u in usage if u.status == "ok"),
                "llm_failed_calls": sum(1 for u in usage if u.status != "ok"),
                "prompt_tokens": sum(u.prompt_tokens for u in usage), "completion_tokens": sum(u.completion_tokens for u in usage),
                "est_cost_usd": round(sum(u.est_cost_usd for u in usage), 4),
                "models": sorted({f"{u.provider}:{u.model}" for u in usage if u.status == "ok"})}
        await self._set_inv(status=status, completed_at=utcnow(), findings_count=len(s.findings), cost=cost,
                            data_availability=s.availability, phase_detail="Completed" if status == "completed" else
                            f"Completed with partial results ({', '.join(failed) or 'some AI steps unavailable'})")
        await self.emitter.emit("investigation.completed", "orchestrator", status=status, findings=len(s.findings),
                                failed_agents=failed, competitors=n_comp, cost=cost)


async def run_investigation(investigation_id: str) -> str:
    return await Orchestrator(investigation_id).run()
