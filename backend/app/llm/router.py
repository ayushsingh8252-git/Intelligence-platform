"""Provider-agnostic LLM access.

* Model choices live in config as ordered fallback chains ("provider:model,...").
* Structured output: JSON mode + Pydantic validation, with one repair attempt.
* Rate limits (429) put a model into cooldown and fall through to the next model in the chain.
* Every call is recorded in usage_records (tokens, latency, status, estimated cost).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import UsageRecord

log = logging.getLogger("llm")
T = TypeVar("T", bound=BaseModel)

# Estimated list prices, USD per 1M tokens (input, output). Used only for cost estimates; free tiers bill 0.
PRICE_TABLE: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b": (0.15, 0.60),
    "openai/gpt-oss-20b": (0.075, 0.30),
    "qwen/qwen3.8-27b": (0.20, 0.60),
    "gemini-flash-latest": (0.30, 2.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}

_cooldowns: dict[str, float] = {}


class LLMUnavailable(Exception):
    """No configured provider could serve the request."""


@dataclass
class LLMContext:
    workspace_id: str | None = None
    investigation_id: str | None = None
    agent_key: str | None = None


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    citations: list[dict[str, Any]] = field(default_factory=list)
    search_queries: list[str] = field(default_factory=list)


class RateLimited(Exception):
    def __init__(self, retry_after: float = 60.0, msg: str = "rate limited"):
        super().__init__(msg)
        self.retry_after = retry_after


def parse_chain(chain: str) -> list[tuple[str, str]]:
    out = []
    for item in chain.split(","):
        item = item.strip()
        if ":" in item:
            p, m = item.split(":", 1)
            out.append((p.strip(), m.strip()))
    return out


def provider_configured(provider: str) -> bool:
    return bool({"groq": settings.groq_api_key, "gemini": settings.gemini_api_key}.get(provider))


def chain_for(tier: str) -> list[tuple[str, str]]:
    raw = {"fast": settings.llm_fast_chain, "smart": settings.llm_smart_chain,
           "grounded": settings.llm_grounded_chain}[tier]
    return [(p, m) for p, m in parse_chain(raw) if provider_configured(p)]


def _retry_after(resp: httpx.Response) -> float:
    ra = resp.headers.get("retry-after")
    if ra:
        try:
            return min(float(ra), 3600)
        except ValueError:
            pass
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", resp.text)
    if m:
        return min(int(m.group(1) or 0) * 60 + float(m.group(2)), 3600)
    m = re.search(r'"retryDelay":\s*"(\d+)s"', resp.text)
    if m:
        return min(float(m.group(1)), 3600)
    return 60.0


_http: httpx.AsyncClient | None = None


def _client() -> httpx.AsyncClient:
    global _http
    if _http is None:
        _http = httpx.AsyncClient(timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10))
    return _http


async def _groq(model: str, system: str, user: str, json_mode: bool, temperature: float, max_tokens: int) -> LLMResult:
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature,
        "max_completion_tokens": max_tokens,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"
    t = time.perf_counter()
    resp = await _client().post(
        "https://api.groq.com/openai/v1/chat/completions", json=body,
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
    )
    if resp.status_code == 429:
        raise RateLimited(_retry_after(resp), "groq 429")
    if resp.status_code >= 400:
        raise RuntimeError(f"groq {resp.status_code}: {resp.text[:300]}")
    d = resp.json()
    u = d.get("usage") or {}
    return LLMResult(
        text=d["choices"][0]["message"].get("content") or "", provider="groq", model=model,
        prompt_tokens=u.get("prompt_tokens", 0), completion_tokens=u.get("completion_tokens", 0),
        latency_ms=int((time.perf_counter() - t) * 1000),
    )


async def _gemini(model: str, system: str, user: str, json_mode: bool, temperature: float, max_tokens: int,
                  grounded: bool = False) -> LLMResult:
    body: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "systemInstruction": {"parts": [{"text": system}]},
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    if model.startswith("gemini-2.5-flash"):
        body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
    elif model.startswith("gemini-3") or model.endswith("-latest"):
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
    if grounded:
        body["tools"] = [{"google_search": {}}]
    elif json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    t = time.perf_counter()
    resp = await _client().post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        json=body, headers={"x-goog-api-key": settings.gemini_api_key or ""},
    )
    if resp.status_code == 429:
        raise RateLimited(_retry_after(resp), "gemini 429")
    if resp.status_code >= 400:
        raise RuntimeError(f"gemini {resp.status_code}: {resp.text[:300]}")
    d = resp.json()
    cands = d.get("candidates") or []
    if not cands:
        raise RuntimeError(f"gemini returned no candidates: {json.dumps(d.get('promptFeedback', {}))[:200]}")
    c = cands[0]
    parts = (c.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    gm = c.get("groundingMetadata") or {}
    citations = []
    for ch in gm.get("groundingChunks") or []:
        w = ch.get("web") or {}
        if w.get("uri"):
            citations.append({"uri": w.get("uri"), "title": w.get("title")})
    um = d.get("usageMetadata") or {}
    return LLMResult(
        text=text, provider="gemini", model=model,
        prompt_tokens=um.get("promptTokenCount", 0),
        completion_tokens=um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0),
        latency_ms=int((time.perf_counter() - t) * 1000), citations=citations,
        search_queries=gm.get("webSearchQueries") or [],
    )


async def _record(ctx: LLMContext | None, provider: str, model: str, purpose: str, res: LLMResult | None,
                  status: str, error: str | None, latency_ms: int) -> None:
    pin, pout = PRICE_TABLE.get(model, (0.0, 0.0))
    cost = ((res.prompt_tokens * pin + res.completion_tokens * pout) / 1_000_000) if res else 0.0
    try:
        async with SessionLocal() as db:
            db.add(UsageRecord(
                workspace_id=ctx.workspace_id if ctx else None,
                investigation_id=ctx.investigation_id if ctx else None,
                agent_key=ctx.agent_key if ctx else None, kind="llm", provider=provider, model=model,
                purpose=purpose[:200], prompt_tokens=res.prompt_tokens if res else 0,
                completion_tokens=res.completion_tokens if res else 0, latency_ms=latency_ms,
                status=status, error=(error or "")[:1000] or None, est_cost_usd=round(cost, 6),
            ))
            await db.commit()
    except Exception as e:  # usage logging must never break an investigation
        log.warning("usage record failed: %s", e)


_provider_sems: dict[str, asyncio.Semaphore] = {}
PROVIDER_CONCURRENCY = {"groq": 2, "gemini": 3}
TRANSIENT_COOLDOWN = 20.0


def _sem(provider: str) -> asyncio.Semaphore:
    if provider not in _provider_sems:
        _provider_sems[provider] = asyncio.Semaphore(PROVIDER_CONCURRENCY.get(provider, 2))
    return _provider_sems[provider]


async def complete(system: str, user: str, *, tier: str = "fast", json_mode: bool = False, temperature: float = 0.2,
                   max_tokens: int = 4096, ctx: LLMContext | None = None, purpose: str = "",
                   grounded: bool = False, models: list[tuple[str, str]] | None = None,
                   wait_budget_s: float | None = None) -> LLMResult:
    """Try each model in the chain; on rate limits wait out the shortest cooldown within a bounded budget."""
    chain = models if models is not None else chain_for("grounded" if grounded else tier)
    chain = [(p, m) for p, m in chain if provider_configured(p) and not (grounded and p != "gemini")]
    if not chain:
        raise LLMUnavailable("No LLM provider is configured for this task")
    budget = settings.llm_wait_budget_seconds if wait_budget_s is None else wait_budget_s
    deadline = time.time() + budget
    errors: list[str] = []
    while True:
        errors = []
        for provider, model in chain:
            key = f"{provider}:{model}"
            if _cooldowns.get(key, 0) > time.time():
                errors.append(f"{key}: cooling down ({int(_cooldowns[key] - time.time())}s)")
                continue
            t = time.perf_counter()
            try:
                async with _sem(provider):
                    if provider == "groq":
                        res = await asyncio.wait_for(_groq(model, system, user, json_mode, temperature, max_tokens),
                                                     timeout=settings.llm_timeout_seconds + 5)
                    elif provider == "gemini":
                        res = await asyncio.wait_for(
                            _gemini(model, system, user, json_mode, temperature, max_tokens, grounded=grounded),
                            timeout=settings.llm_timeout_seconds + 5)
                    else:
                        continue
                if not res.text.strip():
                    raise RuntimeError("empty completion")
                await _record(ctx, provider, model, purpose, res, "ok", None, res.latency_ms)
                return res
            except RateLimited as e:
                _cooldowns[key] = time.time() + e.retry_after
                errors.append(f"{key}: rate limited ({int(e.retry_after)}s)")
                await _record(ctx, provider, model, purpose, None, "rate_limited", str(e), int((time.perf_counter() - t) * 1000))
            except (asyncio.TimeoutError, httpx.TimeoutException):
                _cooldowns[key] = time.time() + TRANSIENT_COOLDOWN
                errors.append(f"{key}: timeout")
                await _record(ctx, provider, model, purpose, None, "timeout", "timeout", int((time.perf_counter() - t) * 1000))
            except Exception as e:
                msg = str(e)
                if " 503" in msg[:12] or " 500" in msg[:12] or "overloaded" in msg.lower():
                    _cooldowns[key] = time.time() + TRANSIENT_COOLDOWN
                errors.append(f"{key}: {msg[:160]}")
                await _record(ctx, provider, model, purpose, None, "error", msg, int((time.perf_counter() - t) * 1000))
        waits = [(_cooldowns.get(f"{p}:{m}", 0) - time.time()) for p, m in chain]
        soonest = min(waits) if waits else 0
        if soonest <= 0 or time.time() + soonest > deadline:
            break
        log.info("all models for %s cooling down; waiting %.0fs", purpose, soonest)
        await asyncio.sleep(soonest + 0.5)
    raise LLMUnavailable("; ".join(errors) or "no provider available")


def _extract_json(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0] or [0])
        end = max(text.rfind("}"), text.rfind("]"))
        return json.loads(text[start:end + 1])


async def structured(schema: type[T], system: str, user: str, *, tier: str = "fast", ctx: LLMContext | None = None,
                     purpose: str = "", max_tokens: int = 4096, temperature: float = 0.2,
                     wait_budget_s: float | None = None) -> tuple[T, LLMResult]:
    schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
    sys = (system + "\n\nRespond with a single JSON object that validates against this JSON Schema. "
           "Do not wrap it in markdown. Do not add keys that are not in the schema.\nSCHEMA: " + schema_json)
    res = await complete(sys, user, tier=tier, json_mode=True, ctx=ctx, purpose=purpose, max_tokens=max_tokens,
                         temperature=temperature, wait_budget_s=wait_budget_s)
    try:
        return schema.model_validate(_extract_json(res.text)), res
    except (ValidationError, json.JSONDecodeError, ValueError) as e:
        repair = (f"The previous output did not validate: {str(e)[:800]}\n\nPrevious output:\n{res.text[:6000]}\n\n"
                  "Return a corrected JSON object only.")
        res2 = await complete(sys, repair, tier="fast", json_mode=True, ctx=ctx, purpose=purpose + " (repair)",
                              max_tokens=max_tokens, wait_budget_s=wait_budget_s)
        return schema.model_validate(_extract_json(res2.text)), res2


def status_snapshot() -> list[dict[str, Any]]:
    now = time.time()
    out = []
    for tier in ("fast", "smart", "grounded"):
        raw = {"fast": settings.llm_fast_chain, "smart": settings.llm_smart_chain,
               "grounded": settings.llm_grounded_chain}[tier]
        for p, m in parse_chain(raw):
            cd = _cooldowns.get(f"{p}:{m}", 0)
            out.append({"tier": tier, "provider": p, "model": m, "configured": provider_configured(p),
                        "cooldown_seconds": max(0, int(cd - now))})
    return out
