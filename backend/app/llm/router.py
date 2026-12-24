"""Provider-agnostic LLM access.

* Model choices live in config as ordered fallback chains ("provider:model,...").
* Load balancing: every audit agent has a primary provider (``llm_provider_affinity``) so the work is split roughly
  50/50 between Groq and Gemini. For each call the tier chain is reordered so the primary provider's models come
  first; the other provider's models stay behind them as fallbacks. Calls without a known agent alternate
  round-robin. "Merge" agents (``llm_merge_agents``, e.g. the Growth Strategist synthesis) go to whichever provider
  has the lowest recent rate-limit pressure. Grounded (Google Search) calls are Gemini-only.
* Throughput: per-provider concurrency limits and per-model client-side pacing (token bucket from the free-tier RPM
  limits). A call queues briefly for its primary provider, then falls over to the other one. Models in cooldown are
  skipped immediately.
* Rate limits (429) put a model into cooldown (Retry-After honoured; per-day quotas get a long cooldown) and fall
  through to the next model in the chain. Grounding-quota 429s only cool the model for grounded calls.
* Structured output: JSON mode + Pydantic validation, with one repair attempt.
* Every attempt is recorded in usage_records (tokens, latency, status, estimated cost); the purpose field carries the
  routing decision, queue wait and fallback reason, e.g. ``aeo analysis [affinity:groq; queued 1.2s]``.
"""

from __future__ import annotations

import asyncio
import collections
import itertools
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

PROVIDERS = ("groq", "gemini")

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

# Expected LLM requests per audit for each agent: (ordinary calls, grounded calls). Grounded calls always go to
# Gemini, so agents that make them lean on Gemini already; the built-in affinity map below balances the rest.
EXPECTED_LLM_CALLS: dict[str, tuple[float, float]] = {
    "content": (1, 0),      # smart tier, largest prompt (~8K tokens): kept off Groq's small per-minute token budget
    "aeo": (1, 0),
    "conversion": (1, 0),
    "automation": (1, 0),
    "keywords": (1, 0),
    "competitor": (1, 1),   # analysis call + grounded discovery
    "geo": (1, 1),          # analysis call + grounded mentions search
    "serp": (0.5, 0),       # mostly deterministic; may ask an LLM to plan queries
    "technical": (0, 0),
    "local": (0, 0),
}

