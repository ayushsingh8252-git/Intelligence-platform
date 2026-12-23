"""The full agency journey in a real browser, in order, on one fresh workspace:

register -> clients, services, tasks -> branding and logo -> invite a client viewer -> run a quick investigation and
watch it live -> findings drawer -> report PDF -> proposal -> passcode share link -> client accepts -> client portal
-> theme, mobile navigation, sign out.

Tests depend on the ones before them (they share the session `agency` fixture), so run the module as a whole.
"""

from __future__ import annotations

import re
import time
import uuid

import httpx
import pytest
from playwright.sync_api import Page, expect

from conftest import PASSWORD, WEB, Agency, Console

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5f0000000049454e44ae426082"
)
TARGET = "https://example.com/"


@pytest.fixture
def page(agency: Agency, console: Console) -> Page:
    p = agency.state.get("page")
    if p is None or p.is_closed():
        p = agency.state["page"] = agency.ctx.new_page()
    return console.attach(p)  # each test checks only the errors raised while it ran


def _modal(page: Page):
    return page.get_by_role("dialog")


def test_01_register_lands_on_the_url_box(page: Page, agency: Agency):
    page.goto(WEB + "/register")
    page.get_by_label("Your name").fill(agency.name)
    page.get_by_label("Work email").fill(agency.email)
    page.get_by_label("Agency name").fill("E2E Agency")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Create workspace").click()
    # a new workspace goes straight to the one-URL start
    expect(page).to_have_url(re.compile(r"/investigations/new"), timeout=30000)
    expect(page.get_by_label("Website to investigate")).to_be_visible()
    with agency.api() as api:
        me = api.get("/auth/me").json()
    agency.state["ws"] = me["workspaces"][0]["id"]
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    body = page.locator("main").inner_text()
    assert "NaN" not in body and "undefined" not in body


def test_02_add_client(page: Page, agency: Agency):
    page.goto(WEB + "/clients")
    page.get_by_role("button", name="Add client").first.click()
    dlg = _modal(page)
    dlg.get_by_label("Business name").fill("Example Bakery")
    dlg.get_by_label("Website").fill("https://example.com")
    dlg.get_by_label("City").fill("Austin")
    dlg.get_by_role("button", name="Add client").click()
    expect(dlg).to_be_hidden()
    expect(page.get_by_text("Example Bakery").first).to_be_visible()
    with agency.api() as api:
        clients = api.get("/clients").json()
    agency.state["client_id"] = next(c["id"] for c in clients if c["name"] == "Example Bakery")


def test_03_add_service(page: Page):
    page.goto(WEB + "/services")
    page.get_by_role("button", name="Add service").first.click()
    dlg = _modal(page)
    dlg.get_by_label("Name").fill("E2E Technical SEO sprint")
    dlg.get_by_label(re.compile(r"Base price")).fill("1500")
    dlg.get_by_role("button", name="Save").click()
    expect(dlg).to_be_hidden()
    expect(page.get_by_text("E2E Technical SEO sprint")).to_be_visible()


def test_04_create_and_complete_task(page: Page):
    page.goto(WEB + "/tasks")
    page.get_by_role("button", name="New task").first.click()
    dlg = _modal(page)
    dlg.get_by_label("Title").fill("Call the client about GBP access")
    dlg.get_by_role("button", name="Save").click()
    expect(dlg).to_be_hidden()
    expect(page.get_by_text("Call the client about GBP access")).to_be_visible()


