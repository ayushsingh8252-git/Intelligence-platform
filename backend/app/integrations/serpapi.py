"""SerpApi: Google results pages as structured data.

Free SerpApi plans have very few searches a month, shared by every workspace on this server, so every call goes
through the same guards, in this order:

1. Redis cache keyed by the normalized request (TTL `serpapi_cache_ttl_s`, 24 h by default). Hits are free.
2. In-flight de-duplication: identical concurrent requests share one HTTP call.
3. Budgets, checked BEFORE the HTTP call: the per-audit cap (by depth), the global daily budget, and the monthly
   reserve read from account.json (free). Counters only grow for live calls; a call that fails releases its slot.
4. Retries with exponential backoff and jitter on 429, 5xx, timeouts and connection errors. A rejected key
   (401/403) is not retried.

The API key is sent as a query parameter (SerpApi's only option). It never reaches stored JSON, usage records,
error messages or logs: results are normalized into `SerpResult` (raw `search_parameters` are dropped) and a filter
on the `httpx` logger redacts `api_key=` from request lines.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.db import SessionLocal, utcnow

log = logging.getLogger("serpapi")

SOURCE = "SerpApi · Google"
SEARCH_URL = "https://serpapi.com/search.json"
ACCOUNT_URL = "https://serpapi.com/account.json"
KEY_PREFIX = "gi:serp"          # Redis namespace (tests swap it for an isolated one)
SNAPSHOT_ORGANIC_LIMIT = 20     # stored snapshots keep the top 20 organic results
ACCOUNT_TTL_S = 300
AUDIT_KEY_TTL_S = 14 * 86400
DAY_KEY_TTL_S = 2 * 86400
NO_RESULTS_MARKERS = ("hasn't returned any results", "has not returned any results", "no results found")


# ------------------------------------------------------------------ errors and context
class SerpError(Exception):
    """Base error. `str(e)` and `e.reason` are user-safe (no secrets)."""

    def __init__(self, reason: str):
        self.reason = _scrub(reason)
        super().__init__(self.reason)


class SerpNotConfigured(SerpError):
    pass


class SerpBudgetExceeded(SerpError):
    pass


class SerpUnavailable(SerpError):
    pass


@dataclass
class SerpContext:
    workspace_id: str | None
    investigation_id: str | None = None
    agent_key: str | None = None
    purpose: str | None = None
    max_calls: int | None = None  # per-investigation cap override (defaults from settings by depth)


# ------------------------------------------------------------------ result model
class OrganicResult(BaseModel):
    position: int
    title: str
    link: str
    domain: str
    displayed_link: str | None = None
    snippet: str | None = None


class LocalResult(BaseModel):
    position: int
    title: str
    address: str | None = None
    rating: float | None = None
    reviews: int | None = None
    type: str | None = None
    website: str | None = None
    phone: str | None = None


class FeaturedSnippet(BaseModel):
    type: str
    title: str | None = None
    link: str | None = None
    domain: str | None = None
    snippet: str | None = None


class PeopleAlsoAsk(BaseModel):
    question: str
    snippet: str | None = None
    link: str | None = None
    domain: str | None = None


class SerpResult(BaseModel):
    query: str
    engine: str = "google"
    gl: str
    hl: str
    location: str | None = None
    fetched_at: str
    cached: bool = False
    source: str = SOURCE
    snapshot_id: str | None = None
    organic: list[OrganicResult] = Field(default_factory=list)
    local_pack: list[LocalResult] = Field(default_factory=list)
    featured_snippet: FeaturedSnippet | None = None
    people_also_ask: list[PeopleAlsoAsk] = Field(default_factory=list)
    related_searches: list[str] = Field(default_factory=list)
    features: list[str] = Field(default_factory=list)
    total_results: int | None = None


# ------------------------------------------------------------------ helpers
def serp_enabled() -> bool:
    return bool(settings.serpapi_enabled and (settings.serpapi_api_key or "").strip())


def audit_cap(depth: str | None) -> int:
    return {"quick": settings.serpapi_audit_cap_quick, "deep": settings.serpapi_audit_cap_deep}.get(
        (depth or "standard").lower(), settings.serpapi_audit_cap_standard)


def domain_of(url: str | None) -> str:
    """Lowercase host without `www.` (accepts full URLs or bare hosts)."""
    if not url:
        return ""
    u = url.strip()
    if "://" not in u:
        u = "http://" + u.lstrip("/")
    try:
        host = (urlsplit(u).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def normalize_query(q: str) -> str:
    return " ".join((q or "").split())


def _scrub(text: Any) -> str:
    s = str(text)
    key = (settings.serpapi_api_key or "").strip()
    if key and key in s:
        s = s.replace(key, "***")
    return re.sub(r"(api_key=)[^&\s\"']+", r"\1***", s)


def _clean_location(location: str | None) -> str | None:
    loc = " ".join((location or "").split())
    return loc or None


def _cache_key(params: dict[str, Any]) -> str:
    norm = {k: (str(v).lower() if v is not None else None) for k, v in sorted(params.items())}
    digest = hashlib.sha256(json.dumps(norm, sort_keys=True).encode()).hexdigest()
    return f"{KEY_PREFIX}:cache:{digest}"


def _day_key(now: datetime | None = None) -> str:
    return f"{KEY_PREFIX}:day:{(now or datetime.now(timezone.utc)).strftime('%Y%m%d')}"


def _audit_key(investigation_id: str) -> str:
    return f"{KEY_PREFIX}:inv:{investigation_id}"


def _redis():
    from app.core.events import redis_client
    return redis_client()


def _int(v: Any) -> int | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    digits = re.sub(r"[^\d]", "", str(v))
    return int(digits) if digits else None


def _float(v: Any) -> float | None:
    try:
        return float(v) if v is not None and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def _str(v: Any) -> str | None:
    if v is None:
        return None
    s = " ".join(str(v).split())
    return s or None


# ------------------------------------------------------------------ normalization
FEATURE_KEYS = (
    ("answer_box", "answer_box"), ("local_results", "local_pack"), ("local_map", "local_pack"),
    ("related_questions", "people_also_ask"), ("related_searches", "related_searches"),
    ("knowledge_graph", "knowledge_graph"), ("top_stories", "top_stories"), ("inline_videos", "videos"),
    ("videos", "videos"), ("inline_images", "images"), ("images_results", "images"),
    ("shopping_results", "shopping"), ("inline_shopping", "shopping"), ("immersive_products", "shopping"),
    ("ads", "ads"), ("top_ads", "ads"), ("bottom_ads", "ads"), ("ai_overview", "ai_overview"),
    ("discussions_and_forums", "discussions_and_forums"), ("twitter_results", "twitter"),
)


def normalize(data: dict[str, Any], *, query: str, gl: str, hl: str, location: str | None,
              fetched_at: str | None = None) -> SerpResult:
    """Turn a SerpApi Google JSON response into a SerpResult. Raw metadata/parameters are not carried over."""
    organic: list[OrganicResult] = []
    for i, r in enumerate(data.get("organic_results") or []):
        if not isinstance(r, dict) or not r.get("link"):
            continue
        organic.append(OrganicResult(position=_int(r.get("position")) or i + 1, title=_str(r.get("title")) or "",
                                     link=r["link"], domain=domain_of(r["link"]),
                                     displayed_link=_str(r.get("displayed_link")), snippet=_str(r.get("snippet"))))

    places_raw: Any = data.get("local_results")
    if isinstance(places_raw, dict):
        places_raw = places_raw.get("places") or []
    local: list[LocalResult] = []
    for i, p in enumerate(places_raw or []):
        if not isinstance(p, dict) or not p.get("title"):
            continue
        links = p.get("links") if isinstance(p.get("links"), dict) else {}
        local.append(LocalResult(position=_int(p.get("position")) or i + 1, title=_str(p["title"]) or "",
                                 address=_str(p.get("address")), rating=_float(p.get("rating")),
                                 reviews=_int(p.get("reviews")), type=_str(p.get("type")),
                                 website=links.get("website") or p.get("website"), phone=_str(p.get("phone"))))

    featured = None
    ab = data.get("answer_box")
    if isinstance(ab, list):
        ab = ab[0] if ab else None
    if isinstance(ab, dict) and ab:
        snippet = ab.get("snippet") or ab.get("answer") or ab.get("result")
        if not snippet and isinstance(ab.get("list"), list):
            snippet = "; ".join(str(x) for x in ab["list"][:8])
        if not snippet and isinstance(ab.get("snippet_highlighted_words"), list):
            snippet = ", ".join(str(x) for x in ab["snippet_highlighted_words"])
        featured = FeaturedSnippet(type=_str(ab.get("type")) or "answer_box", title=_str(ab.get("title")),
                                   link=ab.get("link"), domain=domain_of(ab.get("link")) or None, snippet=_str(snippet))

    paa: list[PeopleAlsoAsk] = []
    for q in data.get("related_questions") or []:
        if isinstance(q, dict) and q.get("question"):
            snippet = q.get("snippet")
            if not snippet and isinstance(q.get("list"), list):
                snippet = "; ".join(str(x) for x in q["list"][:6])
            paa.append(PeopleAlsoAsk(question=_str(q["question"]) or "", snippet=_str(snippet), link=q.get("link"),
                                     domain=domain_of(q.get("link")) or None))

    related: list[str] = []
    for r in data.get("related_searches") or []:
        text = _str(r.get("query")) if isinstance(r, dict) else _str(r)
        if text and text not in related:
            related.append(text)

    features: list[str] = []
    for raw_key, name in FEATURE_KEYS:
        val = data.get(raw_key)
        if val and name not in features:
            features.append(name)

    info = data.get("search_information") or {}
    return SerpResult(query=query, gl=gl, hl=hl, location=location,
                      fetched_at=fetched_at or utcnow().isoformat(), organic=organic, local_pack=local,
                      featured_snippet=featured, people_also_ask=paa, related_searches=related, features=features,
                      total_results=_int(info.get("total_results")) if isinstance(info, dict) else None)


# ------------------------------------------------------------------ logging hygiene
class _RedactApiKey(logging.Filter):
    """httpx logs every request URL at INFO; SerpApi URLs carry api_key. Redact it wherever it appears."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if record.args and not isinstance(record.args, dict):
                args = record.args if isinstance(record.args, tuple) else (record.args,)
                record.args = tuple(_scrub(a) if ("api_key" in str(a) or _has_key(a)) else a for a in args)
            if isinstance(record.msg, str) and ("api_key" in record.msg or _has_key(record.msg)):
                record.msg = _scrub(record.msg)
        except Exception:  # never break logging
            pass
        return True


