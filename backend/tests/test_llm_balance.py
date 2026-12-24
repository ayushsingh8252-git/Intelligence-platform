"""LLM router load balancing: provider affinity, fallback, pacing, concurrency and the merge-provider choice.

Deterministic: providers are replaced by fakes, HTTP is mocked, no network.
"""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from app.core.config import settings
from app.llm import router
from app.llm.router import LLMContext

FAST = "gemini:gf1,gemini:gf2,groq:qf1,groq:qf2"
SMART = "gemini:gs1,groq:qs1,groq:qs2,gemini:gs2"
GROUNDED = "gemini:gg1,gemini:gg2"


@pytest.fixture
def fake(monkeypatch):
    """Fake providers. `beh[key]` is a list of outcomes consumed in order (last repeats); `delay[provider]` sleeps."""
    state = {"calls": [], "beh": {}, "delay": {}, "records": [], "active": {"groq": 0, "gemini": 0},
             "peak": {"groq": 0, "gemini": 0}}

    def make(provider):
        async def _call(model, *a, grounded=False, **k):
            key = f"{provider}:{model}"
            state["calls"].append(key + ("#g" if grounded else ""))
            state["active"][provider] += 1
            state["peak"][provider] = max(state["peak"][provider], state["active"][provider])
            try:
                if state["delay"].get(provider):
                    await asyncio.sleep(state["delay"][provider])
                seq = state["beh"].get(key, ["ok"])
                b = seq.pop(0) if len(seq) > 1 else seq[0]
                if b == "rate":
                    raise router.RateLimited(30, f"{provider} 429")
                if b == "rate_grounding":
                    raise router.RateLimited(30, "gemini 429 SearchGroundingRequestsPerDay", grounding=True, daily=True)
                if b == "rate_daily":
                    raise router.RateLimited(5, f"{provider} 429 requests per day (RPD)", daily=True)
                if b == "too_large":
                    raise router.RequestTooLarge("groq 413 request too large")
                if b == "error":
                    raise RuntimeError("HTTP 500 boom")
                return router.LLMResult(text='{"answer": "yes"}', provider=provider, model=model)
            finally:
                state["active"][provider] -= 1
        return _call

    async def record(ctx, provider, model, purpose, res, status, error, latency_ms):
        state["records"].append({"provider": provider, "model": model, "purpose": purpose, "status": status,
                                 "error": error, "agent": ctx.agent_key if ctx else None})

    monkeypatch.setattr(router, "_groq", make("groq"))
    monkeypatch.setattr(router, "_gemini", make("gemini"))
    monkeypatch.setattr(router, "provider_configured", lambda p: p in ("groq", "gemini"))
    monkeypatch.setattr(router, "_record", record)
    for k, v in {"llm_fast_chain": FAST, "llm_smart_chain": SMART, "llm_grounded_chain": GROUNDED,
                 "llm_provider_affinity": "auto", "llm_merge_agents": "strategist,orchestrator",
                 "llm_rpm_limits": "groq=6000,gemini=6000", "llm_pacing_burst": 3,
                 "llm_concurrency": "groq=2,gemini=3", "llm_queue_wait_seconds": 5.0,
                 "llm_daily_quota_cooldown_seconds": 900.0, "llm_stats_window_seconds": 300.0}.items():
        monkeypatch.setattr(settings, k, v)
    router._reset_state()
    yield state
    router._reset_state()


def ctx(agent: str | None) -> LLMContext:
    return LLMContext("ws", "inv", agent)


AUDIT_AGENTS = ["technical", "content", "aeo", "geo", "local", "competitor", "conversion", "automation", "serp",
                "keywords"]


# ---------------------------------------------------------------- affinity

def test_builtin_affinity_splits_expected_calls_evenly():
    load = {"groq": 0.0, "gemini": 0.0}
    amap = router.DEFAULT_AFFINITY
    for agent, (calls, grounded) in router.EXPECTED_LLM_CALLS.items():
        load[amap[agent]] += calls
        load["gemini"] += grounded            # grounded calls are Gemini-only
    assert set(amap) >= set(AUDIT_AGENTS), "every audit agent has a primary provider"
    total = load["groq"] + load["gemini"]
    assert abs(load["groq"] - load["gemini"]) <= 1, load
    assert 0.4 <= load["groq"] / total <= 0.6, load
    # both providers get several agents, not one or two
    assert sum(1 for a in AUDIT_AGENTS if amap[a] == "groq") >= 4
    assert sum(1 for a in AUDIT_AGENTS if amap[a] == "gemini") >= 4


