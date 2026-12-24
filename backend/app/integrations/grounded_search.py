"""Web-grounded search via Gemini + Google Search grounding.

Returns the model's text plus the *actual* web sources Google Search grounding attached. Grounding redirect
URIs are resolved to their real destination so domains can be compared. This is a measurement of what a
grounded model returned at a point in time, not a ranking.
"""

from __future__ import annotations

import asyncio
from urllib.parse import urlsplit

import httpx

from app.llm.router import LLMContext, LLMResult, complete


async def resolve_redirect(uri: str) -> str:
    if "grounding-api-redirect" not in uri:
        return uri
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
            r = await c.get(uri)
            loc = r.headers.get("location")
            return loc or uri
    except httpx.HTTPError:
        return uri


async def grounded_search(question: str, ctx: LLMContext | None, purpose: str, system: str | None = None,
                          wait_budget_s: float | None = None) -> tuple[LLMResult, list[dict]]:
    """`wait_budget_s` caps how long the call may wait out rate-limit cooldowns (default: the router's budget).
    Interactive callers pass a few seconds so an exhausted grounding quota fails fast instead of stalling."""
    res = await complete(
        system or "Answer using Google Search results. Be factual and concise. Name sources' organisations precisely.",
        question, grounded=True, ctx=ctx, purpose=purpose, max_tokens=2048, temperature=0.1,
        wait_budget_s=wait_budget_s,
    )
    resolved = await asyncio.gather(*(resolve_redirect(c["uri"]) for c in res.citations[:15]))
    cites = []
    seen = set()
    for c, real in zip(res.citations[:15], resolved):
        host = (urlsplit(real).hostname or c.get("title") or "").lower()
        if host.startswith("www."):
            host = host[4:]
        key = real
        if key in seen:
            continue
        seen.add(key)
        cites.append({"url": real, "title": c.get("title"), "domain": host or (c.get("title") or "").lower()})
    return res, cites
