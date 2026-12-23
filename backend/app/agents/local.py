"""Local SEO & Maps agent."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.integrations.places import PlacesNotConfigured, geocode, places_text_search

KEY = "local"
LOCAL_TYPES = {"LocalBusiness", "ProfessionalService", "MarketingAgency", "Store", "HomeAndConstructionBusiness",
               "Restaurant", "MedicalBusiness", "LegalService", "FinancialService", "AutomotiveBusiness"}


def _find(node: Any, types: set[str], out: list[dict]) -> None:
    if isinstance(node, dict):
        t = node.get("@type")
        ts = {t} if isinstance(t, str) else set(t or [])
        if ts & types:
            out.append(node)
        for v in node.values():
            _find(v, types, out)
    elif isinstance(node, list):
        for v in node:
            _find(v, types, out)


def _addr_str(a: Any) -> str | None:
    if isinstance(a, str):
        return a
    if isinstance(a, dict):
        parts = [a.get(k) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode", "addressCountry")]
        parts = [p if isinstance(p, str) else (p or {}).get("name") if isinstance(p, dict) else None for p in parts]
        return ", ".join(p for p in parts if p) or None
    if isinstance(a, list) and a:
        return _addr_str(a[0])
    return None


def norm_phone(p: str) -> str:
    d = re.sub(r"\D", "", p)
    return d[-10:] if len(d) >= 10 else d


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    html = s.html_pages()
    inv = s.inv
    city = (inv.city or "").strip()
    await r.status("working", f"Checking NAP consistency, local markup and location coverage{' for ' + city if city else ''}")

    # ---- NAP extraction
    phones_by_page: dict[str, set[str]] = defaultdict(set)
    for p in html:
        sig = p.get("signals") or {}
        for t in sig.get("tel_links", []):
            phones_by_page[norm_phone(t)].add(p["url"])
    local_nodes: list[dict] = []
    for p in html[:12]:
        _find(p.get("jsonld") or [], LOCAL_TYPES, local_nodes)
    org_nodes: list[dict] = []
    for p in html[:6]:
        _find(p.get("jsonld") or [], {"Organization"}, org_nodes)
    schema_addresses = sorted({a for n in local_nodes + org_nodes if (a := _addr_str(n.get("address")))})
    schema_phones = sorted({norm_phone(str(n.get("telephone"))) for n in local_nodes + org_nodes if n.get("telephone")})
    address_hints = [((p.get("signals") or {}).get("address_hint"), p["url"]) for p in html if (p.get("signals") or {}).get("address_hint")]
    distinct_phones = sorted(k for k in phones_by_page if len(k) >= 8)

    if len(distinct_phones) > 1:
        await r.finding(FindingDraft(check_id="multiple_phone_numbers", category="local_seo",
            title=f"{len(distinct_phones)} different phone numbers are published across the site", severity="low", confidence=0.85,
            affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "nap_scan", "description": "Distinct tel: link numbers (last 10 digits) and pages they appear on.",
                      "data": {"numbers": {k: sorted(v)[:3] for k, v in phones_by_page.items()}}},
            business_impact="Several numbers can be legitimate (offices, countries) but must match each location's listings exactly.",
            recommended_action="Map each number to a location; use the same primary number on the site, schema and Google Business Profile.", effort="low"))
    if schema_phones and distinct_phones and not set(schema_phones) & set(distinct_phones):
        await r.finding(FindingDraft(check_id="schema_phone_mismatch", category="local_seo", title="Phone in structured data differs from on-page click-to-call numbers",
            severity="medium", confidence=0.85, affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "nap_scan", "description": "Compared schema telephone with tel: links.", "data": {"schema": schema_phones, "page": distinct_phones}},
            business_impact="Conflicting NAP data reduces trust in the business's location information.", recommended_action="Use one canonical number everywhere.", effort="low"))
    if not local_nodes:
        await r.finding(FindingDraft(check_id="no_localbusiness_schema", category="local_seo",
            title="No LocalBusiness-type structured data", severity="medium" if city else "low", confidence=0.9,
            affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "schema_check", "description": "None of: " + ", ".join(sorted(LOCAL_TYPES)) + " found in JSON-LD on key pages.", "data": {"organization_address": schema_addresses}},
            business_impact="Search engines get no explicit address, hours or geo for the business location.",
            recommended_action="Add LocalBusiness (or ProfessionalService) JSON-LD with address, geo, telephone, openingHours and sameAs.", effort="low"))
    else:
        n = local_nodes[0]
        miss = [k for k in ("address", "telephone", "geo", "openingHoursSpecification", "url") if not n.get(k) and not (k == "openingHoursSpecification" and n.get("openingHours"))]
        if miss:
            await r.finding(FindingDraft(check_id="localbusiness_incomplete", category="local_seo", title=f"LocalBusiness markup missing {', '.join(miss)}",
                severity="low", confidence=0.9, affected_url=s.crawl.get("final_root_url"),
                evidence={"type": "schema_check", "description": "Missing properties on the first LocalBusiness node.", "data": {"present": sorted(k for k in n if not k.startswith('@'))}},
                business_impact="Less complete location data.", recommended_action="Add: " + ", ".join(miss), effort="low"))

    maps_embed = [p["url"] for p in html if (p.get("signals") or {}).get("maps_embed")]
    maps_links = sorted({l for p in html for l in (p.get("signals") or {}).get("maps_links", [])})
    contact_pages = [p for p in html if re.search(r"contact", p["url"], re.I)]
    if not maps_embed and not maps_links:
        await r.finding(FindingDraft(check_id="no_map_or_gbp_link", category="local_seo", kind="opportunity",
            title="No map embed or Google Maps / Business Profile link found", severity="low", confidence=0.8,
            affected_url=contact_pages[0]["url"] if contact_pages else s.crawl.get("final_root_url"),
            evidence={"type": "html_check", "description": "No Google Maps iframe or maps link on crawled pages."},
            business_impact="Visitors cannot easily find directions; weaker connection to the Maps listing.",
            recommended_action="Embed the official Maps location on the contact page and link to the Business Profile.", effort="low"))

    # ---- location coverage
    if city:
        titles_h1 = " ".join(((p.get("title") or "") + " " + " ".join(p.get("h1") or [])) for p in html).lower()
        home = html[0] if html else {}
        if city.lower() not in ((home.get("title") or "") + " " + " ".join(home.get("h1") or [])).lower():
            await r.finding(FindingDraft(check_id="home_no_city", category="local_seo", title=f"Homepage title/H1 do not mention {city}",
                severity="low", confidence=0.9, affected_url=home.get("url"),
                evidence={"type": "html_check", "description": "City name absent from homepage <title> and H1.", "data": {"title": home.get("title"), "h1": home.get("h1")}},
                business_impact="Weaker local relevance for the most authoritative page.", recommended_action=f"Include {city} naturally in the homepage title or H1.", effort="low"))
        areas = [a for a in inv.service_areas if a and a.lower() != city.lower()]
        known_blob = " ".join(u.lower() for u in (s.known_urls or [p["url"] for p in html]))
        missing_areas = [a for a in areas if a.lower() not in titles_h1 and a.lower().replace(" ", "-") not in known_blob]
        if missing_areas:
            await r.finding(FindingDraft(check_id="service_area_pages_missing", category="local_seo", kind="opportunity",
                title=f"No location landing pages found for {len(missing_areas)} service area(s)", severity="medium", confidence=0.7,
                affected_url=s.crawl.get("final_root_url"),
                evidence={"type": "url_title_scan", "description": "Service areas (user-supplied) not found in crawled titles/H1s or in any URL listed in the sitemaps or internal links.", "data": {"missing": missing_areas, "pages_checked": len(html), "urls_checked": len(s.known_urls)}},
                business_impact="Searches qualified by these locations have no dedicated page to match.",
                recommended_action="Create genuinely useful location pages (local clients, specifics) for priority areas — avoid doorway pages.", effort="medium"))

    # ---- geocoding (OpenStreetMap) for the map
    location = None
    async with r.tool("geocoder", "OpenStreetMap Nominatim") as t:
        q = schema_addresses[0] if schema_addresses else (f"{city}, {inv.country}" if city else None)
        if q:
            location = await geocode(q)
            if not location and schema_addresses and city:
                location = await geocode(f"{city}, {inv.country or ''}")
            t["summary"] = f"Geocoded: {location['display_name'][:80]}" if location else "No geocoding result"
            if location:
                location["precision"] = "address" if schema_addresses and location["query"] == schema_addresses[0] else "city"
        else:
            t["summary"] = "No address or city to geocode"

    # ---- Google Places (only with credentials)
    places: list[dict] = []
    async with r.tool("google_places", "business lookup & nearby competitors") as t:
        try:
            places = await places_text_search(f"{inv.business_name} {city}".strip(),
                                              lat=location["lat"] if location else None, lng=location["lng"] if location else None)
            t["summary"] = f"{len(places)} places returned"
            s.mark("google_places", "available", "Google Places API")
        except PlacesNotConfigured as e:
            t["summary"] = "Not connected — requires Google Places API key"
            s.mark("google_places", "not_connected", str(e))
        except Exception as e:
            t["summary"] = f"Error: {str(e)[:120]}"
            s.mark("google_places", "error", str(e)[:200])
    s.mark("google_business_profile", "not_connected",
           "Profile completeness, reviews and insights require the business owner to authorise Google Business Profile access.")

    return AgentOutput(
        summary=f"{len(distinct_phones)} phone numbers, {len(schema_addresses)} schema addresses, LocalBusiness markup {'present' if local_nodes else 'absent'}.",
        data={"phones": {k: sorted(v)[:5] for k, v in phones_by_page.items()}, "schema_addresses": schema_addresses,
              "schema_phones": schema_phones, "address_hints": address_hints[:3], "local_business_markup": bool(local_nodes),
              "maps_embed_pages": maps_embed, "maps_links": maps_links[:5], "location": location, "places": places,
              "unavailable": {k: v for k, v in s.availability.items() if k in ("google_places", "google_business_profile")}},
        pages_checked=len(html),
    )