async def test_agents_go_to_their_primary_provider_first(fake):
    served = {"groq": 0, "gemini": 0}
    for agent in AUDIT_AGENTS:
        res = await router.complete("s", "u", ctx=ctx(agent), purpose=f"{agent} analysis", wait_budget_s=0)
        assert res.provider == router.DEFAULT_AFFINITY[agent], agent
        assert res.route == f"affinity:{res.provider}"
        served[res.provider] += 1
    assert abs(served["groq"] - served["gemini"]) <= 2, served
    # the chain is reordered: groq-primary agents start on the first groq model of the tier
    router._reset_state()
    fake["calls"].clear()
    await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert fake["calls"] == ["groq:qf1"]


async def test_affinity_setting_overrides_and_off(fake, monkeypatch):
    monkeypatch.setattr(settings, "llm_provider_affinity", "aeo:gemini,content:groq")
    amap = router.affinity_map()
    assert amap["aeo"] == "gemini" and amap["content"] == "groq"
    assert amap["geo"] == router.DEFAULT_AFFINITY["geo"], "explicit pairs are merged over the built-in map"
    res = await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert res.provider == "gemini"
    monkeypatch.setattr(settings, "llm_provider_affinity", "off")
    assert router.affinity_map() == {}
    res = await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert res.route.startswith("round-robin:")


def test_order_chain_keeps_fallbacks():
    chain = router.parse_chain(FAST)
    assert router.order_chain(chain, "groq") == [("groq", "qf1"), ("groq", "qf2"), ("gemini", "gf1"), ("gemini", "gf2")]
    assert router.order_chain(chain, "gemini") == chain


async def test_round_robin_for_calls_without_agent(fake):
    providers = [(await router.complete("s", "u", ctx=None, wait_budget_s=0)).provider for _ in range(6)]
    assert providers.count("groq") == 3 and providers.count("gemini") == 3
    assert all(a != b for a, b in zip(providers, providers[1:])), providers
    # unknown agent keys are balanced the same way
    more = [(await router.complete("s", "u", ctx=ctx("unmapped_agent"), wait_budget_s=0)).provider for _ in range(4)]
    assert more.count("groq") == 2


async def test_interactive_assistant_prefers_the_fast_provider(fake):
    assert router.affinity_map()["assistant"] == "groq"
    res = await router.complete("s", "u", ctx=ctx("assistant"), wait_budget_s=0)
    assert res.provider == "groq" and res.route == "affinity:groq"


# ---------------------------------------------------------------- fallback

async def test_falls_back_to_other_provider_on_rate_limit(fake):
    fake["beh"]["groq:qf1"] = ["rate"]
    fake["beh"]["groq:qf2"] = ["rate"]
    res = await router.complete("s", "u", ctx=ctx("aeo"), purpose="aeo analysis", wait_budget_s=0)
    assert (res.provider, res.model) == ("gemini", "gf1")
    assert fake["calls"] == ["groq:qf1", "groq:qf2", "gemini:gf1"]
    assert res.fallback == ["groq:qf1 rate_limited", "groq:qf2 rate_limited"]
    assert router._cooldowns["groq:qf1"] > time.time()
    ok = [r for r in fake["records"] if r["status"] == "ok"][-1]
    assert ok["purpose"].startswith("aeo analysis [affinity:groq; after groq:qf1 rate_limited, groq:qf2 rate_limited]")
    # cooling models are skipped immediately on the next call
    fake["calls"].clear()
    t = time.perf_counter()
    res = await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert fake["calls"] == ["gemini:gf1"] and time.perf_counter() - t < 5, "no waiting on a 30 s cooldown"


async def test_daily_quota_gets_long_cooldown(fake):
    fake["beh"]["groq:qf1"] = ["rate_daily"]
    await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert router._cooldowns["groq:qf1"] - time.time() > 800


async def test_request_too_large_skips_without_cooldown(fake):
    fake["beh"]["groq:qf1"] = ["too_large"]
    res = await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert res.model == "qf2"
    assert "groq:qf1" not in router._cooldowns


async def test_all_rate_limited_raises(fake):
    for k in ("groq:qf1", "groq:qf2", "gemini:gf1", "gemini:gf2"):
        fake["beh"][k] = ["rate"]
    with pytest.raises(router.LLMUnavailable, match="rate limited"):
        await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)


# ---------------------------------------------------------------- grounded

async def test_grounded_stays_gemini_even_for_groq_agents(fake):
    res = await router.complete("s", "u", grounded=True, ctx=ctx("aeo"), wait_budget_s=0)
    assert res.provider == "gemini" and res.route == "grounded"
    assert fake["calls"] == ["gemini:gg1#g"]


