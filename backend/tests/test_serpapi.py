"""SerpApi provider: normalization, defaults, cache, de-duplication, retries, budgets and secret hygiene.

All HTTP is mocked with httpx.MockTransport: these tests never spend SerpApi searches. Redis keys live under a
unique test prefix and are removed afterwards; usage records created here are deleted too.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, or_, select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.events import redis_client
from app.integrations import serpapi
from app.integrations.serpapi import (
    SerpBudgetExceeded,
    SerpContext,
    SerpNotConfigured,
    SerpUnavailable,
    credits_used,
    domain_of,
    normalize,
    serp_account,
    serp_search,
)
from app.models import SerpSnapshot, UsageRecord
from tests.conftest import Agent

FAKE_KEY = "fake-serpapi-key-7f3a9c0d1e2b4a5f"

FIXTURE: dict[str, Any] = {
    "search_metadata": {
        "id": "6767c1d2e3f4a5b6c7d8e9f0", "status": "Success",
        "json_endpoint": "https://serpapi.com/searches/abc/6767c1d2e3f4a5b6c7d8e9f0.json",
        "google_url": "https://www.google.co.in/search?q=digital+marketing+agency+vadodara&gl=in&hl=en",
        "total_time_taken": 1.42,
    },
    "search_parameters": {"engine": "google", "q": "digital marketing agency vadodara", "gl": "in", "hl": "en",
                          "google_domain": "google.co.in", "device": "desktop", "api_key": FAKE_KEY},
    "search_information": {"query_displayed": "digital marketing agency vadodara", "total_results": 1230000,
                           "time_taken_displayed": 0.41, "organic_results_state": "Results for exact spelling"},
    "ads": [{"position": 1, "block_position": "top", "title": "Grow Your Business - Ads Agency",
             "link": "https://ads.example.in/", "displayed_link": "ads.example.in"}],
    "local_map": {"link": "https://www.google.com/maps/...", "gps_coordinates": {"latitude": 22.3, "longitude": 73.18}},
    "local_results": {
        "places": [
            {"position": 1, "title": "Pixel Crew Digital", "place_id": "123", "rating": 4.8, "reviews": 312,
             "reviews_original": "(312)", "type": "Internet marketing service", "address": "Alkapuri, Vadodara",
             "phone": "098765 43210", "links": {"website": "https://pixelcrew.example.in/"}},
            {"position": 2, "title": "Brandverse Media", "rating": 4.6, "reviews": "1,045",
             "type": "Marketing agency", "address": "Fatehgunj, Vadodara"},
            {"position": 3, "title": "Gujarat Growth Labs", "rating": None, "type": "Advertising agency"},
        ],
        "more_locations_link": "https://www.google.com/search?tbm=lcl&q=...",
    },
    "answer_box": {"type": "organic_result", "title": "What does a digital marketing agency do?",
                   "link": "https://www.Example-Guide.com/what-agency-does",
                   "snippet": "A digital marketing agency plans and runs online campaigns ..."},
    "organic_results": [
        {"position": 1, "title": "Top 10 Digital Marketing Agencies in Vadodara (2026)",
         "link": "https://www.clutch.co/in/agencies/digital-marketing/vadodara", "displayed_link": "https://clutch.co › ...",
         "snippet": "Find the best digital marketing companies in Vadodara ..."},
        {"position": 2, "title": "Pixel Crew Digital | SEO & Ads Agency", "link": "https://pixelcrew.example.in/",
         "displayed_link": "pixelcrew.example.in", "snippet": "Vadodara's performance marketing team."},
        {"position": 3, "title": "Brandverse Media - Digital Marketing", "link": "https://blog.brandverse.example.com/services",
         "snippet": None},
        {"position": 4, "title": "No link result"},
        {"position": 5, "title": "Justdial listing", "link": "https://www.justdial.com/Vadodara/Digital-Marketing",
         "displayed_link": "www.justdial.com"},
    ],
    "related_questions": [
        {"question": "How much does a digital marketing agency charge in India?",
         "snippet": "Most agencies charge between ...", "link": "https://www.pricing-blog.example.org/agency-fees"},
        {"question": "Which is the best digital marketing course in Vadodara?", "list": ["Course A", "Course B"],
         "link": "https://courses.example.com/vadodara"},
    ],
    "related_searches": [
        {"query": "digital marketing agency vadodara price", "link": "https://www.google.com/search?q=..."},
        {"query": "best seo company in vadodara"},
        {"query": "best seo company in vadodara"},
    ],
    "knowledge_graph": {"title": "Digital marketing"},
    "inline_videos": [{"title": "How to choose an agency"}],
    "pagination": {"next": "https://www.google.com/search?...start=10"},
}

ACCOUNT = {"account_id": "acc_1", "api_key": FAKE_KEY, "account_email": "someone@example.com",
           "plan_name": "Free Plan", "searches_per_month": 250, "plan_searches_left": 200, "extra_credits": 0,
           "total_searches_left": 200, "this_month_usage": 50, "account_rate_limit_per_hour": 50}


def serp_json(domains: list[str], query: str = "q") -> dict[str, Any]:
    """A plain results page whose organic results are on the given domains, in order."""
    return {"search_metadata": {"status": "Success"}, "search_parameters": {"q": query, "api_key": FAKE_KEY},
            "search_information": {"total_results": 1000},
            "organic_results": [{"position": i + 1, "title": f"Result {i + 1}", "link": f"https://{d}/page-{i + 1}",
                                 "snippet": "..."} for i, d in enumerate(domains)]}


class MockSerp:
    """Programmable SerpApi. `queue` holds responses for search.json: dicts (200 JSON), httpx.Response,
    exceptions, or callables(request). When empty, `default` (the FIXTURE) is returned."""

    def __init__(self) -> None:
        self.queue: list[Any] = []
        self.default: Any = FIXTURE
        self.searches: list[httpx.Request] = []
        self.account_calls = 0
        self.account_left = 200
        self.delay = 0.0

    async def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/account.json"):
            self.account_calls += 1
            return httpx.Response(200, json={**ACCOUNT, "total_searches_left": self.account_left})
        self.searches.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        item = self.queue.pop(0) if self.queue else self.default
        if callable(item) and not isinstance(item, (dict, httpx.Response)):
            item = item(request)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, httpx.Response):
            return item
        return httpx.Response(200, json=copy.deepcopy(item))

    def params(self, i: int = -1) -> dict[str, str]:
        return dict(self.searches[i].url.params)


@pytest.fixture
async def serp_mock(monkeypatch):
    prefix = f"gi:serptest:{uuid.uuid4().hex[:12]}"
    monkeypatch.setattr(serpapi, "KEY_PREFIX", prefix)
    monkeypatch.setattr(settings, "serpapi_api_key", FAKE_KEY)
    monkeypatch.setattr(settings, "serpapi_enabled", True)
    monkeypatch.setattr(settings, "serpapi_default_location", None)
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    monkeypatch.setattr(serpapi, "_sleep", fake_sleep)
    mock = MockSerp()
    mock.sleeps = sleeps
    mock.prefix = prefix
    serpapi.use_transport(httpx.MockTransport(mock.handler))
    serpapi._inflight.clear()
    yield mock
    serpapi.use_transport(None)
    serpapi._inflight.clear()
    r = redis_client()
    keys = [k async for k in r.scan_iter(match=f"{prefix}:*")]
    if keys:
        await r.delete(*keys)
    async with SessionLocal() as db:
        await db.execute(delete(UsageRecord).where(UsageRecord.provider == "serpapi", UsageRecord.purpose.like("pytest%")))
        await db.commit()


async def day_count(mock: MockSerp) -> int:
    return int(await redis_client().get(serpapi._day_key()) or 0)


def pctx(**kw) -> SerpContext:
    return SerpContext(workspace_id=kw.pop("workspace_id", None), purpose=kw.pop("purpose", "pytest serp"), **kw)


# ------------------------------------------------------------------ normalization
def test_domain_of():
    assert domain_of("https://WWW.Example.co.in/path?q=1") == "example.co.in"
    assert domain_of("blog.example.com") == "blog.example.com"
    assert domain_of("www.example.com/") == "example.com"
    assert domain_of(None) == "" and domain_of("") == ""


def test_normalize_realistic_fixture():
    res = normalize(FIXTURE, query="digital marketing agency vadodara", gl="in", hl="en", location=None)
    d = res.model_dump()
    assert d["source"] == "SerpApi · Google" and d["engine"] == "google" and d["cached"] is False
    # organic: link-less result dropped, domains lowercased without www
    assert [o["position"] for o in d["organic"]] == [1, 2, 3, 5]
    assert [o["domain"] for o in d["organic"]] == ["clutch.co", "pixelcrew.example.in", "blog.brandverse.example.com", "justdial.com"]
    assert d["organic"][0]["displayed_link"].startswith("https://clutch.co")
    # local pack (dict form with places)
    lp = d["local_pack"]
    assert [p["title"] for p in lp] == ["Pixel Crew Digital", "Brandverse Media", "Gujarat Growth Labs"]
    assert lp[0]["rating"] == 4.8 and lp[0]["reviews"] == 312 and lp[0]["website"] == "https://pixelcrew.example.in/"
    assert lp[0]["phone"] == "098765 43210" and lp[0]["type"] == "Internet marketing service"
    assert lp[1]["reviews"] == 1045 and lp[1]["website"] is None
    assert lp[2]["rating"] is None and lp[2]["reviews"] is None
    # featured snippet from answer_box
    fs = d["featured_snippet"]
    assert fs["type"] == "organic_result" and fs["domain"] == "example-guide.com" and fs["snippet"].startswith("A digital")
    # people also ask
    assert [q["question"] for q in d["people_also_ask"]][0].startswith("How much")
    assert d["people_also_ask"][0]["domain"] == "pricing-blog.example.org"
    assert d["people_also_ask"][1]["snippet"] == "Course A; Course B"
    # related searches de-duplicated
    assert d["related_searches"] == ["digital marketing agency vadodara price", "best seo company in vadodara"]
    for f in ("answer_box", "local_pack", "people_also_ask", "related_searches", "knowledge_graph", "videos", "ads"):
        assert f in d["features"], f
    assert "shopping" not in d["features"]
    assert d["total_results"] == 1230000
    # nothing from the raw metadata/parameters is carried over
    blob = json.dumps(d)
    assert FAKE_KEY not in blob and "search_parameters" not in blob and "json_endpoint" not in blob


def test_normalize_list_local_results_and_empty():
    d = normalize({"local_results": [{"title": "A", "rating": "4.1", "reviews": 9}]}, query="x", gl="in", hl="en",
                  location="Vadodara, Gujarat, India").model_dump()
    assert d["local_pack"][0] == {"position": 1, "title": "A", "address": None, "rating": 4.1, "reviews": 9,
                                  "type": None, "website": None, "phone": None}
    assert d["organic"] == [] and d["featured_snippet"] is None and d["total_results"] is None
    assert d["location"] == "Vadodara, Gujarat, India"


# ------------------------------------------------------------------ request shape and cache
async def test_india_defaults_and_query_normalization(serp_mock):
    res = await serp_search("  Digital   Marketing  Agency ", ctx=pctx())
    p = serp_mock.params()
    assert p["engine"] == "google" and p["gl"] == "in" and p["hl"] == "en" and p["num"] == "10"
    assert p["q"] == "Digital Marketing Agency" and "location" not in p
    assert p["api_key"] == FAKE_KEY  # sent to SerpApi, nowhere else
    assert res.gl == "in" and res.hl == "en" and res.cached is False and res.query == "Digital Marketing Agency"

    await serp_search("seo", location="Vadodara, Gujarat, India", gl="US", hl="hi", num=500, ctx=pctx())
    p = serp_mock.params()
    assert p["gl"] == "us" and p["hl"] == "hi" and p["location"] == "Vadodara, Gujarat, India" and p["num"] == "100"


async def test_cache_miss_then_hit_is_free(serp_mock):
    a = await serp_search("digital marketing agency", ctx=pctx())
    assert a.cached is False and len(serp_mock.searches) == 1 and await day_count(serp_mock) == 1
    # same query, different case and spacing: served from cache
    b = await serp_search("Digital  marketing AGENCY", ctx=pctx())
    assert b.cached is True and len(serp_mock.searches) == 1
    assert await day_count(serp_mock) == 1  # cache hits use no budget
    assert b.fetched_at == a.fetched_at and [o.link for o in b.organic] == [o.link for o in a.organic]
    # a different gl is a different search
    await serp_search("digital marketing agency", gl="us", ctx=pctx())
    assert len(serp_mock.searches) == 2


async def test_concurrent_identical_requests_share_one_call(serp_mock):
    serp_mock.delay = 0.1
    results = await asyncio.gather(*[serp_search("plumber near me", ctx=pctx()) for _ in range(5)])
    assert len(serp_mock.searches) == 1
    assert sorted(r.cached for r in results) == [False, True, True, True, True]
    assert await day_count(serp_mock) == 1
    assert all(len(r.organic) == 4 for r in results)


# ------------------------------------------------------------------ retries and errors
async def test_429_then_success_retries_with_backoff(serp_mock):
    serp_mock.queue = [httpx.Response(429, json={"error": "Too many requests"}), FIXTURE]
    res = await serp_search("seo agency", ctx=pctx())
    assert len(serp_mock.searches) == 2 and len(serp_mock.sleeps) == 1 and serp_mock.sleeps[0] >= 1.0
    assert res.organic and await day_count(serp_mock) == 1


async def test_5xx_retried(serp_mock):
    serp_mock.queue = [httpx.Response(503), httpx.Response(502), FIXTURE]
    res = await serp_search("seo agency 5xx", ctx=pctx())
    assert res.organic and len(serp_mock.searches) == 3
    assert serp_mock.sleeps[1] > serp_mock.sleeps[0]  # exponential


async def test_timeout_after_retries_raises_unavailable_and_releases_budget(serp_mock):
    serp_mock.queue = [httpx.ReadTimeout("slow"), httpx.ReadTimeout("slow"), httpx.ConnectError("down")]
    with pytest.raises(SerpUnavailable) as ei:
        await serp_search("timeout query", ctx=pctx())
    assert "after 3 attempts" in str(ei.value)
    assert len(serp_mock.searches) == 3 and len(serp_mock.sleeps) == 2
    assert await day_count(serp_mock) == 0  # failed call released its slot


async def test_invalid_key_is_not_retried(serp_mock):
    serp_mock.queue = [httpx.Response(401, json={"error": f"Invalid API key. Your key {FAKE_KEY} is wrong"})]
    with pytest.raises(SerpUnavailable) as ei:
        await serp_search("bad key", ctx=pctx())
    assert str(ei.value) == "SerpApi rejected the API key"
    assert len(serp_mock.searches) == 1 and serp_mock.sleeps == []


async def test_no_results_is_empty_not_error(serp_mock):
    serp_mock.queue = [{"search_metadata": {"status": "Success"},
                        "error": "Google hasn't returned any results for this query."}]
    res = await serp_search("zzqqxx nothing", ctx=pctx())
    assert res.organic == [] and res.local_pack == [] and res.cached is False


async def test_other_json_error_raises(serp_mock):
    serp_mock.queue = [{"error": "Unsupported `xyz` location."}]
    with pytest.raises(SerpUnavailable):
        await serp_search("bad location", ctx=pctx())
    assert await day_count(serp_mock) == 0


async def test_out_of_searches_429_is_budget_error_without_retry(serp_mock):
    serp_mock.queue = [httpx.Response(429, json={"error": "Your account has run out of searches."})]
    with pytest.raises(SerpBudgetExceeded):
        await serp_search("out of searches", ctx=pctx())
    assert len(serp_mock.searches) == 1


async def test_not_configured(serp_mock, monkeypatch):
    monkeypatch.setattr(settings, "serpapi_api_key", None)
    assert serpapi.serp_enabled() is False
    with pytest.raises(SerpNotConfigured):
        await serp_search("anything", ctx=pctx())
    monkeypatch.setattr(settings, "serpapi_api_key", FAKE_KEY)
    monkeypatch.setattr(settings, "serpapi_enabled", False)
    with pytest.raises(SerpNotConfigured):
        await serp_search("anything", ctx=pctx())
    assert serp_mock.searches == []


# ------------------------------------------------------------------ budgets
async def test_per_audit_cap(serp_mock):
    inv = f"pytest{uuid.uuid4().hex[:20]}"
    ctx = pctx(investigation_id=inv, max_calls=2, agent_key="serp")
    await serp_search("cap one", ctx=ctx)
    await serp_search("cap two", ctx=ctx)
    await serp_search("cap one", ctx=ctx)  # cached: allowed and free
    with pytest.raises(SerpBudgetExceeded) as ei:
        await serp_search("cap three", ctx=ctx)
    assert "2 live SerpApi searches" in str(ei.value)
    assert len(serp_mock.searches) == 2 and await credits_used(inv) == 2
    # another audit is unaffected
    await serp_search("cap three", ctx=pctx(investigation_id=inv + "b", max_calls=2))
    async with SessionLocal() as db:
        statuses = sorted((await db.scalars(select(UsageRecord.status).where(UsageRecord.investigation_id == inv))).all())
    assert statuses == ["budget", "cached", "ok", "ok"]


async def test_daily_budget(serp_mock, monkeypatch):
    monkeypatch.setattr(settings, "serpapi_daily_budget", 2)
    await serp_search("day one", ctx=pctx())
    await serp_search("day two", ctx=pctx())
    with pytest.raises(SerpBudgetExceeded) as ei:
        await serp_search("day three", ctx=pctx())
    assert "Today's SerpApi budget" in str(ei.value)
    assert len(serp_mock.searches) == 2 and await day_count(serp_mock) == 2
    # cache still works when the budget is spent
    assert (await serp_search("day one", ctx=pctx())).cached is True


async def test_monthly_reserve_guard(serp_mock):
    serp_mock.account_left = settings.serpapi_monthly_reserve
    with pytest.raises(SerpBudgetExceeded) as ei:
        await serp_search("reserve guard", ctx=pctx())
    assert "nearly used up" in str(ei.value)
    assert serp_mock.searches == [] and await day_count(serp_mock) == 0


async def test_account_is_cached_and_scrubbed(serp_mock):
    a = await serp_account()
    b = await serp_account()
    assert serp_mock.account_calls == 1 and a["total_searches_left"] == 200 and a["plan_name"] == "Free Plan"
    assert "api_key" not in a and "account_email" not in a and FAKE_KEY not in json.dumps(a)
    assert b == a
    await serp_account(force=True)
    assert serp_mock.account_calls == 2


# ------------------------------------------------------------------ secret hygiene
async def test_api_key_never_stored_or_logged(serp_mock, owner: Agent, caplog):
    caplog.set_level(logging.DEBUG)
    leaky = copy.deepcopy(FIXTURE)
    leaky["organic_results"][0]["snippet"] = f"echo api_key={FAKE_KEY}"
    serp_mock.queue = [leaky, httpx.Response(400, json={"error": f"Invalid request api_key={FAKE_KEY}"}),
                       httpx.Response(401, json={"error": FAKE_KEY})]
    ctx = SerpContext(workspace_id=owner.ws, agent_key="serp", purpose="pytest leak")
    res = await serp_search("leak check", ctx=ctx)
    assert res.snapshot_id
    errors = []
    for q in ("leak check two", "leak check three"):
        with pytest.raises(Exception) as ei:
            await serp_search(q, ctx=ctx)
        errors.append(str(ei.value))
    async with SessionLocal() as db:
        snaps = (await db.scalars(select(SerpSnapshot).where(SerpSnapshot.workspace_id == owner.ws))).all()
        usage = (await db.scalars(select(UsageRecord).where(UsageRecord.workspace_id == owner.ws))).all()
    assert snaps and len(usage) == 3
    blob = json.dumps([s.result for s in snaps]) + json.dumps([[u.purpose, u.error, u.status] for u in usage])
    assert FAKE_KEY not in blob
    assert FAKE_KEY not in caplog.text and "api_key=***" in caplog.text  # httpx request lines are redacted
    assert all(FAKE_KEY not in e for e in errors)
    assert snaps[0].result["source"] == "SerpApi · Google" and len(snaps[0].result["organic"]) <= 20
    async with SessionLocal() as db:
        await db.execute(delete(UsageRecord).where(UsageRecord.workspace_id == owner.ws))
        await db.commit()


async def test_serp_usage_endpoint(serp_mock, owner: Agent, other_owner: Agent):
    await serp_search("usage endpoint", ctx=SerpContext(workspace_id=owner.ws, purpose="pytest usage"))
    await serp_search("usage endpoint", ctx=SerpContext(workspace_id=owner.ws, purpose="pytest usage"))
    r = await owner.c.get("/serp/usage")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["enabled"] is True and d["configured"] is True
    assert d["account"]["total_searches_left"] == 199  # 200 minus the live call just made
    assert d["month"]["live_calls"] == 1 and d["month"]["cache_hits"] == 1
    assert d["per_audit_cap"] == {"quick": settings.serpapi_audit_cap_quick, "standard": settings.serpapi_audit_cap_standard,
                                  "deep": settings.serpapi_audit_cap_deep}
    assert d["today"]["used"] == 1 and len(d["recent"]) == 2
    assert FAKE_KEY not in r.text
    # workspace-scoped
    r2 = await other_owner.c.get("/serp/usage")
    assert r2.json()["month"]["live_calls"] == 0 and r2.json()["recent"] == []
    async with SessionLocal() as db:
        await db.execute(delete(UsageRecord).where(or_(UsageRecord.workspace_id == owner.ws)))
        await db.commit()
