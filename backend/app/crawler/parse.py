"""Deterministic HTML extraction. No JavaScript is executed here; this is a pure parser."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup, Comment

CTA_WORDS = re.compile(
    r"\b(contact|call|get (a )?(free )?(quote|proposal|consultation|audit|started)|book|schedule|enquire|inquire|"
    r"request|talk to|hire|start|buy|order|subscribe|sign up|whatsapp|free trial|let'?s talk|get in touch)\b",
    re.I,
)
TRUST_WORDS = {
    "testimonials": re.compile(r"\b(testimonials?|what our (clients?|customers?) says?|(client|customer) reviews?|happy (clients|customers)|reviews? from our)\b", re.I),
    "case_studies": re.compile(r"\b(case stud(y|ies)|success stor(y|ies)|portfolio|our work)\b", re.I),
    "certifications": re.compile(r"\b(certified|certifications?|google partners?|meta (business )?partners?|iso \d+|awards?|award.winning)\b", re.I),
    "years_experience": re.compile(r"\b(\d{1,2}\+?\s*years? (of )?(experience|in business))\b", re.I),
    "client_count": re.compile(r"\b(\d{2,5}\+?\s*(happy )?(clients|customers|projects))\b", re.I),
    "guarantee": re.compile(r"\b(guarantee|money.back)\b", re.I),
}
CHAT_WIDGETS = {
    "tawk.to": "Tawk.to", "intercom": "Intercom", "crisp.chat": "Crisp", "drift.com": "Drift",
    "tidio": "Tidio", "hs-scripts": "HubSpot", "zopim": "Zendesk", "livechatinc": "LiveChat",
    "freshchat": "Freshchat", "wati.io": "WATI", "interakt": "Interakt", "manychat": "ManyChat",
}
ANALYTICS = {
    "googletagmanager.com/gtm.js": "Google Tag Manager", "gtag/js": "Google Analytics 4",
    "google-analytics.com": "Google Analytics", "connect.facebook.net": "Meta Pixel",
    "clarity.ms": "Microsoft Clarity", "hotjar": "Hotjar", "snap.licdn.com": "LinkedIn Insight",
}
BOOKING = {"calendly.com": "Calendly", "cal.com": "Cal.com", "acuityscheduling": "Acuity", "zcal.co": "zcal",
           "setmore": "Setmore", "simplybook": "SimplyBook"}
SOCIAL = {"facebook.com": "facebook", "instagram.com": "instagram", "linkedin.com": "linkedin",
          "youtube.com": "youtube", "twitter.com": "x", "x.com": "x", "pinterest.": "pinterest",
          "behance.net": "behance", "clutch.co": "clutch", "goodfirms.co": "goodfirms", "justdial.com": "justdial"}
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?)\d{3,5}[\s.-]?\d{3,5}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PINCODE_RE = re.compile(r"\b\d{6}\b")
SKIP_EXT = re.compile(
    r"\.(jpg|jpeg|png|gif|webp|svg|ico|pdf|zip|rar|gz|mp4|mp3|avi|mov|wmv|doc|docx|xls|xlsx|ppt|pptx|css|js|json|xml|txt|woff2?|ttf|eot)$",
    re.I,
)


def canonical_host(host: str) -> str:
    host = (host or "").lower()
    return host[4:] if host.startswith("www.") else host


def same_site(url: str, root_host: str) -> bool:
    return canonical_host(urlsplit(url).hostname or "") == canonical_host(root_host)


def clean_link(base: str, href: str) -> str | None:
    href = (href or "").strip()
    if not href or href.startswith(("#", "javascript:", "data:")):
        return None
    absu = urljoin(base, href)
    absu, _ = urldefrag(absu)
    if not absu.startswith(("http://", "https://")):
        return None
    return absu


def _text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def _collect_types(node: Any, out: set[str]) -> None:
    if isinstance(node, dict):
        t = node.get("@type")
        if isinstance(t, str):
            out.add(t)
        elif isinstance(t, list):
            out.update(x for x in t if isinstance(x, str))
        for v in node.values():
            _collect_types(v, out)
    elif isinstance(node, list):
        for v in node:
            _collect_types(v, out)


def parse_page(url: str, html: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    headers = headers or {}
    soup = BeautifulSoup(html, "lxml")
    page_host = urlsplit(url).hostname or ""
    is_https = url.startswith("https://")

    # ---- structured data (before stripping scripts)
    jsonld: list[Any] = []
    jsonld_errors = 0
    for s in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = (s.string or s.get_text() or "").strip()
        if not raw:
            continue
        try:
            jsonld.append(json.loads(raw))
        except json.JSONDecodeError:
            jsonld_errors += 1
    types: set[str] = set()
    _collect_types(jsonld, types)
    for el in soup.find_all(attrs={"itemtype": True}):
        it = el.get("itemtype", "")
        types.add(it.rstrip("/").split("/")[-1])

    raw_html_lower = html.lower()
    script_srcs = " ".join(s.get("src", "") for s in soup.find_all("script")).lower() + " " + raw_html_lower[:400000]
    chat = sorted({v for k, v in CHAT_WIDGETS.items() if k in script_srcs})
    analytics = sorted({v for k, v in ANALYTICS.items() if k in script_srcs})

    # ---- head
    title = _text(soup.title) if soup.title else None
    def meta(name: str, attr: str = "name") -> str | None:
        el = soup.find("meta", attrs={attr: re.compile(f"^{re.escape(name)}$", re.I)})
        return (el.get("content") or "").strip() if el else None

    canonical_el = soup.find("link", rel=lambda v: v and "canonical" in [x.lower() for x in (v if isinstance(v, list) else [v])])
    canonical = urljoin(url, canonical_el["href"]) if canonical_el and canonical_el.get("href") else None
    og = {}
    for m in soup.find_all("meta", attrs={"property": re.compile(r"^og:", re.I)}):
        og[m["property"].lower()] = (m.get("content") or "")[:500]
    twitter_card = meta("twitter:card")
    hreflang = [
        {"lang": l.get("hreflang"), "href": urljoin(url, l.get("href", ""))}
        for l in soup.find_all("link", rel="alternate", hreflang=True)
    ]
    favicon = bool(soup.find("link", rel=lambda v: v and any("icon" in x.lower() for x in (v if isinstance(v, list) else [v]))))
    meta_refresh = meta("refresh", "http-equiv")
    html_el = soup.find("html")
    lang = html_el.get("lang") if html_el else None

    # ---- links (before removing nav/footer – we want site-wide navigation too)
    internal: dict[str, dict] = {}
    external: dict[str, dict] = {}
    tel, mailto, whatsapp, maps_links, social = set(), set(), set(), set(), {}
    booking = set()
    ctas: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        anchor = _text(a)[:120]
        low = href.lower()
        if low.startswith("tel:"):
            tel.add(re.sub(r"[^\d+]", "", href[4:]))
            continue
        if low.startswith("mailto:"):
            mailto.add(href[7:].split("?")[0].lower())
            continue
        if "wa.me/" in low or "api.whatsapp.com" in low or "whatsapp://" in low:
            whatsapp.add(href[:200])
        if "google.com/maps" in low or "goo.gl/maps" in low or "maps.app.goo.gl" in low or "g.page" in low:
            maps_links.add(href[:300])
        for k, v in BOOKING.items():
            if k in low:
                booking.add(v)
        link = clean_link(url, href)
        if not link:
            continue
        rel = [r.lower() for r in (a.get("rel") or [])]
        rec = {"url": link, "anchor": anchor, "nofollow": "nofollow" in rel}
        if same_site(link, page_host):
            internal.setdefault(link, rec)
        else:
            external.setdefault(link, rec)
            for k, v in SOCIAL.items():
                if k in link.lower():
                    social[v] = link
        if anchor and CTA_WORDS.search(anchor) and len(anchor) < 60:
            ctas.append(anchor)
    for b in soup.find_all(["button", "input"]):
        label = _text(b) if b.name == "button" else (b.get("value") or "")
        if b.name == "input" and (b.get("type") or "").lower() not in ("submit", "button"):
            continue
        if label and CTA_WORDS.search(label) and len(label) < 60:
            ctas.append(label.strip())

    iframes = [f.get("src", "") for f in soup.find_all("iframe")]
    maps_embed = any("google.com/maps" in s or "maps.google" in s for s in iframes)
    for s in iframes:
        for k, v in BOOKING.items():
            if k in s.lower():
                booking.add(v)

    # ---- forms
    forms = []
    for f in soup.find_all("form"):
        fields = [
            i for i in f.find_all(["input", "select", "textarea"])
            if (i.get("type") or "text").lower() not in ("hidden", "submit", "button", "image", "reset")
        ]
        action = f.get("action") or ""
        if "search" in (f.get("role") or "").lower() or any((i.get("type") or "") == "search" for i in fields):
            continue
        forms.append({
            "action": action[:200],
            "method": (f.get("method") or "get").lower(),
            "field_count": len(fields),
            "fields": [((i.get("name") or i.get("type") or i.name) or "")[:40] for i in fields][:15],
            "has_consent": bool(re.search(r"consent|privacy|agree", _text(f), re.I)),
        })

    # ---- images
    # Lazy-load plugins duplicate every <img> inside <noscript> and put a data: placeholder in src;
    # count each real image once (by its true source) and ignore 1x1 tracking pixels.
    images = []
    seen_src: set[str] = set()
    for i in soup.find_all("img"):
        if i.find_parent("noscript") is not None:
            continue
        src = i.get("data-lazy-src") or i.get("data-src") or i.get("src") or ""
        if src.startswith("data:"):
            src = i.get("data-lazy-src") or i.get("data-src") or ""
        if (i.get("width") in ("1", "0") and i.get("height") in ("1", "0")):
            continue
        key = urljoin(url, src) if src else f"inline-{len(images)}"
        if key in seen_src:
            continue
        seen_src.add(key)
        images.append((i, key))
    missing_alt = [k for i, k in images if not (i.get("alt") or "").strip()]
    mixed = []
    if is_https:
        loaded_rels = {"stylesheet", "icon", "shortcut", "preload", "modulepreload", "manifest", "apple-touch-icon"}
        for tag, attr in (("img", "src"), ("script", "src"), ("link", "href"), ("iframe", "src"), ("source", "src"),
                          ("video", "src"), ("audio", "src")):
            for el in soup.find_all(tag):
                if tag == "link" and not (set(r.lower() for r in (el.get("rel") or [])) & loaded_rels):
                    continue  # e.g. rel=profile/canonical/alternate are references, not loaded resources
                v = el.get(attr) or ""
                if v.startswith("http://"):
                    mixed.append(v[:200])

    # ---- headings and visible text
    for t in soup(["script", "style", "noscript", "template", "svg"]):
        t.decompose()
    for c in soup.find_all(string=lambda x: isinstance(x, Comment)):
        c.extract()
    headings = []
    for h in soup.find_all(re.compile(r"^h[1-6]$")):
        txt = _text(h)
        if txt:
            headings.append({"level": int(h.name[1]), "text": txt[:200]})
    h1 = [h["text"] for h in headings if h["level"] == 1]
    body = soup.body or soup
    text = _text(body)
    main = soup.find("main") or soup.find("article") or body
    main_text = _text(main)
    words = len(re.findall(r"\w+", main_text))
    question_headings = [h["text"] for h in headings if h["text"].strip().endswith("?")]
    has_details_faq = bool(soup.find("details"))

    trust = {k: bool(rx.search(text)) for k, rx in TRUST_WORDS.items()}
    trust_snippets = {}
    for k, rx in TRUST_WORDS.items():
        m = rx.search(text)
        if m:
            s = max(0, m.start() - 60)
            trust_snippets[k] = text[s:m.end() + 60]

    phones_text = sorted({re.sub(r"[^\d+]", "", p) for p in PHONE_RE.findall(text) if 10 <= len(re.sub(r"\D", "", p)) <= 13})[:10]
    emails_text = sorted({e.lower() for e in EMAIL_RE.findall(text) if not e.lower().endswith((".png", ".jpg", ".webp"))})[:10]
    author = meta("author")
    published = meta("article:published_time", "property")
    modified = meta("article:modified_time", "property")
    address_hint = None
    m = PINCODE_RE.search(text)
    if m:
        s = max(0, m.start() - 140)
        address_hint = text[s:m.end() + 10]

    return {
        "title": title[:600] if title else None,
        "meta_description": (meta("description") or None),
        "canonical": canonical,
        "robots_meta": meta("robots"),
        "x_robots_tag": headers.get("x-robots-tag"),
        "lang": lang,
        "viewport": meta("viewport"),
        "h1": h1[:10],
        "headings": headings[:120],
        "word_count": words,
        "text": text[:60000],
        "main_text": main_text[:20000],
        "links_internal": list(internal.values())[:400],
        "links_external": list(external.values())[:200],
        "images_total": len(images),
        "images_missing_alt": missing_alt[:150],
        "schema_types": sorted(types),
        "jsonld": jsonld[:10],
        "open_graph": og,
        "hreflang": hreflang[:30],
        "content_hash": hashlib.sha256(main_text.encode()).hexdigest(),
        "signals": {
            "jsonld_parse_errors": jsonld_errors,
            "twitter_card": twitter_card,
            "favicon": favicon,
            "meta_refresh": meta_refresh,
            "tel_links": sorted(tel)[:10],
            "mailto_links": sorted(mailto)[:10],
            "whatsapp_links": sorted(whatsapp)[:5],
            "maps_links": sorted(maps_links)[:5],
            "maps_embed": maps_embed,
            "social_profiles": social,
            "booking_tools": sorted(booking),
            "chat_widgets": chat,
            "analytics": analytics,
            "forms": forms[:10],
            "ctas": list(dict.fromkeys(ctas))[:25],
            "question_headings": question_headings[:40],
            "has_details_element": has_details_faq,
            "trust": trust,
            "trust_snippets": trust_snippets,
            "phones_in_text": phones_text,
            "emails_in_text": emails_text,
            "author_meta": author,
            "published_time": published,
            "modified_time": modified,
            "address_hint": address_hint,
            "mixed_content": mixed[:20],
            "images_missing_alt_count": len(missing_alt),
            "iframes": [s[:200] for s in iframes][:10],
            "tables": len(soup.find_all("table")),
            "lists": len(soup.find_all(["ul", "ol"])),
        },
    }