async def test_grounding_quota_only_cools_grounded_calls(fake, monkeypatch):
    monkeypatch.setattr(settings, "llm_fast_chain", "gemini:gg1,groq:qf1")
    fake["beh"]["gemini:gg1"] = ["rate_grounding", "ok"]
    res = await router.complete("s", "u", grounded=True, ctx=ctx("geo"), wait_budget_s=0)
    assert res.model == "gg2"
    assert "gemini:gg1#grounded" in router._cooldowns and "gemini:gg1" not in router._cooldowns
    fake["calls"].clear()
    res = await router.complete("s", "u", ctx=ctx("geo"), wait_budget_s=0)   # ordinary call, same model
    assert (res.provider, res.model) == ("gemini", "gg1")
    fake["calls"].clear()
    await router.complete("s", "u", grounded=True, ctx=ctx("geo"), wait_budget_s=0)
    assert fake["calls"] == ["gemini:gg2#g"]


# ---------------------------------------------------------------- concurrency and pacing

async def test_concurrency_limit_respected(fake, monkeypatch):
    monkeypatch.setattr(settings, "llm_concurrency", "groq=2,gemini=1")
    fake["delay"] = {"groq": 0.05, "gemini": 0.05}
    results = await asyncio.gather(*(router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=10) for _ in range(6)),
                                   *(router.complete("s", "u", ctx=ctx("geo"), wait_budget_s=10) for _ in range(4)))
    assert len(results) == 10
    assert fake["peak"]["groq"] <= 2 and fake["peak"]["gemini"] <= 1, fake["peak"]
    assert router._inflight["groq"] == 0 and router._inflight["gemini"] == 0
    # load stays split: queued for the primary instead of spilling onto the other provider
    assert sum(r.provider == "groq" for r in results[:6]) == 6
    assert sum(r.provider == "gemini" for r in results[6:]) == 4
    assert max(r.queue_wait_ms for r in results) > 0


def test_token_bucket_paces():
    b = router.TokenBucket(rpm=60, burst=2)
    assert b.reserve(0) == 0 and b.reserve(0) == 0
    assert b.reserve(0) is None, "burst used up: no slot without waiting"
    w = b.reserve(5)
    assert 0.9 <= w <= 1.0
    w2 = b.reserve(5)
    assert 1.9 <= w2 <= 2.0, "reservations queue in order"
    assert 2.9 <= b.wait_time() <= 3.0
    b.refund()                                   # a cancelled reservation gives its slot back
    assert 1.9 <= b.wait_time() <= 2.0


async def test_pacing_spaces_requests_to_one_model(fake, monkeypatch):
    monkeypatch.setattr(settings, "llm_rpm_limits", "groq=600,gemini=6000")   # 0.1 s between groq requests
    monkeypatch.setattr(settings, "llm_pacing_burst", 1)
    t = time.perf_counter()
    for _ in range(4):
        res = await router.complete("s", "u", models=[("groq", "qf1")], ctx=ctx("aeo"), wait_budget_s=0)
        assert res.provider == "groq"
    assert time.perf_counter() - t >= 0.28


async def test_queues_briefly_for_primary_before_falling_over(fake, monkeypatch):
    monkeypatch.setattr(settings, "llm_fast_chain", "groq:qf1,gemini:gf1")
    monkeypatch.setattr(settings, "llm_rpm_limits", "groq=300,gemini=6000")    # 0.2 s per groq slot
    monkeypatch.setattr(settings, "llm_pacing_burst", 1)
    await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    res = await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert res.provider == "groq", "a short pacing wait on the primary beats switching providers"
    assert res.queue_wait_ms >= 100
    assert "queued" in [r for r in fake["records"] if r["status"] == "ok"][-1]["purpose"]
    # a wait longer than llm_queue_wait_seconds falls over at once
    monkeypatch.setattr(settings, "llm_queue_wait_seconds", 0.05)
    res = await router.complete("s", "u", ctx=ctx("aeo"), wait_budget_s=0)
    assert res.provider == "gemini" and res.queue_wait_ms < 100


async def test_fallback_model_that_is_paced_out_is_skipped(fake, monkeypatch):
    monkeypatch.setattr(settings, "llm_rpm_limits", "groq=6000,gemini=1")
    monkeypatch.setattr(settings, "llm_pacing_burst", 1)
    fake["beh"]["groq:qf1"] = ["rate"]
    router._bucket("gemini", "gf1").reserve(0)                                # use the only gemini slot
    with pytest.raises(router.LLMUnavailable, match="paced"):
        await router.complete("s", "u", models=[("groq", "qf1"), ("gemini", "gf1")], wait_budget_s=0)


# ---------------------------------------------------------------- merge step

def _inject(provider: str, status: str, n: int) -> None:
    for _ in range(n):
        router._note(provider, status)


async def test_merge_picks_provider_with_less_rate_limit_pressure(fake):
    _inject("gemini", "rate_limited", 6)
    _inject("gemini", "ok", 2)
    _inject("groq", "ok", 8)
    res = await router.complete("s", "u", tier="smart", ctx=ctx("strategist"), purpose="strategist synthesis",
                                wait_budget_s=0)
    assert (res.provider, res.route) == ("groq", "merge:groq")
    assert fake["calls"] == ["groq:qs1"]
    router._events.clear()
    _inject("groq", "rate_limited", 5)
    _inject("gemini", "ok", 5)
    res = await router.complete("s", "u", tier="smart", ctx=ctx("strategist"), wait_budget_s=0)
    assert res.route == "merge:gemini"


