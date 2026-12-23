"""AI Automation Opportunity agent."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.common import GROUNDING_RULES, business_brief
from app.core.db import SessionLocal
from app.llm.router import LLMUnavailable, structured
from app.models import Service

KEY = "automation"
OppType = Literal["website_chatbot", "customer_support", "lead_qualification", "whatsapp_automation", "instagram_dm",
                  "appointment_booking", "crm_integration", "enquiry_routing", "email_follow_up",
                  "knowledge_assistant", "voice_ai", "custom_agent"]


class Opportunity(BaseModel):
    type: OppType
    title: str
    business_problem: str = Field(description="Grounded in an observed signal")
    observed_signal: str = Field(description="The specific evidence from the audit that motivates this")
    proposed_solution: str
    required_integrations: list[str]
    complexity: Literal["low", "medium", "high"]
    potential_benefit: str = Field(description="Qualitative; no ROI or revenue numbers")
    development_scope: list[str] = Field(description="3-6 scope bullets")


class AutomationPlan(BaseModel):
    opportunities: list[Opportunity] = Field(description="3-6 opportunities, most valuable first")


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    conv = (s.outputs.get("conversion") or {}).get("data", {})
    content = (s.outputs.get("content") or {}).get("data", {})
    await r.status("working", "Mapping enquiry handling gaps to automation opportunities")
    await r.message("conversion", f"Received channel inventory: WhatsApp={conv.get('whatsapp')}, chat={conv.get('chat_widgets')}, booking={conv.get('booking_tools')}.", kind="ack")
    signals = {
        "whatsapp_link": conv.get("whatsapp"), "chat_widgets": conv.get("chat_widgets"), "booking_tools": conv.get("booking_tools"),
        "forms": conv.get("forms"), "ctas_above_fold": conv.get("ctas_above_fold"), "services": [x.get("service") for x in content.get("services", [])][:12],
        "analytics": conv.get("analytics_tags"), "trust": conv.get("trust"),
    }
    plan = None
    async with r.tool("llm_automation_mapping", "opportunity identification") as t:
        try:
            plan, res = await structured(
                AutomationPlan, GROUNDING_RULES + " You are the AI Automation specialist. Each opportunity must cite an observed "
                "signal. Never promise financial returns or quote prices.",
                f"BUSINESS\n{business_brief(s)}\n\nOBSERVED SIGNALS\n{json.dumps(signals, default=str)}",
                tier="fast", ctx=r.llm, purpose="automation opportunities", max_tokens=4000)
            t["summary"] = f"{len(plan.opportunities)} opportunities ({res.provider}:{res.model})"
            model = f"{res.provider}:{res.model}"
        except LLMUnavailable as e:
            t["summary"] = f"LLM unavailable: {str(e)[:120]}"
            await r.warn("AI opportunity mapping unavailable; deriving rule-based opportunities from signals.")
    opps: list[dict] = []
    if plan:
        opps = [o.model_dump() for o in plan.opportunities]
    else:
        model = "rule-based"
        if not conv.get("chat_widgets"):
            opps.append({"type": "website_chatbot", "title": "Website AI assistant", "business_problem": "No live chat or assistant on the site.",
                         "observed_signal": "No chat widget detected on crawled pages.", "proposed_solution": "AI assistant trained on the site's services that captures leads.",
                         "required_integrations": ["Website", "CRM or email"], "complexity": "medium", "potential_benefit": "Answers questions outside office hours and captures contact details.",
                         "development_scope": ["Knowledge base from site content", "Lead capture flow", "Handoff to human", "Analytics"]})
        if not conv.get("booking_tools"):
            opps.append({"type": "appointment_booking", "title": "Self-serve consultation booking", "business_problem": "No scheduler; calls are arranged manually.",
                         "observed_signal": "No booking tool detected.", "proposed_solution": "Calendar booking with automated reminders.",
                         "required_integrations": ["Calendar", "Email/WhatsApp"], "complexity": "low", "potential_benefit": "Fewer back-and-forth messages to schedule calls.",
                         "development_scope": ["Scheduler setup", "Confirmation & reminder flows", "CRM sync"]})
    # attach agency-configured pricing (never AI-invented)
    async with SessionLocal() as db:
        services = (await db.scalars(select(Service).where(Service.workspace_id == s.inv.workspace_id, Service.is_active.is_(True)))).all()
    for o in opps:
        match = next((sv for sv in services if "automation" in (sv.categories or []) and any(w in sv.name.lower() for w in o["type"].split("_"))), None) \
            or next((sv for sv in services if "automation" in (sv.categories or [])), None)
        o["catalogue_service"] = {"id": match.id, "name": match.name, "base_price": float(match.base_price), "pricing_model": match.pricing_model,
                                  "is_sample": match.is_sample} if match else None
        o["pricing_note"] = "From the agency service catalogue (editable)." if match else "Set a price for this in the service catalogue."
        await r.finding(FindingDraft(
            check_id=f"automation_{o['type']}", category="automation", kind="opportunity", title=o["title"],
            description=o["business_problem"], severity="medium" if o["complexity"] != "high" else "low", confidence=0.6,
            affected_url=s.crawl.get("final_root_url"), evidence_type="ai_interpretation" if plan else "verified_check",
            evidence={"type": "signal_mapping", "description": o["observed_signal"], "data": {"integrations": o["required_integrations"], "scope": o["development_scope"]}, "model": model},
            business_impact=o["potential_benefit"], recommended_action=o["proposed_solution"],
            effort={"low": "low", "medium": "medium", "high": "high"}[o["complexity"]]))
    return AgentOutput(summary=f"{len(opps)} automation opportunities identified.", data={"opportunities": opps, "signals": signals},
                       partial=plan is None)
