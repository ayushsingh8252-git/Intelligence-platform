"""Public surface: landing page, auth pages, route guards, 404 and the mobile layout."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from conftest import WEB


def test_landing_renders_and_ctas_work(anon: Page):
    anon.goto(WEB + "/")
    expect(anon.get_by_role("heading", level=1)).to_contain_text("Know what holds your clients back")
    # the showcase is honest about where its numbers come from
    expect(anon.get_by_text("Real output from an investigation of seowebplanet.com")).to_be_visible()
    tabs = anon.get_by_role("tab")
    expect(tabs).to_have_count(3)
    tabs.nth(1).click()
    expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")
    expect(tabs.nth(0)).to_have_attribute("aria-selected", "false")
    # FAQ items open
    first = anon.locator("#faq details").first
    first.locator("summary").click()
    expect(first).to_have_attribute("open", "")
    # primary CTA: paste a URL -> register, carrying the site to investigate after sign-up; secondary -> login
    anon.get_by_label("Website to investigate").first.fill("example.com")
    anon.get_by_label("Website to investigate").first.press("Enter")
    expect(anon).to_have_url(re.compile(r"/register\?next=.*example\.com"))
    anon.go_back()
    anon.get_by_role("link", name=re.compile(r"^Log in$")).first.click()
    expect(anon).to_have_url(re.compile(r"/login"))


def test_landing_has_no_dead_internal_links(anon: Page):
    anon.goto(WEB + "/")
    hrefs = set(anon.eval_on_selector_all("a[href^='/']", "els => els.map(e => e.getAttribute('href'))"))
    assert hrefs, "no internal links found"
    for h in sorted(hrefs):
        path = h.split("#")[0] or "/"
        r = anon.request.get(WEB + path)
        assert r.status in (200, 307, 308), (h, r.status)


def test_app_routes_redirect_to_login_when_signed_out(anon: Page):
    for path in ("/dashboard", "/investigations", "/findings", "/settings"):
        anon.goto(WEB + path)
        expect(anon).to_have_url(re.compile(r"/login"), timeout=15000)
    expect(anon.get_by_role("heading", level=1)).to_be_visible()


def test_login_rejects_bad_credentials(anon: Page):
    anon.goto(WEB + "/login")
    anon.get_by_label("Email").fill("nobody@example.com")
    anon.locator("input[type=password]").fill("wrong-password-123")
    anon.locator("button[type=submit]").click()
    expect(anon.get_by_text(re.compile(r"invalid|incorrect", re.I))).to_be_visible(timeout=10000)
    expect(anon).to_have_url(re.compile(r"/login"))


def test_register_validates_password_strength(anon: Page):
    anon.goto(WEB + "/register")
    anon.get_by_label("Password").fill("short")
    expect(anon.get_by_text("At least 10 characters, with letters and numbers.").first).to_be_visible()


def test_unknown_route_shows_branded_404(anon: Page):
    r = anon.goto(WEB + "/this-page-does-not-exist")
    assert r is not None and r.status == 404
    expect(anon.get_by_role("heading", level=1)).to_be_visible()
    expect(anon.get_by_role("link").first).to_be_visible()


def test_invalid_share_link_is_handled(anon: Page):
    anon.goto(WEB + "/share/not-a-real-token")
    expect(anon.get_by_text(re.compile(r"invalid|expired|revoked", re.I)).first).to_be_visible(timeout=15000)


def test_landing_mobile_layout_has_no_horizontal_overflow(browser, console):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page = console.attach(ctx.new_page())
    for path in ("/", "/login", "/register"):
        page.goto(WEB + path)
        page.wait_for_load_state("networkidle")
        overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, (path, overflow)
    ctx.close()