def _has_key(v: Any) -> bool:
    key = (settings.serpapi_api_key or "").strip()
    return bool(key) and key in str(v)


def _install_log_filter() -> None:
    for name in ("httpx", "httpcore"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, _RedactApiKey) for f in lg.filters):
            lg.addFilter(_RedactApiKey())


_install_log_filter()


# ------------------------------------------------------------------ HTTP client
_client: httpx.AsyncClient | None = None
_client_loop: asyncio.AbstractEventLoop | None = None
_transport: httpx.AsyncBaseTransport | None = None  # tests inject httpx.MockTransport here
_sleep = asyncio.sleep                               # tests patch this to skip real backoff waits


def _get_client() -> httpx.AsyncClient:
    global _client, _client_loop
    loop = asyncio.get_running_loop()
    if _client is None or _client.is_closed or _client_loop is not loop:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.serpapi_timeout_s, connect=10.0),
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
            headers={"User-Agent": "GrowthIntelligence/1.0", "Accept": "application/json"},
            transport=_transport,
        )
        _client_loop = loop
    return _client


def use_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    """Swap the HTTP transport (tests). Resets the shared client and the account cache."""
    global _transport, _client, _account_cache
    _transport, _client, _account_cache = transport, None, None


def _backoff(attempt: int, retry_after: str | None = None) -> float:
    if retry_after:
        try:
            return min(10.0, max(0.5, float(retry_after)))
        except ValueError:
            pass
    return min(8.0, 1.0 * (2 ** attempt)) + random.uniform(0, 0.5)


