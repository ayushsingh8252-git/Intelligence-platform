"""Conversion Intelligence agent: uses the real browser inspection (rendered DOM) + crawl signals."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.common import GROUNDING_RULES, AIFinding, business_brief, save_ai_findings
from app.llm.router import LLMUnavailable, structured

KEY = "conversion"


class MessagingReview(BaseModel):
    headline_clarity: str = Field(description="clear | partially_clear | unclear")
    value_proposition: str = Field(description="The value proposition as stated above the fold, quoted or paraphrased from evidence")
    findings: list[AIFinding] = Field(description="2-5 conversion findings about messaging and CTAs")


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    html = s.html_pages()
    home_b = s.browser.get("home") or {}
    mobile = s.browser.get("mobile") or {}
    root = s.crawl.get("final_root_url") or s.inv.url
    await r.status("working", "Reviewing enquiry paths, CTAs, forms and trust signals from the rendered pages")
    if home_b:
        await r.message("crawler", "Received rendered homepage inspection (CTAs, forms, viewport metrics) from the browser session.", kind="ack")
    else:
        await r.warn("No browser inspection data; falling back to server HTML signals only.")
    rend = home_b.get("rendered") or {}
    ctas = rend.get("ctas") or []
    above = [c for c in ctas if c.get("above_fold")]
    sigs = [p.get("signals") or {} for p in html]
    home_sig = (html[0].get("signals") or {}) if html else {}

    if home_b and not above:
        await r.finding(FindingDraft(check_id="no_cta_above_fold", category="conversion", title="No clear call-to-action visible above the fold on the homepage",
            severity="high", confidence=0.8, affected_url=root,
            evidence={"type": "browser_render", "description": "Rendered 1280×800 viewport: no visible link/button matching enquiry or contact wording above the fold.", "data": {"ctas_found_below": [c["text"] for c in ctas[:6]], "screenshot_id": home_b.get("screenshot_id")}},
            business_impact="Visitors who are ready to act must scroll or search for the next step.",
            recommended_action="Place one primary CTA (e.g. 'Get a free audit') in the hero, with a secondary contact option.", effort="low"))
    elif len({c["text"].lower() for c in above}) > 6:
        await r.finding(FindingDraft(check_id="too_many_ctas", category="conversion", title=f"{len({c['text'].lower() for c in above})} competing CTAs above the fold",
            severity="low", confidence=0.7, affected_url=root,
            evidence={"type": "browser_render", "description": "Distinct CTA labels in the first viewport.", "data": {"ctas": sorted({c['text'] for c in above})[:12], "screenshot_id": home_b.get("screenshot_id")}},
            business_impact="Too many choices dilute the primary action.", recommended_action="Lead with one primary CTA; demote the rest.", effort="low"))

    m_r = mobile.get("rendered") or {}
    if mobile and m_r:
        if m_r.get("horizontal_overflow"):
            await r.finding(FindingDraft(check_id="mobile_overflow", category="conversion", title="Homepage scrolls horizontally on a 390px mobile viewport",
                severity="medium", confidence=0.85, affected_url=root,
                evidence={"type": "browser_render", "description": "documentElement.scrollWidth exceeded the viewport width.", "data": {"screenshot_id": mobile.get("screenshot_id")}},
                business_impact="Sideways scrolling feels broken on phones.", recommended_action="Find the overflowing element and constrain its width.", effort="low"))
        if not m_r.get("tel_above_fold") and any(sg.get("tel_links") for sg in sigs):
            await r.finding(FindingDraft(check_id="mobile_no_call_above_fold", category="conversion", kind="opportunity",
                title="Click-to-call is not visible in the first mobile screen", severity="low", confidence=0.8, affected_url=root,
                evidence={"type": "browser_render", "description": "No visible tel: link within the first 844px at 390px width.", "data": {"screenshot_id": mobile.get("screenshot_id")}},
                business_impact="Mobile visitors who prefer calling must scroll to find the number.", recommended_action="Add a tap-to-call button in the mobile header.", effort="low"))
        if (m_r.get("small_tap_targets") or 0) > 10:
            await r.finding(FindingDraft(check_id="small_tap_targets", category="conversion", title=f"{m_r['small_tap_targets']} tap targets smaller than 24px on mobile",
                severity="low", confidence=0.75, affected_url=root,
                evidence={"type": "browser_render", "description": "Visible links/buttons with width or height under 24 CSS px at 390px width.", "data": {"clickables": m_r.get("clickable_count")}},
                business_impact="Small targets cause mis-taps.", recommended_action="Increase padding on navigation and footer links.", effort="low"))

    # forms
    form_pages = [(p["url"], f) for p in html for f in (p.get("signals") or {}).get("forms", []) if f["field_count"] >= 2]
    long_forms = [(u, f) for u, f in form_pages if f["field_count"] > 7]
    if not form_pages:
        await r.finding(FindingDraft(check_id="no_enquiry_form", category="conversion", title="No enquiry form found on crawled pages",
            severity="medium", confidence=0.75, affected_url=root,
            evidence={"type": "html_check", "description": "No <form> with 2+ user fields."},
            business_impact="Visitors who do not want to call or email have no low-friction way to enquire.", recommended_action="Add a short enquiry form (name, contact, need).", effort="low"))
    if long_forms:
        await r.finding(FindingDraft(check_id="long_forms", category="conversion", title=f"Enquiry form(s) with more than 7 fields",
            severity="low", confidence=0.85, affected_url=long_forms[0][0], affected_urls=sorted({u for u, _ in long_forms}),
            evidence={"type": "html_check", "description": "Visible input/select/textarea count per form.", "data": {"forms": [{"url": u, "fields": f["field_count"], "names": f["fields"]} for u, f in long_forms[:5]]}},
            business_impact="Each extra field reduces completion; qualification can happen after first contact.", recommended_action="Trim to essential fields; move qualification to follow-up.", effort="low"))
    many_forms_home = len(home_sig.get("forms") or [])
    if many_forms_home >= 4:
        await r.finding(FindingDraft(check_id="many_forms_home", category="conversion", title=f"{many_forms_home} separate forms in the homepage HTML",
            severity="info", confidence=0.7, affected_url=root,
            evidence={"type": "html_check", "description": "Includes hidden popups/modals present in markup.", "data": {"forms": home_sig.get("forms")}},
            business_impact="Multiple forms can split tracking and confuse which enquiry path is primary.", recommended_action="Consolidate to one tracked primary form and a popup at most.", effort="low"))

    # channels and trust
    has_wa = any(sg.get("whatsapp_links") for sg in sigs)
    chat = sorted({w for sg in sigs for w in sg.get("chat_widgets", [])})
    booking = sorted({w for sg in sigs for w in sg.get("booking_tools", [])})
    trust = {k: any((sg.get("trust") or {}).get(k) for sg in sigs) for k in ("testimonials", "case_studies", "certifications", "client_count", "years_experience")}
    if not trust["case_studies"]:
        await r.finding(FindingDraft(check_id="no_case_studies", category="conversion", kind="opportunity", title="No case studies or results-led proof found",
            severity="medium", confidence=0.7, affected_url=root,
            evidence={"type": "text_scan", "description": f"No case-study / success-story wording on {len(html)} crawled pages.", "data": trust},
            business_impact="Service buyers look for proof of outcomes before enquiring.", recommended_action="Publish 2–3 short case studies with the client's problem, work done and verifiable results.", effort="medium"))
    if not trust["testimonials"]:
        await r.finding(FindingDraft(check_id="no_testimonials", category="conversion", kind="opportunity", title="No testimonials found on crawled pages",
            severity="low", confidence=0.7, affected_url=root,
            evidence={"type": "text_scan", "description": "No testimonial/review wording detected.", "data": trust},
            business_impact="Social proof reduces perceived risk.", recommended_action="Add attributed testimonials near CTAs.", effort="low"))
    if not booking:
        await r.finding(FindingDraft(check_id="no_booking", category="conversion", kind="opportunity", title="No self-serve booking option",
            severity="low", confidence=0.75, affected_url=root,
            evidence={"type": "script_scan", "description": "No Calendly/Cal.com/Acuity/etc. links, iframes or scripts detected."},
            business_impact="Prospects must wait for a reply to schedule a call.", recommended_action="Offer a 'Book a consultation' scheduler.", effort="low"))

    review = None
    model = None
    async with r.tool("llm_messaging_review", "hero messaging and CTA clarity") as t:
        try:
            review, res = await structured(
                MessagingReview, GROUNDING_RULES + " You are the Conversion specialist. Do not claim conversion rates without analytics.",
                f"BUSINESS\n{business_brief(s)}\n\nHOMEPAGE ({root})\nTITLE: {html[0].get('title') if html else ''}\n"
                f"RENDERED H1: {rend.get('h1')}\nHERO TEXT (first viewport): {rend.get('hero_text') or ''}\n"
                f"CTAS ABOVE FOLD: {[c['text'] for c in above][:12]}\nALL CTAS: {[c['text'] for c in ctas][:20]}\n"
                f"CHANNELS: whatsapp={has_wa}, chat={chat}, booking={booking}, forms={len(form_pages)}\nTRUST: {trust}",
                tier="fast", ctx=r.llm, purpose="conversion messaging", max_tokens=3000)
            model = f"{res.provider}:{res.model}"
            t["summary"] = f"Headline clarity: {review.headline_clarity} ({model})"
        except LLMUnavailable as e:
            t["summary"] = f"LLM unavailable: {str(e)[:120]}"
            await r.warn("AI messaging review skipped: no model available.")
    if review:
        await save_ai_findings(r, s, review.findings, "conversion", "cvr_ai", model or "")

    return AgentOutput(
        summary=f"{len(above)} CTAs above the fold, {len(form_pages)} forms, WhatsApp={'yes' if has_wa else 'no'}, chat={'yes' if chat else 'no'}.",
        data={"ctas_above_fold": [c["text"] for c in above][:12], "forms": len(form_pages), "whatsapp": has_wa,
              "chat_widgets": chat, "booking_tools": booking, "trust": trust,
              "headline_clarity": review.headline_clarity if review else None,
              "value_proposition": review.value_proposition if review else None,
              "analytics_tags": sorted({a for sg in sigs for a in sg.get("analytics", [])}),
              "note": "Conversion rates are not measured; analytics access is not connected."},
        pages_checked=len(html), partial=review is None,
    )
