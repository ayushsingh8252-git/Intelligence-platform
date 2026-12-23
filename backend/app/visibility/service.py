"""AI search visibility measurement.

Only real, logged queries to authorised APIs are reported. Each result stores the prompt, provider, model,
method, timestamp, full response, brand/competitor mentions, position, citations and sentiment.
Providers that do not offer permitted programmatic access (e.g. consumer ChatGPT, Perplexity) are listed as
not connected rather than simulated.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal, utcnow
from app.integrations.grounded_search import resolve_redirect
from app.llm.router import LLMContext, LLMUnavailable, complete, parse_chain, provider_configured, structured
from app.models import VisibilityProject, VisibilityPrompt, VisibilityResult, VisibilityRun


def _models(chain: str, provider: str) -> list[tuple[str, str]]:
    return [(p, m) for p, m in parse_chain(chain) if p == provider]


def provider_catalog() -> list[dict[str, Any]]:
    """Measurement targets. Model names come from configuration chains."""
    return [
        {"key": "gemini_search", "label": "Gemini + Google Search", "method": "Gemini API with Google Search grounding",
         "connected": provider_configured("gemini"), "grounded": True,
         "models": _models(settings.llm_grounded_chain, "gemini")},
        {"key": "gemini", "label": "Gemini (model knowledge)", "method": "Gemini API, no web access",
         "connected": provider_configured("gemini"), "grounded": False,
         "models": _models(settings.llm_smart_chain, "gemini")},
        {"key": "groq_oss", "label": "GPT-OSS via Groq (model knowledge)", "method": "Groq API, open-weight model, no web access",
         "connected": provider_configured("groq"), "grounded": False,
         "models": _models(settings.llm_smart_chain, "groq") + _models(settings.llm_fast_chain, "groq")},
        {"key": "chatgpt", "label": "ChatGPT", "method": "No authorised measurement integration configured",
         "connected": False, "grounded": False, "models": []},
        {"key": "perplexity", "label": "Perplexity", "method": "No authorised measurement integration configured",
         "connected": False, "grounded": False, "models": []},
    ]


class PromptSuggestions(BaseModel):
    prompts: list[str] = Field(description="8-12 realistic questions a potential customer would ask an AI assistant")


async def suggest_prompts(project: VisibilityProject, ctx: LLMContext) -> list[str]:
    comps = ", ".join(c.get("name") or c.get("domain") or "" for c in project.competitors or [])
    out, _ = await structured(
        PromptSuggestions,
        "Generate realistic, unbranded customer prompts for measuring which businesses AI assistants recommend. "
        "Do not include the brand name in the prompts. Mix 'best X in <city>', comparison, and problem-led questions.",
        f"Industry: {project.industry}\nCountry: {project.country}\nCity: {project.city}\nTopics: {', '.join(project.topics or [])}\n"
        f"Known competitors (do not name): {comps}",
        tier="fast", ctx=ctx, purpose="visibility prompt suggestions", max_tokens=1500, wait_budget_s=20)
    return [p.strip() for p in out.prompts if p.strip()][:12]


def _variants(name: str, domain: str | None, aliases: list[str]) -> list[str]:
    vs = {name.strip()} | {a.strip() for a in aliases if a.strip()}
    if domain:
        d = domain.lower().replace("https://", "").replace("http://", "").strip("/")
        d = d[4:] if d.startswith("www.") else d
        vs.add(d)
        vs.add(d.split(".")[0])
    return [v for v in vs if len(v) >= 3]


def _first_index(text: str, variants: list[str]) -> int | None:
    low = text.lower()
    compact = re.sub(r"[\s\-]", "", low)
    best = None
    for v in variants:
        vv = v.lower()
        i = low.find(vv)
        if i < 0:
            j = compact.find(re.sub(r"[\s\-]", "", vv))
            i = int(j * len(low) / max(1, len(compact))) if j >= 0 else -1
        if i >= 0 and (best is None or i < best):
            best = i
    return best


class SentimentBatch(BaseModel):
    class Item(BaseModel):
        index: int
        sentiment: Literal["positive", "neutral", "negative", "mixed"]
    items: list[Item]


async def run_visibility(run_id: str) -> None:
    async with SessionLocal() as db:
        run = await db.get(VisibilityRun, run_id)
        proj = await db.get(VisibilityProject, run.project_id)
        prompts = (await db.scalars(select(VisibilityPrompt).where(VisibilityPrompt.project_id == proj.id,
                                                                   VisibilityPrompt.approved.is_(True),
                                                                   VisibilityPrompt.active.is_(True)))).all()
        run.status, run.started_at = "running", utcnow()
        await db.commit()
        proj_data = {"brand": proj.brand_name, "domain": proj.brand_domain, "aliases": proj.aliases or [],
                     "competitors": proj.competitors or [], "providers": proj.providers or ["gemini_search"],
                     "workspace_id": proj.workspace_id}
        prompt_list = [(p.id, p.text) for p in prompts]
    ctx = LLMContext(workspace_id=proj_data["workspace_id"], agent_key="visibility")
    catalog = {c["key"]: c for c in provider_catalog()}
    brand_v = _variants(proj_data["brand"], proj_data["domain"], proj_data["aliases"])
    comp_v = [(c.get("name") or c.get("domain"), _variants(c.get("name") or "", c.get("domain"), [])) for c in proj_data["competitors"]]
    sem = asyncio.Semaphore(2)
    results: list[dict] = []

    async def one(pid: str, text: str, target: dict) -> None:
        async with sem:
            rec: dict[str, Any] = {"prompt_id": pid, "prompt_text": text, "provider": target["key"], "method": target["method"],
                                   "model": "-", "status": "ok"}
            try:
                res = await complete(
                    "You are a helpful assistant. Answer the user's question naturally and specifically. If you recommend "
                    "businesses, name them.", text, grounded=target["grounded"], models=target["models"], ctx=ctx,
                    purpose=f"visibility:{target['key']}", max_tokens=1500, temperature=0.4)
                rec["model"] = f"{res.provider}:{res.model}"
                rec["response_text"] = res.text
                rec["latency_ms"] = res.latency_ms
                cites = []
                for c in res.citations[:10]:
                    real = await resolve_redirect(c["uri"])
                    cites.append({"url": real, "title": c.get("title")})
                rec["citations"] = cites
                b = _first_index(res.text, brand_v)
                found = [(n, i) for n, vs in comp_v if (i := _first_index(res.text, vs)) is not None]
                rec["brand_mentioned"] = b is not None
                ranked = sorted(([("__brand__", b)] if b is not None else []) + found, key=lambda x: x[1])
                rec["brand_position"] = next((k + 1 for k, (n, _) in enumerate(ranked) if n == "__brand__"), None)
                rec["competitor_mentions"] = [{"name": n, "position": k + 1} for k, (n, _) in enumerate(ranked) if n != "__brand__"]
                rec["brand_cited"] = any(proj_data["domain"] and proj_data["domain"].replace("www.", "") in (c["url"] or "") for c in cites)
                if b is not None:
                    rec["_snippet"] = res.text[max(0, b - 200): b + 300]
            except LLMUnavailable as e:
                rec.update(status="unavailable", error=str(e)[:500])
            except Exception as e:
                rec.update(status="error", error=f"{type(e).__name__}: {str(e)[:300]}")
            results.append(rec)

    targets = [catalog[k] for k in proj_data["providers"] if k in catalog and catalog[k]["connected"]]
    await asyncio.gather(*(one(pid, t, tg) for pid, t in prompt_list for tg in targets))

    # sentiment for responses that mention the brand (one batched call)
    snippets = [r_ for r_ in results if r_.get("_snippet")]
    if snippets:
        try:
            out, _ = await structured(
                SentimentBatch, "Classify the sentiment toward the named brand in each snippet.",
                f"Brand: {proj_data['brand']}\n\n" + "\n\n".join(f"[{i}] {r_['_snippet']}" for i, r_ in enumerate(snippets)),
                tier="fast", ctx=ctx, purpose="visibility sentiment", max_tokens=800)
            for it in out.items:
                if 0 <= it.index < len(snippets):
                    snippets[it.index]["sentiment"] = it.sentiment
        except Exception:
            pass

    ok = [r_ for r_ in results if r_["status"] == "ok"]
    by_provider: dict[str, dict] = {}
    for r_ in ok:
        bp = by_provider.setdefault(r_["provider"], {"responses": 0, "brand_mentions": 0})
        bp["responses"] += 1
        bp["brand_mentions"] += 1 if r_.get("brand_mentioned") else 0
    comp_counts: dict[str, int] = {}
    for r_ in ok:
        for c in r_.get("competitor_mentions", []):
            comp_counts[c["name"]] = comp_counts.get(c["name"], 0) + 1
    domains: dict[str, int] = {}
    for r_ in ok:
        for c in r_.get("citations", []):
            d = re.sub(r"^https?://(www\.)?", "", c["url"] or "").split("/")[0]
            if d:
                domains[d] = domains.get(d, 0) + 1
    summary = {"responses": len(ok), "failed": len(results) - len(ok),
               "brand_mentions": sum(1 for r_ in ok if r_.get("brand_mentioned")),
               "by_provider": by_provider, "competitor_mentions": comp_counts,
               "citation_domains": dict(sorted(domains.items(), key=lambda x: -x[1])[:20]),
               "providers_not_connected": [c["label"] for c in catalog.values() if not c["connected"]]}
    async with SessionLocal() as db:
        for r_ in results:
            db.add(VisibilityResult(run_id=run_id, prompt_id=r_["prompt_id"], prompt_text=r_["prompt_text"], provider=r_["provider"],
                                    model=r_["model"], method=r_["method"], response_text=r_.get("response_text"),
                                    brand_mentioned=r_.get("brand_mentioned", False), brand_position=r_.get("brand_position"),
                                    competitor_mentions=r_.get("competitor_mentions", []), sentiment=r_.get("sentiment"),
                                    citations=r_.get("citations", []), status=r_["status"], error=r_.get("error"),
                                    latency_ms=r_.get("latency_ms", 0)))
        run = await db.get(VisibilityRun, run_id)
        run.status = "completed" if ok else "failed"
        run.error = None if ok else "No provider returned a response (see per-query errors)."
        run.completed_at, run.summary = utcnow(), summary
        await db.commit()
