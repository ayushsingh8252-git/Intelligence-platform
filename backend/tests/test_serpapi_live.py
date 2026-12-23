"""LIVE SerpApi checks. They spend real searches from a small shared monthly plan, so they only run with
RUN_SERPAPI_LIVE=1 (skipped otherwise). At most 3 live searches; the 4th call must come from the cache.

    RUN_SERPAPI_LIVE=1 ./.venv/Scripts/python -m pytest -q tests/test_serpapi_live.py -s
"""

from __future__ import annotations

import json
import os

import pytest

from app.core.config import settings
from app.integrations.serpapi import SerpContext, serp_account, serp_enabled, serp_search

pytestmark = pytest.mark.skipif(os.environ.get("RUN_SERPAPI_LIVE") != "1",
                                reason="live SerpApi test: set RUN_SERPAPI_LIVE=1 (spends real searches)")


def _ctx(purpose: str) -> SerpContext:
    return SerpContext(workspace_id=None, agent_key="live_test", purpose=f"live integration test: {purpose}")


async def test_live_serpapi_end_to_end():
    assert serp_enabled(), "SERPAPI_API_KEY missing or SERPAPI_ENABLED=false"
    before = await serp_account(force=True)
    print("\naccount before:", {k: before.get(k) for k in ("plan_name", "total_searches_left", "this_month_usage")})

    plain = await serp_search("digital marketing agency", ctx=_ctx("plain"))
    assert plain.gl == "in" and plain.hl == "en"
    print("plain:", plain.cached, len(plain.organic), plain.features, [o.domain for o in plain.organic[:5]])

    local = await serp_search("best digital marketing agency in Vadodara", ctx=_ctx("local"))
    print("local:", local.cached, len(local.organic), "pack:", [(p.title, p.rating, p.reviews) for p in local.local_pack[:3]],
          local.features)

    paa = await serp_search("how much does seo cost in india", ctx=_ctx("paa"))
    print("paa:", paa.cached, [q.question for q in paa.people_also_ask[:4]], paa.related_searches[:4], paa.features)

    again = await serp_search("Digital  Marketing Agency", ctx=_ctx("repeat"))
    assert again.cached is True, "the repeat must be served from the cache"
    assert [o.link for o in again.organic] == [o.link for o in plain.organic]

    for r in (plain, local, paa, again):
        blob = json.dumps(r.model_dump())
        assert settings.serpapi_api_key not in blob
    assert plain.organic, "expected organic results for a broad query"

    after = await serp_account(force=True)
    print("account after:", {k: after.get(k) for k in ("plan_name", "total_searches_left", "this_month_usage")})
    live = sum(1 for r in (plain, local, paa) if not r.cached)
    print(f"live searches made by this test: {live}")