def _error_text(r: httpx.Response) -> str:
    try:
        d = r.json()
        if isinstance(d, dict) and d.get("error"):
            return _scrub(d["error"])[:300]
    except ValueError:
        pass
    return f"HTTP {r.status_code}"


async def _http_get(url: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET with retries. Returns parsed JSON; raises SerpError subclasses (messages are scrubbed)."""
    attempts = 1 + max(0, int(settings.serpapi_retries))
    last = "unknown error"
    for attempt in range(attempts):
        retry_after = None
        try:
            r = await _get_client().get(url, params=params)
        except httpx.TimeoutException:
            last = f"SerpApi did not respond within {int(settings.serpapi_timeout_s)} s"
        except httpx.TransportError as e:
            last = f"Could not reach SerpApi ({type(e).__name__})"
        else:
            if r.status_code in (401, 403):
                raise SerpUnavailable("SerpApi rejected the API key")
            if r.status_code == 429:
                msg = _error_text(r)
                if "run out of searches" in msg.lower():
                    raise SerpBudgetExceeded("The SerpApi account has run out of searches for this month")
                last, retry_after = f"SerpApi rate limit reached ({msg})", r.headers.get("retry-after")
            elif r.status_code >= 500:
                last = f"SerpApi server error ({r.status_code})"
            elif r.status_code >= 400:
                raise SerpError(f"SerpApi rejected the request: {_error_text(r)}")
            else:
                try:
                    data = r.json()
                except ValueError:
                    last = "SerpApi returned an unreadable response"
                else:
                    if not isinstance(data, dict):
                        raise SerpUnavailable("SerpApi returned an unexpected response")
                    return data
        if attempt < attempts - 1:
            await _sleep(_backoff(attempt, retry_after))
    raise SerpUnavailable(f"{last} (after {attempts} attempts)")


# ------------------------------------------------------------------ account (free endpoint)
_account_cache: tuple[float, dict[str, Any]] | None = None
ACCOUNT_FIELDS = ("plan_name", "searches_per_month", "plan_searches_left", "extra_credits", "total_searches_left",
                  "this_month_usage", "this_hour_searches", "last_hour_searches", "account_rate_limit_per_hour")


async def serp_account(force: bool = False) -> dict[str, Any]:
    """SerpApi account.json (does not consume searches). Cached 5 minutes. Never includes the key or email."""
    global _account_cache
    if not serp_enabled():
        raise SerpNotConfigured("SerpApi is not configured" if settings.serpapi_enabled else "SerpApi is disabled")
    if not force and _account_cache and time.monotonic() - _account_cache[0] < ACCOUNT_TTL_S:
        return dict(_account_cache[1])
    data = await _http_get(ACCOUNT_URL, {"api_key": settings.serpapi_api_key.strip()})
    if data.get("error"):
        raise SerpUnavailable(f"SerpApi account check failed: {_scrub(data['error'])[:200]}")
    out = {k: data.get(k) for k in ACCOUNT_FIELDS if k in data}
    out["checked_at"] = utcnow().isoformat()
    _account_cache = (time.monotonic(), out)
    return dict(out)


def _account_note_live_call() -> None:
    """Keep the cached account numbers honest between refreshes."""
    if _account_cache:
        acc = _account_cache[1]
        if isinstance(acc.get("total_searches_left"), int):
            acc["total_searches_left"] = max(0, acc["total_searches_left"] - 1)
        if isinstance(acc.get("this_month_usage"), int):
            acc["this_month_usage"] += 1


# ------------------------------------------------------------------ budgets
async def day_usage() -> dict[str, int]:
    """Live searches today (UTC, global) and the daily budget."""
    used = 0
    try:
        used = int(await _redis().get(_day_key()) or 0)
    except Exception as e:
        log.warning("serp day counter unavailable: %s", e)
    return {"used": used, "budget": int(settings.serpapi_daily_budget)}


async def credits_used(investigation_id: str) -> int:
    """Live (non-cached) SerpApi searches made for one audit."""
    try:
        v = await _redis().get(_audit_key(investigation_id))
        if v is not None:
            return int(v)
    except Exception:
        pass
    from sqlalchemy import func, select

    from app.models import UsageRecord
    async with SessionLocal() as db:
        return int(await db.scalar(select(func.count(UsageRecord.id)).where(
            UsageRecord.investigation_id == investigation_id, UsageRecord.provider == "serpapi",
            UsageRecord.status == "ok")) or 0)


async def _audit_scope(ctx: SerpContext | None) -> tuple[str | None, int | None]:
    """(workspace_id, per-audit cap) for this context. Looks up the investigation when needed."""
    if not ctx:
        return None, None
    ws, cap = ctx.workspace_id, ctx.max_calls
    if ctx.investigation_id and (ws is None or cap is None):
        from app.models import Investigation
        try:
            async with SessionLocal() as db:
                inv = await db.get(Investigation, ctx.investigation_id)
            if inv:
                ws = ws or inv.workspace_id
                if cap is None:
                    cap = audit_cap(inv.depth)
        except Exception as e:
            log.warning("serp: investigation lookup failed: %s", e)
    if ctx.investigation_id and cap is None:
        cap = audit_cap("standard")
    return ws, cap


async def _reserve(ctx: SerpContext | None, cap: int | None) -> list[str]:
    """Take one slot from the per-audit cap and the daily budget, atomically. Returns the counter keys to release
    if the call fails. Raises SerpBudgetExceeded (nothing taken) when a limit is reached."""
    try:
        acc = await serp_account()
    except SerpNotConfigured:
        raise
    except SerpError as e:
        if "rejected the API key" in e.reason:
            raise
        acc = None
        log.warning("serp: account check unavailable, relying on local budgets: %s", e.reason)
    left = acc.get("total_searches_left") if acc else None
    if isinstance(left, int) and left <= settings.serpapi_monthly_reserve:
        raise SerpBudgetExceeded(
            f"SerpApi monthly searches are nearly used up ({left} left; {settings.serpapi_monthly_reserve} are kept "
            "in reserve). Live searches resume when the plan renews.")
    r = _redis()
    taken: list[str] = []
    try:
        if ctx and ctx.investigation_id and cap is not None:
            k = _audit_key(ctx.investigation_id)
            n = await r.incr(k)
            taken.append(k)
            if n == 1:
                await r.expire(k, AUDIT_KEY_TTL_S)
            if n > cap:
                raise SerpBudgetExceeded(f"This audit has used its {cap} live SerpApi searches")
        k = _day_key()
        n = await r.incr(k)
        taken.append(k)
        if n == 1:
            await r.expire(k, DAY_KEY_TTL_S)
        if n > settings.serpapi_daily_budget:
            raise SerpBudgetExceeded(
                f"Today's SerpApi budget ({settings.serpapi_daily_budget} live searches) is used up. "
                "It resets at 00:00 UTC; cached results are still available.")
    except SerpBudgetExceeded:
        await _release(taken)
        raise
    except Exception as e:  # Redis down: fail closed, live searches cost real money
        await _release(taken)
        raise SerpUnavailable(f"Search budget tracking is unavailable ({type(e).__name__}); live searches paused")
    return taken


async def _release(keys: list[str]) -> None:
    if not keys:
        return
    try:
        r = _redis()
        for k in keys:
            await r.decr(k)
    except Exception as e:
        log.warning("serp: could not release budget slot: %s", e)


# ------------------------------------------------------------------ persistence
async def _record_usage(ctx: SerpContext | None, ws: str | None, status: str, latency_ms: int,
                        error: str | None = None) -> None:
    from app.models import UsageRecord
    try:
        async with SessionLocal() as db:
            db.add(UsageRecord(workspace_id=ws, investigation_id=ctx.investigation_id if ctx else None,
                               agent_key=ctx.agent_key if ctx else None, kind="api", provider="serpapi",
                               model="google", purpose=((ctx.purpose if ctx else None) or "search")[:200],
                               latency_ms=latency_ms, status=status,
                               error=_scrub(error)[:1000] if error else None, est_cost_usd=0))
            await db.commit()
    except Exception as e:  # usage logging must never break a search
        log.warning("serp usage record failed: %s", e)


def snapshot_dump(res: SerpResult) -> dict[str, Any]:
    d = res.model_dump()
    d["organic"] = d["organic"][:SNAPSHOT_ORGANIC_LIMIT]
    return d


async def _persist_snapshot(ctx: SerpContext | None, ws: str | None, res: SerpResult) -> str | None:
    if not ws:
        return None
    from app.models import SerpSnapshot
    try:
        async with SessionLocal() as db:
            snap = SerpSnapshot(workspace_id=ws, investigation_id=ctx.investigation_id if ctx else None,
                                agent_key=ctx.agent_key if ctx else None, query=res.query[:500], gl=res.gl, hl=res.hl,
                                location=res.location, cached=res.cached, result={})
            res.snapshot_id = snap.id
            snap.result = json.loads(_scrub(json.dumps(snapshot_dump(res))))
            db.add(snap)
            await db.commit()
            return snap.id
    except Exception as e:
        res.snapshot_id = None
        log.warning("serp snapshot not stored: %s", e)
        return None


# ------------------------------------------------------------------ search
_inflight: dict[str, asyncio.Task] = {}


async def _live_search(params: dict[str, Any], cache_key: str, ctx: SerpContext | None, cap: int | None,
                       meta: dict[str, Any]) -> dict[str, Any]:
    """One live call (budget-guarded). Returns the normalized dump (cached=False) and stores it in the cache."""
    taken = await _reserve(ctx, cap)
    try:
        data = await _http_get(SEARCH_URL, {**params, "api_key": settings.serpapi_api_key.strip()})
        err = data.get("error")
        if err and not any(m in str(err).lower() for m in NO_RESULTS_MARKERS):
            raise SerpUnavailable(f"SerpApi error: {_scrub(err)[:200]}")
    except BaseException:
        await _release(taken)
        raise
    _account_note_live_call()
    res = normalize(data, **meta)
    dump = res.model_dump()
    try:
        await _redis().set(cache_key, _scrub(json.dumps(dump)), ex=int(settings.serpapi_cache_ttl_s))
    except Exception as e:
        log.warning("serp cache write failed: %s", e)
    return dump


async def serp_search(query: str, *, location: str | None = None, gl: str | None = None, hl: str | None = None,
                      num: int = 10, ctx: SerpContext | None = None) -> SerpResult:
    """Google results for `query` (see module docstring for caching, budgets and retries)."""
    if not serp_enabled():
        raise SerpNotConfigured("SerpApi is not configured" if settings.serpapi_enabled else "SerpApi is disabled")
    q = normalize_query(query)
    if not q:
        raise SerpError("Empty search query")
    if len(q) > 400:
        raise SerpError("Search query is too long")
    gl = (gl or settings.serpapi_default_country or "in").strip().lower()
    hl = (hl or settings.serpapi_default_language or "en").strip().lower()
    location = _clean_location(location) or _clean_location(settings.serpapi_default_location)
    num = max(1, min(int(num or 10), 100))
    params: dict[str, Any] = {"engine": "google", "q": q, "gl": gl, "hl": hl, "num": num}
    if location:
        params["location"] = location
    cache_key = _cache_key({**params, "q": q.lower()})
    meta = {"query": q, "gl": gl, "hl": hl, "location": location}

    t0 = time.perf_counter()
    ws, cap = await _audit_scope(ctx)

    # 1. cache
    cached_dump = None
    try:
        raw = await _redis().get(cache_key)
        if raw:
            cached_dump = json.loads(raw)
    except Exception as e:
        log.warning("serp cache read failed: %s", e)
    if cached_dump is not None:
        res = SerpResult.model_validate({**cached_dump, "cached": True, "snapshot_id": None})
        await _record_usage(ctx, ws, "cached", int((time.perf_counter() - t0) * 1000))
        await _persist_snapshot(ctx, ws, res)
        return res

    # 2. in-flight de-duplication
    loop = asyncio.get_running_loop()
    task = _inflight.get(cache_key)
    leader = task is None or task.get_loop() is not loop or task.done()
    if leader:
        task = loop.create_task(_live_search(params, cache_key, ctx, cap, meta))
        _inflight[cache_key] = task
        task.add_done_callback(lambda t, k=cache_key: _inflight.pop(k, None) if _inflight.get(k) is t else None)
    try:
        dump = await asyncio.shield(task)
    except SerpBudgetExceeded as e:
        if leader:
            await _record_usage(ctx, ws, "budget", int((time.perf_counter() - t0) * 1000), e.reason)
        raise
    except SerpNotConfigured:
        raise
    except SerpError as e:
        if leader:
            await _record_usage(ctx, ws, "error", int((time.perf_counter() - t0) * 1000), e.reason)
        raise
    except asyncio.CancelledError:
        raise
    except Exception as e:  # unexpected: never leak details that could carry the key
        if leader:
            await _record_usage(ctx, ws, "error", int((time.perf_counter() - t0) * 1000), type(e).__name__)
        log.warning("serp search failed: %s", _scrub(e))
        raise SerpUnavailable(f"SerpApi search failed ({type(e).__name__})") from None

    # followers shared the leader's call: no credit spent on their behalf
    res = SerpResult.model_validate({**dump, "cached": not leader, "snapshot_id": None})
    await _record_usage(ctx, ws, "ok" if leader else "cached", int((time.perf_counter() - t0) * 1000))
    await _persist_snapshot(ctx, ws, res)
    return res
