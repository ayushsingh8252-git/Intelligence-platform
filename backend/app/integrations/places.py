"""Location data adapters.

* OpenStreetMap Nominatim geocoding (public, rate-limited to 1 req/s per its usage policy, attribution required).
* Google Places API (New) text search — only when a key is configured. Ratings/review counts are shown
  ONLY when returned by this provider; nothing is scraped from Google Maps.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from app.core.config import settings

_last_nominatim = 0.0
_lock = asyncio.Lock()


async def geocode(query: str) -> dict[str, Any] | None:
    global _last_nominatim
    async with _lock:
        wait = 1.1 - (time.time() - _last_nominatim)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_nominatim = time.time()
        try:
            async with httpx.AsyncClient(timeout=12, headers={"User-Agent": "GrowthIntelligence/1.0 (site audit platform)"}) as c:
                r = await c.get("https://nominatim.openstreetmap.org/search",
                                params={"q": query, "format": "jsonv2", "limit": 1, "addressdetails": 0})
            if r.status_code != 200:
                return None
            data = r.json()
        except (httpx.HTTPError, ValueError):
            return None
    if not data:
        return None
    d = data[0]
    return {"lat": float(d["lat"]), "lng": float(d["lon"]), "display_name": d.get("display_name"),
            "source": "OpenStreetMap Nominatim", "query": query}


class PlacesNotConfigured(Exception):
    pass


async def places_text_search(query: str, api_key: str | None = None, max_results: int = 10,
                             lat: float | None = None, lng: float | None = None) -> list[dict[str, Any]]:
    key = api_key or settings.google_places_api_key
    if not key:
        raise PlacesNotConfigured("Google Places API key is not configured")
    body: dict[str, Any] = {"textQuery": query, "maxResultCount": max_results}
    if lat is not None and lng is not None:
        body["locationBias"] = {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": 15000.0}}
    fields = ("places.id,places.displayName,places.formattedAddress,places.location,places.rating,"
              "places.userRatingCount,places.websiteUri,places.nationalPhoneNumber,places.googleMapsUri,"
              "places.primaryTypeDisplayName,places.businessStatus")
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post("https://places.googleapis.com/v1/places:searchText", json=body,
                         headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields})
    if r.status_code >= 400:
        raise RuntimeError(f"Places API {r.status_code}: {r.text[:200]}")
    out = []
    for p in r.json().get("places", []):
        loc = p.get("location") or {}
        out.append({
            "place_id": p.get("id"), "name": (p.get("displayName") or {}).get("text"),
            "address": p.get("formattedAddress"), "lat": loc.get("latitude"), "lng": loc.get("longitude"),
            "rating": p.get("rating"), "review_count": p.get("userRatingCount"), "website": p.get("websiteUri"),
            "phone": p.get("nationalPhoneNumber"), "maps_url": p.get("googleMapsUri"),
            "type": (p.get("primaryTypeDisplayName") or {}).get("text"), "status": p.get("businessStatus"),
            "source": "Google Places API",
        })
    return out