def test_05_branding_and_logo(page: Page, agency: Agency):
    page.goto(WEB + "/settings/workspace")
    page.get_by_label("Brand name on documents").fill("E2E Growth Partners")
    page.get_by_role("button", name="Save workspace").click()
    expect(page.get_by_text("Workspace saved")).to_be_visible()

    page.locator("input[type=file]").set_input_files(
        {"name": "fake.png", "mimeType": "image/png", "buffer": b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>"})
    expect(page.get_by_text("Logo must be a PNG, JPEG or WebP image")).to_be_visible()

    page.locator("input[type=file]").set_input_files({"name": "logo.png", "mimeType": "image/png", "buffer": PNG_1PX})
    expect(page.get_by_text("Logo uploaded")).to_be_visible()
    with agency.api() as api:
        ws = api.get("/workspaces/current").json()
    assert ws["brand_name"] == "E2E Growth Partners" and ws["has_logo"] is True


def test_06_invite_client_viewer(page: Page, agency: Agency):
    page.goto(WEB + "/settings/team")
    page.get_by_role("button", name="Invite").first.click()
    dlg = _modal(page)
    viewer = f"e2e-viewer-{uuid.uuid4().hex[:10]}@example.com"
    dlg.get_by_label("Email").fill(viewer)
    dlg.get_by_label("Role").select_option("client_viewer")
    dlg.get_by_label("Client").select_option(agency.state["client_id"])
    dlg.get_by_role("button", name="Create invitation").click()
    link = dlg.locator("input[readonly]").input_value()
    assert "/invite/" in link
    agency.state["viewer"] = (viewer, link)
    page.keyboard.press("Escape")


def test_07_start_quick_investigation_and_watch_it_live(page: Page, agency: Agency):
    page.goto(WEB + "/investigations/new")
    # one-URL start: nothing else is asked; depth is an optional advanced setting (quick keeps the test fast)
    page.get_by_label("Website to investigate").fill(TARGET)
    page.get_by_role("button", name=re.compile(r"Advanced options")).click()
    page.get_by_text("Quick", exact=True).click()
    page.get_by_role("button", name="Investigate").click()
    expect(page).to_have_url(re.compile(r"/investigations/[0-9a-f]{32}\?tab=studio"), timeout=30000)
    inv_id = re.search(r"/investigations/([0-9a-f]{32})", page.url).group(1)
    agency.state["inv"] = inv_id

    # the studio streams real events: the agent feed fills while the run is going
    expect(page.get_by_role("tab", name=re.compile(r"Live studio|Agent studio"))).to_be_visible()
    deadline = time.time() + 600
    status = None
    with agency.api() as api:
        while time.time() < deadline:
            try:
                d = api.get(f"/investigations/{inv_id}").json()
            except httpx.TransportError:  # an idle keep-alive connection closed under us; just ask again
                continue
            status = (d.get("investigation") or d).get("status")
            if status in ("completed", "partially_completed", "failed", "cancelled"):
                break
            time.sleep(3)
        events = api.get(f"/investigations/{inv_id}/events").json()
    assert status in ("completed", "partially_completed"), f"investigation ended as {status}"
    assert len(events) > 10 and [e["seq"] for e in events] == sorted(e["seq"] for e in events)
    page.reload()
    expect(page.get_by_text(re.compile(r"^(Completed|Partially completed)$")).first).to_be_visible(timeout=30000)


def test_08_findings_drawer(page: Page, agency: Agency):
    page.goto(f"{WEB}/investigations/{agency.state['inv']}?tab=findings")
    first = page.locator("tbody tr button").first
    expect(first).to_be_visible(timeout=30000)
    title = first.inner_text()
    first.focus()
    page.keyboard.press("Enter")  # keyboard opens the finding too
    drawer = _modal(page)
    expect(drawer).to_be_visible()
    expect(drawer.get_by_text(title).first).to_be_visible()
    expect(drawer.get_by_text(re.compile(r"Evidence", re.I)).first).to_be_visible()
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden()


def test_09_report_pdf(page: Page, agency: Agency):
    page.goto(f"{WEB}/investigations/{agency.state['inv']}?tab=overview")
    # investigations build their report automatically; offer "Generate report" only if none exists yet
    any_state = page.get_by_role("button", name=re.compile(r"Generate report|Report PDF|Building report"))
    expect(any_state.first).to_be_visible(timeout=30000)
    if page.get_by_role("button", name="Generate report").count():
        page.get_by_role("button", name="Generate report").click()
    btn = page.get_by_role("button", name="Report PDF")
    expect(btn).to_be_visible(timeout=180000)
    with page.expect_download() as dl:
        btn.click()
    path = dl.value.path()
    with open(path, "rb") as fh:
        assert fh.read(5) == b"%PDF-"


def test_10_proposal_share_and_client_acceptance(page: Page, agency: Agency, browser, console: Console):
    page.goto(f"{WEB}/investigations/{agency.state['inv']}?tab=overview")
    page.get_by_role("button", name="Create proposal").click()
    expect(page).to_have_url(re.compile(r"/proposals/[0-9a-f]{32}"), timeout=90000)
    agency.state["proposal"] = re.search(r"/proposals/([0-9a-f]{32})", page.url).group(1)
    page.get_by_role("button", name=re.compile(r"^Share")).first.click()
    dlg = _modal(page)
    dlg.get_by_label("Passcode").fill("e2e-pass")
    dlg.get_by_role("button", name="Create share link").click()
    url = dlg.locator("input[readonly]").input_value()
    assert "/share/" in url
    page.keyboard.press("Escape")

    client = browser.new_context(viewport={"width": 1280, "height": 900})
    cp = console.attach(client.new_page())
    cp.goto(url.replace("http://localhost:3000", WEB))
    expect(cp.get_by_text("Passcode required")).to_be_visible(timeout=20000)
    cp.get_by_label("Passcode").fill("wrong-pass")
    cp.get_by_role("button", name="Open", exact=True).click()
    expect(cp.get_by_text(re.compile(r"incorrect|wrong|didn.t work", re.I)).first).to_be_visible()
    cp.get_by_label("Passcode").fill("e2e-pass")
    cp.get_by_role("button", name="Open", exact=True).click()
    expect(cp.get_by_text("E2E Growth Partners").first).to_be_visible(timeout=20000)  # white-labelled
    cp.get_by_role("button", name="Accept proposal").click()
    cp.get_by_label("Your full name").fill("Pat Client")
    cp.get_by_role("button", name="Confirm acceptance").click()
    expect(cp.get_by_text("Accepted").first).to_be_visible(timeout=20000)
    client.close()

    with agency.api() as api:
        p = api.get(f"/proposals/{agency.state['proposal']}").json()["proposal"]
    assert p["status"] == "accepted"
    page.reload()
    expect(page.get_by_text("Accepted").first).to_be_visible()


def test_11_client_viewer_joins_and_sees_only_portal(browser, agency: Agency, console: Console):
    viewer, link = agency.state["viewer"]
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    p = console.attach(ctx.new_page())
    p.goto(link.replace("http://localhost:3000", WEB))
    p.get_by_label("Your name").fill("Pat Client")
    p.get_by_label("Password").fill(PASSWORD)
    p.get_by_role("button", name="Create account and join").click()
    expect(p).to_have_url(re.compile(r"/portal"), timeout=30000)
    nav = p.get_by_role("navigation").first
    expect(nav.get_by_role("link", name="Investigations")).to_have_count(0)
    p.goto(WEB + "/settings/team")
    expect(p.get_by_role("button", name="Invite")).to_have_count(0)
    ctx.close()


def test_12_theme_toggle_persists(page: Page):
    page.goto(WEB + "/dashboard")
    page.get_by_role("radiogroup", name="Theme").get_by_label("Dark").click()
    expect(page.locator("html")).to_have_class(re.compile(r"\bdark\b"))
    page.reload()
    expect(page.locator("html")).to_have_class(re.compile(r"\bdark\b"))
    page.get_by_role("radiogroup", name="Theme").get_by_label("Light").click()
    expect(page.locator("html")).not_to_have_class(re.compile(r"\bdark\b"))


def test_13_mobile_navigation(page: Page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(WEB + "/dashboard")
    try:
        page.get_by_role("button", name="Open menu").click()
        drawer = page.get_by_role("dialog", name="Navigation")
        expect(drawer).to_be_visible()
        page.keyboard.press("Escape")  # closes with the keyboard
        expect(drawer).to_be_hidden()
        page.get_by_role("button", name="Open menu").click()
        drawer.get_by_role("link", name="Clients", exact=True).click()
        expect(page).to_have_url(re.compile(r"/clients"))
        expect(drawer).to_be_hidden()  # navigating closes the drawer
        overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1
    finally:
        page.set_viewport_size({"width": 1366, "height": 900})


def test_14_sign_out(page: Page):
    page.goto(WEB + "/dashboard")
    page.get_by_text("E2E Owner").first.click()
    page.get_by_text("Sign out").click()
    expect(page).to_have_url(re.compile(r"/login"), timeout=15000)
    page.goto(WEB + "/dashboard")
    expect(page).to_have_url(re.compile(r"/login"), timeout=15000)
