from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.config import settings

PSI = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"


class ProviderUnavailable(Exception):
    pass


async def run_pagespeed(url: str, strategy: str = "mobile", api_key: str | None = None) -> dict[str, Any]:
    """Google PageSpeed Insights v5. Works keyless at a very low shared quota; a key raises the quota."""
    params: dict[str, Any] = {"url": url, "strategy": strategy, "category": "performance"}
    key = api_key or settings.pagespeed_api_key
    if key:
        params["key"] = key
    t = time.perf_counter()
    async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=10)) as c:
        r = await c.get(PSI, params=params)
    if r.status_code == 429:
        raise ProviderUnavailable("PageSpeed Insights quota exceeded" + ("" if key else " (no API key configured)"))
    if r.status_code >= 400:
        raise ProviderUnavailable(f"PageSpeed Insights error {r.status_code}: {r.text[:200]}")
    d = r.json()
    lh = d.get("lighthouseResult") or {}
    audits = lh.get("audits") or {}

    def num(a: str) -> float | None:
        v = (audits.get(a) or {}).get("numericValue")
        return round(v, 3) if isinstance(v, (int, float)) else None

    field = {}
    le = d.get("loadingExperience") or {}
    for k, v in (le.get("metrics") or {}).items():
        field[k] = {"percentile": v.get("percentile"), "category": v.get("category")}
    opportunities = []
    for a in audits.values():
        det = a.get("details") or {}
        if det.get("type") == "opportunity" and (a.get("score") is not None and a.get("score") < 0.9):
            opportunities.append({"id": a.get("id"), "title": a.get("title"),
                                  "savings_ms": det.get("overallSavingsMs")})
    return {
        "strategy": strategy,
        "fetched_at": lh.get("fetchTime"),
        "performance_score": round((lh.get("categories", {}).get("performance", {}).get("score") or 0) * 100),
        "lab": {
            "lcp_ms": num("largest-contentful-paint"), "cls": num("cumulative-layout-shift"),
            "tbt_ms": num("total-blocking-time"), "fcp_ms": num("first-contentful-paint"),
            "speed_index_ms": num("speed-index"), "ttfb_ms": num("server-response-time"),
        },
        "field": field,
        "field_origin_fallback": le.get("origin_fallback", False),
        "opportunities": sorted(opportunities, key=lambda x: -(x.get("savings_ms") or 0))[:8],
        "elapsed_ms": int((time.perf_counter() - t) * 1000),
        "source": "Google PageSpeed Insights API v5",
    }