async def test_merge_avoids_provider_whose_models_are_cooling(fake):
    for m in ("qs1", "qs2"):
        router._cooldowns[f"groq:{m}"] = time.time() + 600
    stats = router.router_stats(router.parse_chain(SMART))
    assert stats["groq"]["cooling_models"] == ["qs1", "qs2"]
    assert stats["groq"]["pressure"] > stats["gemini"]["pressure"]
    res = await router.complete("s", "u", tier="smart", ctx=ctx("strategist"), wait_budget_s=0)
    assert res.provider == "gemini"


async def test_merge_tie_goes_to_less_loaded_provider(fake):
    _inject("groq", "ok", 6)
    _inject("gemini", "ok", 2)
    res = await router.complete("s", "u", ctx=ctx("orchestrator"), wait_budget_s=0)
    assert res.route == "merge:gemini"


def test_router_stats_shape(fake):
    _inject("groq", "ok", 3)
    _inject("groq", "rate_limited", 1)
    s = router.router_stats()
    assert s["groq"]["attempts"] == 4 and s["groq"]["ok"] == 3 and s["groq"]["rate_limited"] == 1
    assert s["groq"]["pressure"] == 0.25
    assert set(s) == {"groq", "gemini"}


# ---------------------------------------------------------------- provider error parsing (mocked HTTP)

def _resp(status: int, body: dict, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(body).encode(), headers=headers or {},
                          request=httpx.Request("POST", "https://example.invalid"))


def test_groq_rpd_429_is_daily_and_honours_retry_after(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "gsk_SECRETSECRET")
    e = router._groq_limit_error(_resp(429, {"error": {"message": "Rate limit reached for model `openai/gpt-oss-20b` in "
        "organization `org_abc123` service tier `on_demand` on requests per day (RPD): Limit 100, Used 100, Requested 1. "
        "Please try again in 14m24s. key gsk_SECRETSECRET"}}, {"retry-after": "864"}))
    assert isinstance(e, router.RateLimited) and e.daily and e.retry_after == 864
    assert "org_abc" not in str(e) and "SECRET" not in str(e)
    assert "requests per day" in str(e)


def test_groq_request_too_large():
    e = router._groq_limit_error(_resp(413, {"error": {"message": "Request too large for model `x` on tokens per "
                                                       "minute (TPM): Limit 8000, Requested 12756"}}))
    assert isinstance(e, router.RequestTooLarge)


def test_gemini_429_quota_parsing():
    body = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded", "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
            {"quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
             "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "39.5s"}]}}
    e = router._gemini_rate_limited(_resp(429, body))
    assert e.daily and not e.grounding and e.retry_after == 39.5
    assert "GenerateRequestsPerDayPerProjectPerModel" in str(e)
    body["error"]["details"][0]["violations"][0]["quotaId"] = "SearchGroundingRequestsPerMinute"
    e = router._gemini_rate_limited(_resp(429, body))
    assert e.grounding and not e.daily


async def test_groq_strips_think_and_sets_cooldown_when_daily_allowance_is_spent(monkeypatch):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "<think>{x}</think>\n{\"a\": 1}"}}],
                                         "usage": {"prompt_tokens": 3, "completion_tokens": 2}},
                              headers={"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "2m30s"})

    monkeypatch.setattr(router, "_http", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test")
    router._reset_state()
    try:
        res = await router._groq("qwen/test", "s", "u", True, 0.2, 100)
        assert res.text == '{"a": 1}'
        assert 140 <= router._cooldowns["groq:qwen/test"] - time.time() <= 151
    finally:
        await router._http.aclose()
        router._reset_state()


def test_parse_duration():
    assert router._parse_duration("2m59.5s") == pytest.approx(179.5)
    assert router._parse_duration("24h0m0s") == 86400
    assert router._parse_duration("120ms") == pytest.approx(0.12)
    assert router._parse_duration("") is None


def test_configured_models_are_known():
    """Guard against typos in the default chains (ids verified against the providers' model lists)."""
    from app.core.config import Settings

    known = {"groq": {"openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"},
             "gemini": {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-latest", "gemini-2.5-flash",
                        "gemini-2.5-flash-lite", "gemini-flash-lite-latest"}}
    d = Settings.model_fields
    for name in ("llm_fast_chain", "llm_smart_chain", "llm_grounded_chain"):
        for p, m in router.parse_chain(d[name].default):
            assert m in known[p], f"{name}: {p}:{m}"