# Built-in ("auto") affinity: Groq ≈ aeo+conversion+automation+keywords+competitor = 5 calls;
# Gemini ≈ content 1 + geo 2 + competitor-grounded 1 + serp 0.5 = 4.5 calls. Merge agents are routed dynamically.
DEFAULT_AFFINITY: dict[str, str] = {
    "aeo": "groq", "conversion": "groq", "automation": "groq", "keywords": "groq", "competitor": "groq",
    "technical": "groq",
    # the voice assistant waits on a spoken reply: Groq answers its tiny prompts in well under a second
    "assistant": "groq",
    "content": "gemini", "geo": "gemini", "serp": "gemini", "local": "gemini",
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
    route: str = ""                      # e.g. "affinity:groq", "merge:gemini", "round-robin:groq", "explicit"
    queue_wait_ms: int = 0               # time spent waiting for pacing / concurrency before the request was sent
    fallback: list[str] = field(default_factory=list)  # earlier attempts in this call and why they were skipped


class RateLimited(Exception):
    def __init__(self, retry_after: float = 60.0, msg: str = "rate limited", *, daily: bool = False,
                 grounding: bool = False):
        super().__init__(msg)
        self.retry_after = retry_after
        self.daily = daily          # per-day quota: cool down for a long time
        self.grounding = grounding  # Google Search grounding quota: only grounded calls are affected


class RequestTooLarge(Exception):
    """The request can never fit this model's per-minute token budget: skip the model without a cooldown."""


# ---------------------------------------------------------------- config helpers

def parse_chain(chain: str) -> list[tuple[str, str]]:
    out = []
    for item in chain.split(","):
        item = item.strip()
        if ":" in item:
            p, m = item.split(":", 1)
            out.append((p.strip(), m.strip()))
    return out


def _parse_kv(raw: str, sep: str = "=") -> dict[str, str]:
    out: dict[str, str] = {}
    for item in (raw or "").split(","):
        if sep in item:
            k, v = item.rsplit(sep, 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


def provider_configured(provider: str) -> bool:
    return bool({"groq": settings.groq_api_key, "gemini": settings.gemini_api_key}.get(provider))


def chain_for(tier: str) -> list[tuple[str, str]]:
    raw = {"fast": settings.llm_fast_chain, "smart": settings.llm_smart_chain,
           "grounded": settings.llm_grounded_chain}[tier]
    return [(p, m) for p, m in parse_chain(raw) if provider_configured(p)]


def affinity_map() -> dict[str, str]:
    """agent_key -> primary provider. "auto" = built-in balanced map; explicit pairs override it; "off" = none."""
    raw = (settings.llm_provider_affinity or "auto").strip()
    if raw.lower() in ("off", "none", "round-robin"):
        return {}
    out = dict(DEFAULT_AFFINITY)
    if raw.lower() != "auto":
        for agent, provider in _parse_kv(raw, ":").items():
            if agent.lower() == "auto":
                continue
            out[agent] = provider.lower()
    return out


def merge_agents() -> set[str]:
    return {a.strip() for a in (settings.llm_merge_agents or "").split(",") if a.strip()}


def _rpm(provider: str, model: str) -> float:
    limits = _parse_kv(settings.llm_rpm_limits)
    for k in (f"{provider}:{model}", provider):
        if k in limits:
            try:
                return max(0.1, float(limits[k]))
            except ValueError:
                pass
    return 10.0


def _concurrency(provider: str) -> int:
    try:
        return max(1, int(_parse_kv(settings.llm_concurrency).get(provider, 2)))
    except ValueError:
        return 2


def order_chain(chain: list[tuple[str, str]], primary: str) -> list[tuple[str, str]]:
    """Primary provider's models first (in their configured order), everything else after."""
    return [x for x in chain if x[0] == primary] + [x for x in chain if x[0] != primary]


# ---------------------------------------------------------------- pacing, concurrency, stats

class TokenBucket:
    """Client-side pacing. Reservations may drive the balance negative, which queues callers in FIFO order."""

    def __init__(self, rpm: float, burst: int):
        self.rate = rpm / 60.0
        self.capacity = float(max(1, burst))
        self.tokens = self.capacity
        self.last = time.monotonic()

    def _refill(self) -> None:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
        self.last = now

    def wait_time(self) -> float:
        self._refill()
        return 0.0 if self.tokens >= 1 else (1 - self.tokens) / self.rate

    def reserve(self, max_wait: float) -> float | None:
        """Take one request slot. Returns seconds to wait before sending, or None if that exceeds max_wait."""
        w = self.wait_time()
        if w > max_wait + 1e-9:
            return None
        self.tokens -= 1
        return w

    def refund(self) -> None:
        self.tokens = min(self.capacity, self.tokens + 1)


_buckets: dict[str, TokenBucket] = {}
_provider_sems: dict[str, asyncio.Semaphore] = {}
_inflight: collections.Counter[str] = collections.Counter()
_events: collections.deque[tuple[float, str, str, float]] = collections.deque(maxlen=2000)  # (ts, provider, status, queued_s)
_rr = itertools.count()
TRANSIENT_COOLDOWN = 20.0
BUSY_RETRY_S = 1.0


def _bucket(provider: str, model: str) -> TokenBucket:
    key = f"{provider}:{model}"
    if key not in _buckets:
        _buckets[key] = TokenBucket(_rpm(provider, model), settings.llm_pacing_burst)
    return _buckets[key]


def _sem(provider: str) -> asyncio.Semaphore:
    if provider not in _provider_sems:
        _provider_sems[provider] = asyncio.Semaphore(_concurrency(provider))
    return _provider_sems[provider]


def _reset_state() -> None:
    """Forget cooldowns, pacing, concurrency and stats (tests)."""
    global _rr
    _cooldowns.clear()
    _buckets.clear()
    _provider_sems.clear()
    _inflight.clear()
    _events.clear()
    _rr = itertools.count()


def _cooldown_left(key: str, grounded: bool) -> float:
    now = time.time()
    until = _cooldowns.get(key, 0)
    if grounded:
        until = max(until, _cooldowns.get(key + "#grounded", 0))
    return max(0.0, until - now)


def _note(provider: str, status: str, queued: float = 0.0) -> None:
    _events.append((time.time(), provider, status, queued))


def router_stats(chain: list[tuple[str, str]] | None = None) -> dict[str, dict[str, Any]]:
    """Recent per-provider outcomes (window = llm_stats_window_seconds) and a rate-limit pressure score."""
    since = time.time() - settings.llm_stats_window_seconds
    chain = chain if chain is not None else parse_chain(settings.llm_fast_chain) + parse_chain(settings.llm_smart_chain)
    out: dict[str, dict[str, Any]] = {}
    for p in PROVIDERS:
        ev = [e for e in _events if e[1] == p and e[0] >= since]
        cnt = collections.Counter(e[2] for e in ev)
        attempts = len(ev)
        bad = cnt["rate_limited"] + 0.5 * (cnt["error"] + cnt["timeout"])
        models = list(dict.fromkeys(m for pp, m in chain if pp == p))
        cooling = [m for m in models if _cooldown_left(f"{p}:{m}", False) > 0]
        busy = _inflight[p] / _concurrency(p)
        pressure = (bad / attempts if attempts else 0.0) + (2.0 * len(cooling) / len(models) if models else 0.0) + 0.5 * busy
        if not provider_configured(p):
            pressure = float("inf")
        out[p] = {
            "configured": provider_configured(p), "attempts": attempts, "ok": cnt["ok"],
            "rate_limited": cnt["rate_limited"], "errors": cnt["error"] + cnt["too_large"], "timeouts": cnt["timeout"],
            "in_flight": _inflight[p], "concurrency": _concurrency(p), "cooling_models": cooling,
            "avg_queue_wait_ms": int(1000 * sum(e[3] for e in ev) / attempts) if attempts else 0,
            "pressure": round(pressure, 3) if pressure != float("inf") else None,
        }
    return out


def healthiest_provider(providers: list[str], chain: list[tuple[str, str]]) -> str:
    """Lowest recent rate-limit pressure; ties go to the provider with less recent load, then chain order."""
    stats = router_stats(chain)

    def score(i_p: tuple[int, str]) -> tuple[float, int, int]:
        i, p = i_p
        s = stats.get(p) or {}
        pr = s.get("pressure")
        return (float("inf") if pr is None else pr, s.get("attempts", 0) + s.get("in_flight", 0), i)

    return min(enumerate(providers), key=score)[1]


def choose_provider(ctx: LLMContext | None, chain: list[tuple[str, str]]) -> tuple[str, str]:
    """Pick the primary provider for a call: (provider, route label)."""
    providers = list(dict.fromkeys(p for p, _ in chain))
    if len(providers) == 1:
        return providers[0], f"only:{providers[0]}"
    agent = ctx.agent_key if ctx else None
    if agent and agent in merge_agents():
        p = healthiest_provider(providers, chain)
        return p, f"merge:{p}"
    if agent:
        p = affinity_map().get(agent)
        if p in providers:
            return p, f"affinity:{p}"
    p = providers[next(_rr) % len(providers)]
    return p, f"round-robin:{p}"


# ---------------------------------------------------------------- provider calls

def _parse_duration(s: str | None) -> float | None:
    """Groq style durations: "2m59.56s", "24h0m0s", "7.66s", "120ms"."""
    if not s:
        return None
    total, found = 0.0, False
    for num, unit in re.findall(r"([\d.]+)(ms|h|m|s)", s):
        found = True
        total += float(num) * {"ms": 0.001, "h": 3600, "m": 60, "s": 1}[unit]
    return total if found else None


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
    m = re.search(r'"retryDelay":\s*"([\d.]+)s"', resp.text)
    if m:
        return min(float(m.group(1)), 3600)
    return 60.0


def _safe(text: str) -> str:
    """Strip anything secret-ish from provider error text before it is stored."""
    for k in (settings.groq_api_key, settings.gemini_api_key):
        if k:
            text = text.replace(k, "***")
    text = re.sub(r"org_[A-Za-z0-9]+", "org_***", text)
    return re.sub(r"(key=)[A-Za-z0-9_\-]+", r"\1***", text)


def _err_json(resp: httpx.Response) -> dict[str, Any]:
    try:
        d = resp.json()
        return d.get("error") or {} if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _groq_limit_error(resp: httpx.Response) -> Exception:
    msg = _safe(str(_err_json(resp).get("message") or resp.text[:300]))
    if resp.status_code == 413 or ("Requested" in msg and "Used" not in msg and "Limit" in msg):
        return RequestTooLarge(f"groq {resp.status_code} request too large: {msg[:200]}")
    scope = re.search(r"on ([a-z ]+ per (?:minute|day) \(\w+\))", msg)
    return RateLimited(_retry_after(resp), f"groq 429 {scope.group(1) if scope else ''}".strip(),
                       daily="per day" in msg)


_THINK = re.compile(r"^\s*<think>.*?</think>\s*", re.S)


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
    if resp.status_code in (413, 429):
        raise _groq_limit_error(resp)
    if resp.status_code >= 400:
        raise RuntimeError(f"groq {resp.status_code}: {_safe(resp.text[:300])}")
    # Proactive cooldown: the daily request allowance is used up, don't spend a round trip finding out.
    if resp.headers.get("x-ratelimit-remaining-requests") == "0":
        reset = _parse_duration(resp.headers.get("x-ratelimit-reset-requests"))
        if reset:
            _cooldowns[f"groq:{model}"] = time.time() + min(reset, 3600)
    d = resp.json()
    u = d.get("usage") or {}
    text = _THINK.sub("", d["choices"][0]["message"].get("content") or "")
    return LLMResult(
        text=text, provider="groq", model=model,
        prompt_tokens=u.get("prompt_tokens", 0), completion_tokens=u.get("completion_tokens", 0),
        latency_ms=int((time.perf_counter() - t) * 1000),
    )


def _gemini_rate_limited(resp: httpx.Response) -> RateLimited:
    err = _err_json(resp)
    ids: list[str] = []
    for det in err.get("details") or []:
        for v in det.get("violations") or []:
            q = str(v.get("quotaId") or v.get("quotaMetric") or "")
            if q:
                ids.append(q)
    text = " ".join(ids) + " " + str(err.get("message") or "")
    daily = "PerDay" in text or "per day" in text.lower()
    grounding = bool(re.search(r"search|ground", " ".join(ids) or str(err.get("message") or ""), re.I))
    detail = _safe(", ".join(dict.fromkeys(ids)))[:160]
    return RateLimited(_retry_after(resp), f"gemini 429 {detail}".strip(), daily=daily, grounding=grounding)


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
        raise _gemini_rate_limited(resp)
    if resp.status_code >= 400:
        raise RuntimeError(f"gemini {resp.status_code}: {_safe(resp.text[:300])}")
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


def _tag(purpose: str, route: str, queued: float, trail: list[str]) -> str:
    parts = [route]
    if queued >= 0.05:
        parts.append(f"queued {queued:.1f}s")
    if trail:
        parts.append("after " + ", ".join(trail[-3:]))
    return f"{purpose} [{'; '.join(parts)}]"[:200]


# ---------------------------------------------------------------- main entry points

async def complete(system: str, user: str, *, tier: str = "fast", json_mode: bool = False, temperature: float = 0.2,
                   max_tokens: int = 4096, ctx: LLMContext | None = None, purpose: str = "",
                   grounded: bool = False, models: list[tuple[str, str]] | None = None,
                   wait_budget_s: float | None = None) -> LLMResult:
    """Route one completion: primary provider first (queueing briefly), then fallbacks; within a bounded budget
    wait out the shortest cooldown when everything is rate limited."""
    explicit = models is not None
    chain = models if explicit else chain_for("grounded" if grounded else tier)
    chain = [(p, m) for p, m in chain if provider_configured(p) and not (grounded and p != "gemini")]
    if not chain:
        raise LLMUnavailable("No LLM provider is configured for this task")
    if explicit or grounded:
        primary, route = chain[0][0], ("explicit" if explicit else "grounded")
    else:
        primary, route = choose_provider(ctx, chain)
        chain = order_chain(chain, primary)
    budget = settings.llm_wait_budget_seconds if wait_budget_s is None else wait_budget_s
    deadline = time.time() + budget
    queue_wait = max(0.0, settings.llm_queue_wait_seconds)
    errors: dict[str, str] = {}
    trail: list[str] = []
    hard_failed: set[str] = set()   # failed this call with a non-retryable error: don't retry in later rounds
    tried_round: set[str] = set()

    async def attempt(provider: str, model: str, allowed: float) -> LLMResult | None:
        key = f"{provider}:{model}"
        if key in hard_failed or key in tried_round:
            return None
        cd = _cooldown_left(key, grounded)
        if cd > 0:
            errors[key] = f"{key}: cooling down ({int(cd)}s)"
            return None
        if provider not in ("groq", "gemini"):
            errors[key] = f"{key}: unknown provider"
            hard_failed.add(key)
            return None
        bucket = _bucket(provider, model)
        t_q = time.perf_counter()
        w = bucket.reserve(allowed)
        if w is None:
            errors[key] = f"{key}: paced ({bucket.wait_time():.1f}s)"
            return None
        if w > 0:
            await asyncio.sleep(w)
        sem = _sem(provider)
        remaining = max(0.0, allowed - (time.perf_counter() - t_q))
        if sem.locked():
            if remaining <= 0:
                bucket.refund()
                errors[key] = f"{key}: busy ({_inflight[provider]} in flight)"
                return None
            try:
                await asyncio.wait_for(sem.acquire(), timeout=remaining)
            except asyncio.TimeoutError:
                bucket.refund()
                errors[key] = f"{key}: busy ({_inflight[provider]} in flight)"
                return None
        else:
            await sem.acquire()
        tried_round.add(key)
        queued = time.perf_counter() - t_q
        tag = _tag(purpose, route, queued, trail)
        _inflight[provider] += 1
        t = time.perf_counter()
        try:
            if provider == "groq":
                res = await asyncio.wait_for(_groq(model, system, user, json_mode, temperature, max_tokens),
                                             timeout=settings.llm_timeout_seconds + 5)
            else:
                res = await asyncio.wait_for(
                    _gemini(model, system, user, json_mode, temperature, max_tokens, grounded=grounded),
                    timeout=settings.llm_timeout_seconds + 5)
            if not res.text.strip():
                raise RuntimeError("empty completion")
        except RateLimited as e:
            wait = e.retry_after
            if e.daily:
                wait = max(wait, settings.llm_daily_quota_cooldown_seconds)
            ck = key
            if grounded and (e.grounding or str(e).strip() in ("gemini 429", "rate limited")):
                # Search-grounding quota (or an unidentified one): only cool the model for grounded calls, so
                # ordinary analysis calls keep using it. An identified model-wide quota cools it for everyone.
                ck = key + "#grounded"
            _cooldowns[ck] = max(_cooldowns.get(ck, 0), time.time() + wait)
            errors[key] = f"{key}: rate limited ({int(wait)}s{', daily quota' if e.daily else ''})"
            trail.append(f"{key} rate_limited")
            _note(provider, "rate_limited", queued)
            await _record(ctx, provider, model, tag, None, "rate_limited", str(e), int((time.perf_counter() - t) * 1000))
            return None
        except RequestTooLarge as e:
            hard_failed.add(key)
            errors[key] = f"{key}: request too large"
            trail.append(f"{key} too_large")
            _note(provider, "too_large", queued)
            await _record(ctx, provider, model, tag, None, "error", str(e), int((time.perf_counter() - t) * 1000))
            return None
        except (asyncio.TimeoutError, httpx.TimeoutException):
            _cooldowns[key] = time.time() + TRANSIENT_COOLDOWN
            errors[key] = f"{key}: timeout"
            trail.append(f"{key} timeout")
            _note(provider, "timeout", queued)
            await _record(ctx, provider, model, tag, None, "timeout", "timeout", int((time.perf_counter() - t) * 1000))
            return None
        except Exception as e:
            msg = _safe(str(e))
            if " 503" in msg[:12] or " 500" in msg[:12] or "overloaded" in msg.lower():
                _cooldowns[key] = time.time() + TRANSIENT_COOLDOWN
            else:
                hard_failed.add(key)
            errors[key] = f"{key}: {msg[:160]}"
            trail.append(f"{key} error")
            _note(provider, "error", queued)
            await _record(ctx, provider, model, tag, None, "error", msg, int((time.perf_counter() - t) * 1000))
            return None
        finally:
            _inflight[provider] -= 1
            sem.release()
        _note(provider, "ok", queued)
        res.route, res.queue_wait_ms, res.fallback = route, int(queued * 1000), list(trail)
        await _record(ctx, provider, model, tag, res, "ok", None, res.latency_ms)
        return res

    # The leading run of the primary provider's models (for reordered chains: all of them). Explicit chains keep
    # their given order, so only their head is queued for.
    lead = next((i for i, x in enumerate(chain) if x[0] != primary), len(chain))
    primaries, others = chain[:lead], chain[lead:]
    round_no = 0
    while True:
        tried_round.clear()
        if round_no == 0:
            # 1) any primary model that is free right now; 2) queue briefly on the primary model that frees up
            # soonest; 3) only then fall over to the other provider (without queueing).
            for p, m in primaries:
                if (res := await attempt(p, m, 0.0)) is not None:
                    return res
            waitable = [(p, m) for p, m in primaries
                        if f"{p}:{m}" not in hard_failed and f"{p}:{m}" not in tried_round
                        and _cooldown_left(f"{p}:{m}", grounded) <= 0]
            if waitable and queue_wait > 0:
                p, m = min(waitable, key=lambda x: _bucket(*x).wait_time())
                if (res := await attempt(p, m, queue_wait)) is not None:
                    return res
            for p, m in others:
                if (res := await attempt(p, m, 0.0)) is not None:
                    return res
        else:
            allowed = max(0.0, min(queue_wait, deadline - time.time()))
            for p, m in chain:
                if (res := await attempt(p, m, allowed)) is not None:
                    return res
        # Nothing served this round: wait for the soonest model that can become available, within the budget.
        waits = []
        for p, m in chain:
            key = f"{p}:{m}"
            if key in hard_failed:
                continue
            cd = _cooldown_left(key, grounded)
            if cd > 0:
                waits.append(cd)
            elif "paced" in errors.get(key, ""):
                waits.append(_bucket(p, m).wait_time())
            elif "busy" in errors.get(key, ""):
                waits.append(BUSY_RETRY_S)
        if not waits:
            break
        soonest = min(waits)
        if time.time() + soonest > deadline:
            break
        log.info("all models for %s busy or cooling down; waiting %.1fs", purpose, soonest)
        await asyncio.sleep(soonest + (0.5 if soonest >= 1 else 0.05))
        round_no += 1
    raise LLMUnavailable("; ".join(errors.values()) or "no provider available")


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
            key = f"{p}:{m}"
            cd = max(_cooldowns.get(key, 0), _cooldowns.get(key + "#grounded", 0) if tier == "grounded" else 0)
            out.append({"tier": tier, "provider": p, "model": m, "configured": provider_configured(p),
                        "cooldown_seconds": max(0, int(cd - now))})
    return out
