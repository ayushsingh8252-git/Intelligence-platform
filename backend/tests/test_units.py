"""Unit tests for the deterministic core: HTML parsing, page verification, scoring, pricing, text and LLM routing."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.agents.base import SharedState
from app.agents.content import MISSING_PAGE
from app.agents.strategist import fallback_roadmap, score
from app.core.text import strip_refs
from app.crawler.parse import canonical_host, clean_link, parse_page, same_site
from app.llm import router
from app.reports.service import proposal_totals

PAGE = """<!doctype html><html lang="en"><head>
<title>Acme Plumbing | Vadodara</title>
<meta name="description" content="Emergency plumbers in Vadodara.">
<link rel="canonical" href="https://www.acme.example/">
<meta name="viewport" content="width=device-width">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Plumber","name":"Acme"}</script>
<script type="application/ld+json">{ broken json </script>
</head><body>
<header><a href="/services/drain-cleaning/">Drains</a><a href="https://other.example/x">Partner</a>
<a href="tel:+919876543210">Call</a><a href="mailto:hi@acme.example">Mail</a><a href="https://wa.me/919876543210">WhatsApp</a></header>
<main>
<h1>Emergency plumbing in Vadodara</h1>
<h2>How fast can you arrive?</h2>
<p>We are Google Partners. Read what our clients say below. Call 98765 43210 or email hi@acme.example. Address: Alkapuri 390007.</p>
<img src="/a.jpg" alt="Van">
<img src="/b.jpg">
<img src="/b.jpg">
<img src="data:image/gif;base64,R0lGOD" data-lazy-src="/c.jpg">
<img src="/pixel.gif" width="1" height="1">
<noscript><img src="/b.jpg"></noscript>
<section><h2>Testimonials</h2><p>Great service.</p></section>
<form><input name="a"><input name="b"><button>Book now</button></form>
<details><summary>Do you work weekends?</summary>Yes.</details>
</main></body></html>"""


# ---------------------------------------------------------------- parsing
@pytest.fixture(scope="module")
def parsed():
    return parse_page("https://www.acme.example/", PAGE, {"x-robots-tag": "noarchive"})


def test_parse_basics(parsed):
    assert parsed["title"] == "Acme Plumbing | Vadodara"
    assert parsed["meta_description"] == "Emergency plumbers in Vadodara."
    assert parsed["canonical"] == "https://www.acme.example/"
    assert parsed["lang"] == "en"
    assert parsed["x_robots_tag"] == "noarchive"
    assert parsed["h1"] == ["Emergency plumbing in Vadodara"]
    assert parsed["word_count"] > 20


def test_parse_structured_data_and_errors(parsed):
    assert "Plumber" in parsed["schema_types"]
    assert parsed["signals"]["jsonld_parse_errors"] == 1


def test_parse_links(parsed):
    internal = " ".join(str(x) for x in parsed["links_internal"])
    external = " ".join(str(x) for x in parsed["links_external"])
    assert "/services/drain-cleaning/" in internal
    assert "other.example" in external
    sig = parsed["signals"]
    assert any("919876543210" in t for t in sig["tel_links"])
    assert sig["mailto_links"] and sig["whatsapp_links"]


def test_images_counted_once_without_noscript_duplicates_or_pixels(parsed):
    # a.jpg (alt), b.jpg (no alt, repeated + noscript copy), c.jpg (lazy, no alt); 1x1 pixel ignored
    assert parsed["images_total"] == 3
    missing = [m if isinstance(m, str) else m.get("src", "") for m in parsed["images_missing_alt"]]
    assert len(missing) == 2
    assert any("c.jpg" in m for m in missing), "lazy-loaded source should be preferred over the data: placeholder"


def test_trust_signals_detect_plural_testimonials(parsed):
    trust = parsed["signals"]["trust"]
    assert trust["testimonials"] is True
    assert trust["certifications"] is True


def test_questions_forms_and_ctas(parsed):
    sig = parsed["signals"]
    assert "How fast can you arrive?" in sig["question_headings"]
    assert sig["has_details_element"] is True
    assert sig["forms"], "form should be detected"
    assert any("book" in c.lower() for c in sig["ctas"])


def test_parse_survives_garbage():
    out = parse_page("https://x.example/", "<<<not html at all>>> \x00\x01")
    assert out["title"] is None and out["images_total"] == 0


@pytest.mark.parametrize("a,b,expected", [
    ("https://www.acme.example/x", "acme.example", True),
    ("https://acme.example/x", "www.acme.example", True),
    ("https://blog.acme.example/x", "acme.example", False),
    ("https://evil.example/acme.example", "acme.example", False),
])
def test_same_site(a, b, expected):
    assert same_site(a, canonical_host(b)) is expected


@pytest.mark.parametrize("href,expected", [
    ("/a#frag", "https://acme.example/a"),
    ("mailto:x@y.z", None),
    ("javascript:void(0)", None),
    ("tel:123", None),
])
def test_clean_link(href, expected):
    got = clean_link("https://acme.example/", href)
    assert (got is None) if expected is None else got.startswith(expected)


# ---------------------------------------------------------------- "missing page" verification
def _state(urls):
    s = SharedState(inv=SimpleNamespace())
    s.known_urls = urls
    return s


@pytest.mark.parametrize("topic,expect", [
    ("Social Media Marketing", "/services/social-media-marketing/"),
    ("PPC Services", "/services/pay-per-click/"),
    ("Website Development", "/services/website-development/"),
    ("Underwater Basket Weaving", None),
])
def test_find_known_page(topic, expect):
    s = _state([
        "https://www.site.example/",
        "https://www.site.example/services/social-media-marketing/",
        "https://www.site.example/services/pay-per-click/",
        "https://www.site.example/services/website-development/",
        "https://www.site.example/blog/social-media-marketing-tips-2024/",
    ])
    got = s.find_known_page(topic)
    if expect is None:
        assert got is None
    else:
        assert got and got.endswith(expect), got


@pytest.mark.parametrize("title,topic", [
    ("Missing Dedicated Page for Website Development", "Website Development"),
    ("No landing pages for Ahmedabad", "Ahmedabad"),
    ("Lack of service page about PPC", "PPC"),
])
def test_missing_page_regex(title, topic):
    m = MISSING_PAGE.search(title)
    assert m and m.group("topic").strip() == topic


def test_missing_page_regex_ignores_other_titles():
    assert MISSING_PAGE.search("Thin content on About Us page") is None


# ---------------------------------------------------------------- scoring & roadmap
def test_score_monotonic_in_severity_and_bounded():
    base = {"category": "technical_seo", "effort": "low", "confidence": 0.9}
    vals = [score({**base, "severity": s})[0] for s in ("info", "low", "medium", "high", "critical")]
    assert vals == sorted(vals)
    assert all(0 <= v <= 100 for v in vals)


def test_score_penalises_effort_and_low_confidence():
    f = {"category": "content", "severity": "high", "confidence": 0.9}
    assert score({**f, "effort": "low"})[0] > score({**f, "effort": "high"})[0]
    assert score({**f, "effort": "low"})[0] > score({**f, "effort": "low", "confidence": 0.3})[0]


def test_fallback_roadmap_phases():
    fs = [
        {"id": "a", "severity": "high", "effort": "low", "priority_score": 60, "category": "technical_seo", "title": "Quick win"},
        {"id": "b", "severity": "medium", "effort": "low", "priority_score": 10, "category": "content", "title": "Small"},
        {"id": "c", "severity": "medium", "effort": "medium", "priority_score": 20, "category": "aeo", "title": "Mid"},
        {"id": "d", "severity": "low", "effort": "high", "priority_score": 5, "category": "geo", "title": "Big"},
        {"id": "e", "severity": "info", "effort": "low", "priority_score": 99, "category": "geo", "title": "Info only"},
    ]
    phases = {r["phase"]: r for r in fallback_roadmap(fs)}
    assert set(phases) == {"immediate", "short", "medium", "long"}
    assert phases["immediate"]["finding_ids"] == ["a"]
    assert all("e" not in r["finding_ids"] for r in phases.values()), "info findings never enter the roadmap"


# ---------------------------------------------------------------- proposal pricing
def _item(price, qty=1, model="one_time", maint=0):
    return SimpleNamespace(unit_price=price, quantity=qty, pricing_model=model, maintenance_fee=maint)


def test_proposal_totals_with_discount_and_tax():
    p = SimpleNamespace(discount_pct=10, tax_rate=18)
    t = proposal_totals(p, [_item(50000), _item(15000, 1, "monthly"), _item(2000, 3, maint=500)])
    assert t["one_time"] == 56000 and t["monthly"] == 15000 and t["maintenance"] == 500
    assert t["subtotal"] == 71000 and t["discount"] == 7100 and t["taxable"] == 63900
    assert t["tax"] == round(63900 * 0.18, 2) and t["total"] == round(63900 * 1.18, 2)
    assert t["monthly_after_discount"] == 13500


def test_proposal_totals_empty():
    t = proposal_totals(SimpleNamespace(discount_pct=0, tax_rate=0), [])
    assert t["total"] == 0 and t["subtotal"] == 0


# ---------------------------------------------------------------- text
def test_strip_refs():
    s = "Links [50b73c8acd17493fb87c53e403ab25a2] and chains [bc2c495fff354119b58e160b7ab0032d, 774f792eb3a44fa2859cbe70d4875149]. Done."
    assert strip_refs(s) == "Links and chains. Done."
    assert strip_refs("Keep [this] and [abc]") == "Keep [this] and [abc]"
    assert strip_refs(None) is None


# ---------------------------------------------------------------- LLM router
@pytest.fixture
def fake_llm(monkeypatch):
    """Replace provider calls. `behaviour[model]` is a list of outcomes consumed in order (last one repeats)."""
    calls: list[str] = []
    behaviour: dict[str, list[str]] = {}

    def fake(provider):
        async def _call(model, *a, **k):
            key = f"{provider}:{model}"
            calls.append(key)
            seq = behaviour.get(key, ["ok"])
            b = seq.pop(0) if len(seq) > 1 else seq[0]
            if b == "rate":
                raise router.RateLimited(30)
            if b == "error":
                raise RuntimeError("HTTP 500 boom")
            if b == "empty":
                return router.LLMResult(text="  ", provider=provider, model=model)
            return router.LLMResult(text='{"answer": "yes"}' if b == "ok" else b, provider=provider, model=model)
        return _call

    async def no_record(*a, **k):
        return None

    monkeypatch.setattr(router, "_groq", fake("groq"))
    monkeypatch.setattr(router, "_gemini", fake("gemini"))
    monkeypatch.setattr(router, "provider_configured", lambda p: True)
    monkeypatch.setattr(router, "_record", no_record)
    router._cooldowns.clear()
    yield calls, behaviour
    router._cooldowns.clear()


CHAIN = [("gemini", "m1"), ("groq", "m2"), ("gemini", "m3")]


async def test_router_falls_back_on_rate_limit_and_sets_cooldown(fake_llm):
    calls, beh = fake_llm
    beh["gemini:m1"] = ["rate"]
    res = await router.complete("s", "u", models=CHAIN, wait_budget_s=0)
    assert (res.provider, res.model) == ("groq", "m2")
    assert calls == ["gemini:m1", "groq:m2"]
    assert router._cooldowns["gemini:m1"] > 0
    calls.clear()
    await router.complete("s", "u", models=CHAIN, wait_budget_s=0)
    assert calls == ["groq:m2"], "a cooling-down model must be skipped"


async def test_router_skips_errors_and_empty_completions(fake_llm):
    _, beh = fake_llm
    beh["gemini:m1"] = ["error"]
    beh["groq:m2"] = ["empty"]
    res = await router.complete("s", "u", models=CHAIN, wait_budget_s=0)
    assert res.model == "m3"


async def test_router_raises_when_everything_fails(fake_llm):
    _, beh = fake_llm
    for k in ("gemini:m1", "groq:m2", "gemini:m3"):
        beh[k] = ["rate"]
    with pytest.raises(router.LLMUnavailable):
        await router.complete("s", "u", models=CHAIN, wait_budget_s=0)


async def test_router_without_configured_provider(monkeypatch):
    monkeypatch.setattr(router, "provider_configured", lambda p: False)
    with pytest.raises(router.LLMUnavailable, match="No LLM provider"):
        await router.complete("s", "u", models=CHAIN, wait_budget_s=0)


async def test_grounded_calls_only_use_gemini(fake_llm):
    calls, _ = fake_llm
    await router.complete("s", "u", models=[("groq", "g"), ("gemini", "x")], grounded=True, wait_budget_s=0)
    assert calls == ["gemini:x"]


async def test_structured_repairs_invalid_json(fake_llm, monkeypatch):
    from pydantic import BaseModel

    class Out(BaseModel):
        answer: str

    calls, beh = fake_llm
    monkeypatch.setattr(router, "chain_for", lambda tier: [("groq", "m2")])
    beh["groq:m2"] = ["Sure! here you go, but no JSON", "ok"]
    out, res = await router.structured(Out, "sys", "user", wait_budget_s=0)
    assert out.answer == "yes"
    assert calls == ["groq:m2", "groq:m2"], "one original call and one repair call"


@pytest.mark.parametrize("text", [
    '{"a": 1}',
    '```json\n{"a": 1}\n```',
    'Here is the JSON: {"a": 1} hope it helps',
])
def test_extract_json(text):
    assert router._extract_json(text) == {"a": 1}


def test_parse_chain():
    assert router.parse_chain("gemini:a, groq:openai/gpt-oss-20b ,bad") == [("gemini", "a"), ("groq", "openai/gpt-oss-20b")]


def test_robots_disallow_all_is_linear_and_correct():
    import time
    from app.crawler.crawler import robots_disallows_all
    assert robots_disallows_all("User-agent: *\nDisallow: /\n")
    assert robots_disallows_all("User-agent: Googlebot\nUser-agent: *\r\nDisallow: / # all\r\n")
    assert not robots_disallows_all("User-agent: *\nDisallow: /admin\n")
    assert not robots_disallows_all("User-agent: Bad\nDisallow: /\n\nUser-agent: *\nDisallow:\n")
    # the old regex backtracked exponentially on long groups without a match (hung the worker)
    big = "User-agent: *\n" + "Disallow: /x\nAllow: /y\n" * 4000 + "Sitemap: https://a.example/s.xml\n"
    t = time.perf_counter()
    assert not robots_disallows_all(big)
    assert time.perf_counter() - t < 0.5
