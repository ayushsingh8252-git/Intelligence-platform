"""Default service catalogue for a new workspace.

Prices are SAMPLE values flagged `is_sample=True` and shown as "Sample pricing — edit before sending".
The agency must review and approve all pricing; nothing here is presented to clients as final.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Service, Workspace

DEFAULT_SERVICES = [
    {"name": "Technical SEO implementation", "categories": ["technical_seo", "performance", "security"], "base_price": 45000,
     "pricing_model": "one_time", "delivery_time": "2–3 weeks", "maintenance_fee": 8000,
     "description": "Fix crawlability, indexability, metadata, redirects, structured data and performance issues identified in the audit.",
     "scope": "Implementation of audit fixes on up to 50 templates/pages; re-crawl verification.",
     "deliverables": ["Prioritised fix list", "Implemented fixes", "Structured data", "Post-fix verification crawl"]},
    {"name": "On-page SEO & content optimisation", "categories": ["onpage_seo", "content"], "base_price": 30000,
     "pricing_model": "monthly", "delivery_time": "Ongoing (monthly)", "maintenance_fee": None,
     "description": "Service-page rewrites, new landing pages and internal linking aligned to search intent.",
     "scope": "Up to 6 page optimisations or new pages per month.",
     "deliverables": ["Content briefs", "Optimised pages", "Internal linking plan", "Monthly progress report"]},
    {"name": "AEO content optimisation", "categories": ["aeo"], "base_price": 25000, "pricing_model": "one_time",
     "delivery_time": "3 weeks", "maintenance_fee": None,
     "description": "Question-led content, FAQ sections and answer-ready structure for key service pages.",
     "scope": "Up to 8 pages restructured with direct answers and FAQ markup where appropriate.",
     "deliverables": ["Question research", "FAQ content", "FAQPage markup (where genuine)", "Answer-ready page structure"]},
    {"name": "GEO / entity & citation strategy", "categories": ["geo"], "base_price": 35000, "pricing_model": "one_time",
     "delivery_time": "4 weeks", "maintenance_fee": 10000,
     "description": "Entity clarity, Organization markup, consistent brand naming and a third-party citation plan.",
     "scope": "Entity audit, markup, profile consistency, 10 citation targets.",
     "deliverables": ["Entity & brand guidelines", "Organization/sameAs markup", "Citation target list", "Profile clean-up"]},
    {"name": "Local SEO package", "categories": ["local_seo"], "base_price": 18000, "pricing_model": "monthly",
     "delivery_time": "Ongoing (monthly)", "maintenance_fee": None,
     "description": "NAP consistency, LocalBusiness markup, location pages and Google Business Profile management.",
     "scope": "1 location; up to 2 location pages per month.",
     "deliverables": ["NAP audit & fixes", "LocalBusiness markup", "Location pages", "GBP posting & review responses"]},
    {"name": "Conversion optimisation", "categories": ["conversion"], "base_price": 40000, "pricing_model": "one_time",
     "delivery_time": "3–4 weeks", "maintenance_fee": None,
     "description": "CTA hierarchy, form simplification, trust signals and enquiry-path improvements.",
     "scope": "Homepage + up to 5 key landing pages.",
     "deliverables": ["CRO audit", "Wireframes", "Implemented changes", "Event tracking setup"]},
    {"name": "AI lead qualification & chatbot", "categories": ["automation"], "base_price": 60000, "pricing_model": "one_time",
     "delivery_time": "4–6 weeks", "maintenance_fee": 12000,
     "description": "AI assistant trained on the business's services that answers questions and qualifies leads.",
     "scope": "Website assistant, lead capture, CRM/email hand-off.",
     "deliverables": ["Knowledge base", "Assistant deployment", "Lead qualification flow", "CRM integration"]},
    {"name": "WhatsApp automation (consent-based)", "categories": ["automation"], "base_price": 35000, "pricing_model": "one_time",
     "delivery_time": "3 weeks", "maintenance_fee": 6000,
     "description": "WhatsApp Business API flows for enquiry acknowledgement, FAQs and follow-ups with opt-in consent.",
     "scope": "Up to 5 automated flows.", "deliverables": ["Opt-in flow", "Automated replies", "Follow-up sequences", "Team inbox routing"]},
    {"name": "Appointment booking & CRM integration", "categories": ["automation"], "base_price": 25000, "pricing_model": "one_time",
     "delivery_time": "2 weeks", "maintenance_fee": None,
     "description": "Self-serve consultation booking connected to calendar and CRM with reminders.",
     "scope": "Booking page, reminders, CRM sync.", "deliverables": ["Scheduler", "Reminder emails/WhatsApp", "CRM pipeline"]},
]


async def seed_workspace(db: AsyncSession, ws: Workspace) -> None:
    ws.default_terms = (
        "1. Work begins on receipt of the first milestone payment.\n"
        "2. Timelines assume timely access to the website, hosting and accounts.\n"
        "3. SEO, AEO and GEO outcomes depend on external factors; no specific rankings or traffic are guaranteed.\n"
        "4. Changes to the client's live website are made only with the client's written approval.\n"
        "5. Monthly services renew automatically and can be cancelled with 30 days' notice."
    )
    for s in DEFAULT_SERVICES:
        db.add(Service(workspace_id=ws.id, is_sample=True, **s))
