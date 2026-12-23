"""SerpApi usage and the keyword rank tracker (workspace-scoped).

Positions come only from real Google results fetched through SerpApi. A keyword that is not found in the top 100
is stored as "not in top 100" (position None), never estimated.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from app.api.deps import Ctx, agency_ctx, not_found, row
from app.core.config import settings
from app.core.db import SessionLocal, utcnow
from app.integrations.serpapi import (
    SerpBudgetExceeded,
    SerpContext,
    SerpError,
    SerpNotConfigured,
    SerpResult,
    audit_cap,
    day_usage,
    domain_of,
    serp_account,
    serp_enabled,
    serp_search,
)
from app.models import Client, RankCheck, RankKeyword, UsageRecord

router = APIRouter(tags=["serp"])

RANK_DEPTH = 100                         # results requested per check (one SerpApi credit regardless of depth)
MAX_KEYWORDS_PER_WORKSPACE = 100
RETRY_AFTER_FAILURE = timedelta(hours=6)  # scheduled check failed: try again later, not every tick
_DOMAIN_RE = re.compile(r"^(?=.{3,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$")


# ================================================================== usage
@router.get("/serp/usage")
async def serp_usage(c: Ctx = Depends(agency_ctx)):
    account, account_error = None, None
    if serp_enabled():
        try:
            account = await serp_account()
        except SerpError as e:
            account_error = e.reason
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    base = (UsageRecord.workspace_id == c.ws_id, UsageRecord.provider == "serpapi")
    counts = dict((await c.db.execute(select(UsageRecord.status, func.count()).where(
        *base, UsageRecord.created_at >= month_start).group_by(UsageRecord.status))).all())
    recent = (await c.db.scalars(select(UsageRecord).where(*base).order_by(UsageRecord.created_at.desc()).limit(25))).all()
    return {
        "enabled": bool(settings.serpapi_enabled),
        "configured": bool((settings.serpapi_api_key or "").strip()),
        "account": account,
        "account_error": account_error,
        "today": await day_usage(),
        "month": {"live_calls": counts.get("ok", 0), "cache_hits": counts.get("cached", 0),
                  "errors": counts.get("error", 0), "budget_blocked": counts.get("budget", 0)},
        "per_audit_cap": {d: audit_cap(d) for d in ("quick", "standard", "deep")},
        "monthly_reserve": settings.serpapi_monthly_reserve,
        "cache_ttl_hours": round(settings.serpapi_cache_ttl_s / 3600, 1),
        "recent": [{"created_at": u.created_at.isoformat(), "purpose": u.purpose, "status": u.status,
                    "investigation_id": u.investigation_id, "agent_key": u.agent_key, "error": u.error,
                    "latency_ms": u.latency_ms} for u in recent],
    }


# ================================================================== rank tracker: helpers
def _norm_url(u: str | None) -> str:
    if not u:
        return ""
    s = u.strip()
    if "://" not in s:
        s = "http://" + s
    try:
        p = urlsplit(s)
    except ValueError:
        return ""
    path = (p.path or "/").rstrip("/") or "/"
    return f"{domain_of(s)}{path}" + (f"?{p.query}" if p.query else "")


def find_position(res: SerpResult, domain: str, target_url: str | None = None) -> tuple[int | None, str | None]:
    """First organic result for the tracked page (target_url) or, without one, for the domain or a subdomain."""
    if target_url:
        want = _norm_url(target_url)
        for r in res.organic:
            if _norm_url(r.link) == want:
                return r.position, r.link
        return None, None
    d = domain_of(domain)
    for r in res.organic:
        if r.domain == d or r.domain.endswith("." + d):
            return r.position, r.link
    return None, None


def _change(kw: RankKeyword) -> int | None:
    """Positive = moved up (e.g. 8 -> 5 is +3)."""
    if kw.last_position is None or kw.previous_position is None:
        return None
    return kw.previous_position - kw.last_position


def kw_out(kw: RankKeyword) -> dict:
    d = row(kw)
    d["change"] = _change(kw)
    d["checked_depth"] = RANK_DEPTH
    if kw.last_checked_at is None:
        d["state"] = "not_checked"
    elif kw.last_position is None:
        d["state"] = "not_in_top_100"
    else:
        d["state"] = "ranked"
    return d


def check_out(ch: RankCheck) -> dict:
    d = row(ch)
    d["state"] = "error" if ch.error else ("ranked" if ch.position is not None else "not_in_top_100")
    return d


def _parse_ts(s: str | None) -> datetime:
    try:
        dt = datetime.fromisoformat(s) if s else utcnow()
    except ValueError:
        return utcnow()
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def perform_rank_check(keyword_id: str, *, scheduled: bool = False) -> dict:
    """Check one keyword's position now (one SerpApi search, or a cached result from the last 24 h).

    Scheduled checks record failures as RankCheck rows (error text) and retry later; manual checks raise SerpError
    so the caller can return the reason. Returns {"check", "keyword", "cached", "note"}.
    """
    async with SessionLocal() as db:
        kw = await db.get(RankKeyword, keyword_id)
        if not kw:
            return {"check": None, "keyword": None, "cached": False, "note": "Keyword no longer exists"}
        ctx = SerpContext(workspace_id=kw.workspace_id, agent_key="rank_tracker",
                          purpose="rank check (scheduled)" if scheduled else "rank check")
        await db.commit()  # end the read transaction (no expiry): don't hold a pooled connection during the HTTP call
        try:
            res = await serp_search(kw.keyword, location=kw.location, gl=kw.gl, hl=kw.hl, num=RANK_DEPTH, ctx=ctx)
        except SerpError as e:
            if not scheduled:
                raise
            ch = RankCheck(keyword_id=kw.id, workspace_id=kw.workspace_id, position=None, url=None, checked_at=utcnow(),
                           location=kw.location, gl=kw.gl, hl=kw.hl, error=e.reason)
            db.add(ch)
            kw.next_check_at = utcnow() + RETRY_AFTER_FAILURE
            await db.commit()
            return {"check": check_out(ch), "keyword": kw_out(kw), "cached": False, "note": e.reason}

        fetched = _parse_ts(res.fetched_at)
        now = utcnow()
        if res.cached and kw.last_checked_at and fetched <= kw.last_checked_at + timedelta(seconds=1):
            # Same Google results as the last check (served from cache): don't count it as a new data point.
            last = await db.scalar(select(RankCheck).where(RankCheck.keyword_id == kw.id, RankCheck.error.is_(None))
                                   .order_by(RankCheck.checked_at.desc()).limit(1))
            if scheduled:
                kw.next_check_at = now + timedelta(days=kw.interval_days)
                await db.commit()
            return {"check": check_out(last) if last else None, "keyword": kw_out(kw), "cached": True,
                    "note": f"Google results were already fetched at {fetched.isoformat()} and are cached for "
                            f"{round(settings.serpapi_cache_ttl_s / 3600)} h to save searches; no new data yet."}

        position, url = find_position(res, kw.domain, kw.target_url)
        ch = RankCheck(keyword_id=kw.id, workspace_id=kw.workspace_id, position=position, url=url, checked_at=fetched,
                       location=res.location, gl=res.gl, hl=res.hl, snapshot_id=res.snapshot_id)
        db.add(ch)
        if kw.last_checked_at is not None:
            kw.previous_position = kw.last_position
        kw.last_position, kw.last_url, kw.last_checked_at = position, url, fetched
        kw.next_check_at = now + timedelta(days=kw.interval_days)
        await db.commit()
        return {"check": check_out(ch), "keyword": kw_out(kw), "cached": res.cached,
                "note": "Served from the 24 h results cache (no search used)" if res.cached else None}


# ================================================================== rank tracker: API
class KeywordIn(BaseModel):
    domain: str = Field(min_length=3, max_length=255)
    keyword: str = Field(min_length=1, max_length=300)
    target_url: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=200)
    gl: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    hl: str | None = Field(default=None, pattern=r"^[A-Za-z]{2,3}(-[A-Za-z]{2,4})?$")
    client_id: str | None = Field(default=None, max_length=32)
    interval_days: int = Field(default=7, ge=1, le=90)

    @field_validator("keyword")
    @classmethod
    def _kw(cls, v: str) -> str:
        v = " ".join(v.split()).lower()
        if not v:
            raise ValueError("keyword is empty")
        return v

    @field_validator("location")
    @classmethod
    def _loc(cls, v: str | None) -> str | None:
        v = " ".join((v or "").split())
        return v or None


class KeywordPatch(BaseModel):
    active: bool | None = None
    interval_days: int | None = Field(default=None, ge=1, le=90)
    target_url: str | None = Field(default=None, max_length=1000)


def _valid_domain(raw: str) -> str:
    d = domain_of(raw)
    if not d or not _DOMAIN_RE.match(d):
        raise HTTPException(422, "Enter a valid domain, for example example.com")
    return d


def _valid_target(url: str | None, domain: str) -> str | None:
    if not url or not url.strip():
        return None
    u = url.strip()
    if not re.match(r"^https?://", u, re.I):
        raise HTTPException(422, "target_url must start with http:// or https://")
    host = domain_of(u)
    if host != domain and not host.endswith("." + domain):
        raise HTTPException(422, f"target_url must be a page on {domain}")
    return u


async def _get_kw(c: Ctx, kw_id: str) -> RankKeyword:
    kw = await c.db.scalar(select(RankKeyword).where(RankKeyword.id == kw_id, RankKeyword.workspace_id == c.ws_id))
    if not kw:
        raise not_found("Keyword")
    return kw


def _serp_http_error(e: SerpError) -> HTTPException:
    if isinstance(e, SerpBudgetExceeded):
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, e.reason)
    if isinstance(e, SerpNotConfigured):
        return HTTPException(status.HTTP_409_CONFLICT, f"{e.reason}. Rank checks need a SerpApi key on the server.")
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, e.reason)


@router.get("/rank-tracker/keywords")
async def list_keywords(client_id: str | None = None, domain: str | None = None, c: Ctx = Depends(agency_ctx)):
    stmt = select(RankKeyword).where(RankKeyword.workspace_id == c.ws_id)
    if client_id:
        stmt = stmt.where(RankKeyword.client_id == client_id)
    if domain:
        stmt = stmt.where(RankKeyword.domain == domain_of(domain))
    kws = (await c.db.scalars(stmt.order_by(RankKeyword.domain, RankKeyword.keyword))).all()
    return [kw_out(k) for k in kws]


@router.post("/rank-tracker/keywords")
async def create_keyword(body: KeywordIn, c: Ctx = Depends(agency_ctx)):
    c.require_run()
    domain = _valid_domain(body.domain)
    target = _valid_target(body.target_url, domain)
    if body.client_id:
        cl = await c.db.scalar(select(Client.id).where(Client.id == body.client_id, Client.workspace_id == c.ws_id))
        if not cl:
            raise not_found("Client")
    gl = (body.gl or settings.serpapi_default_country or "in").lower()
    hl = (body.hl or settings.serpapi_default_language or "en").lower()
    location = body.location or (" ".join((settings.serpapi_default_location or "").split()) or None)
    total = await c.db.scalar(select(func.count(RankKeyword.id)).where(RankKeyword.workspace_id == c.ws_id))
    if (total or 0) >= MAX_KEYWORDS_PER_WORKSPACE:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"A workspace can track up to {MAX_KEYWORDS_PER_WORKSPACE} keywords; remove some first")
    loc_match = RankKeyword.location.is_(None) if location is None else RankKeyword.location == location
    dupe = await c.db.scalar(select(RankKeyword.id).where(RankKeyword.workspace_id == c.ws_id, RankKeyword.domain == domain,
                                                          RankKeyword.keyword == body.keyword, RankKeyword.gl == gl, loc_match))
    if dupe:
        raise HTTPException(status.HTTP_409_CONFLICT, "This keyword is already tracked for that domain and location")
    kw = RankKeyword(workspace_id=c.ws_id, client_id=body.client_id, domain=domain, keyword=body.keyword,
                     target_url=target, location=location, gl=gl, hl=hl, active=True, interval_days=body.interval_days,
                     next_check_at=utcnow(), created_by=c.user.id, created_at=utcnow())
    c.db.add(kw)
    await c.audit("rank_keyword.created", "rank_keyword", kw.id, client_id=body.client_id, keyword=kw.keyword, domain=domain)
    await c.db.commit()
    return kw_out(kw)


@router.patch("/rank-tracker/keywords/{kw_id}")
async def update_keyword(kw_id: str, body: KeywordPatch, c: Ctx = Depends(agency_ctx)):
    c.require_run()
    kw = await _get_kw(c, kw_id)
    fields = body.model_dump(exclude_unset=True)
    if "active" in fields and fields["active"] is not None:
        kw.active = fields["active"]
    if "interval_days" in fields and fields["interval_days"] is not None:
        kw.interval_days = fields["interval_days"]
        if kw.last_checked_at:
            kw.next_check_at = kw.last_checked_at + timedelta(days=kw.interval_days)
    if "target_url" in fields:
        kw.target_url = _valid_target(fields["target_url"], kw.domain)
    await c.audit("rank_keyword.updated", "rank_keyword", kw.id, client_id=kw.client_id, **{k: v for k, v in fields.items()})
    await c.db.commit()
    return kw_out(kw)


@router.delete("/rank-tracker/keywords/{kw_id}")
async def delete_keyword(kw_id: str, c: Ctx = Depends(agency_ctx)):
    c.require_run()
    kw = await _get_kw(c, kw_id)
    await c.audit("rank_keyword.deleted", "rank_keyword", kw.id, client_id=kw.client_id, keyword=kw.keyword, domain=kw.domain)
    await c.db.delete(kw)
    await c.db.commit()
    return {"ok": True}


@router.post("/rank-tracker/keywords/{kw_id}/check")
async def check_keyword_now(kw_id: str, c: Ctx = Depends(agency_ctx)):
    c.require_run()
    kw = await _get_kw(c, kw_id)
    try:
        out = await perform_rank_check(kw.id)
    except SerpError as e:
        raise _serp_http_error(e) from None
    await c.audit("rank_keyword.checked", "rank_keyword", kw.id, client_id=kw.client_id, cached=out.get("cached"))
    await c.db.commit()
    return out


@router.get("/rank-tracker/keywords/{kw_id}/history")
async def keyword_history(kw_id: str, limit: int = Query(default=100, ge=1, le=500), c: Ctx = Depends(agency_ctx)):
    kw = await _get_kw(c, kw_id)
    checks = (await c.db.scalars(select(RankCheck).where(RankCheck.keyword_id == kw.id, RankCheck.workspace_id == c.ws_id)
                                 .order_by(RankCheck.checked_at.desc()).limit(limit))).all()
    return [check_out(ch) for ch in checks]
