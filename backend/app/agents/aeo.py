"""AEO (Answer Engine Optimization) agent."""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from app.agents.base import AgentOutput, AgentReporter, FindingDraft, SharedState
from app.agents.common import GROUNDING_RULES, AIFinding, business_brief, digest_pages, save_ai_findings
from app.llm.router import LLMUnavailable, structured

KEY = "aeo"


class FAQ(BaseModel):
    question: str
    draft_answer: str = Field(description="Answer drafted ONLY from facts on the site; write 'Needs input from business' if unknown")
    target_url: str
    source_url: str | None = Field(None, description="Page the facts came from, if any")


class Brief(BaseModel):
    title: str
    target_query: str
    target_url: str | None
    outline: list[str]


class AEOAnalysis(BaseModel):
    findings: list[AIFinding] = Field(description="3-6 answer-coverage findings")
    missing_questions: list[str] = Field(description="Up to 10 customer questions the site does not clearly answer")
    suggested_faqs: list[FAQ] = Field(description="Up to 6 FAQs")
    content_briefs: list[Brief] = Field(description="Up to 3 briefs")


async def run(r: AgentReporter, s: SharedState) -> AgentOutput:
    html = s.html_pages()
    await r.status("working", "Measuring question coverage, FAQ structure and answer clarity")
    services = (s.outputs.get("content") or {}).get("data", {}).get("services", [])
    if services:
        await r.message("content", f"Received {len(services)} mapped services; using them to target missing questions.", kind="ack")
    # questions Google itself shows for the audit's service searches ("People also ask"), as observed evidence
    paa: list[dict] = []
    for x in s.serp_results():
        if x["kind"] == "brand":
            continue
        for q in x["result"].get("people_also_ask") or []:
            if q.get("question") and q["question"].lower() not in {p["question"].lower() for p in paa}:
                paa.append({"question": q["question"], "query": x["query"], "source": "Google People also ask (SerpApi)",
                            "collected_at": x["result"].get("fetched_at")})
    if paa:
        await r.message("serp", f"Received {len(paa)} People-also-ask questions from Google; checking which the site answers.", kind="ack")

    faq_schema = [p["url"] for p in html if "FAQPage" in (p.get("schema_types") or [])]
    qh = {p["url"]: (p.get("signals") or {}).get("question_headings", []) for p in html}
    with_q = {u: q for u, q in qh.items() if q}
    speakable = [p["url"] for p in html if "SpeakableSpecification" in (p.get("schema_types") or [])]
    service_pages = [p for p in html if any((sv.get("url") or "").rstrip("/") == p["url"].rstrip("/") for sv in services)] or \
                    [p for p in html if "service" in p["url"].lower()]
    svc_no_q = [p["url"] for p in service_pages if not (p.get("signals") or {}).get("question_headings")]

    if not faq_schema and not with_q:
        await r.finding(FindingDraft(check_id="no_faq_coverage", category="aeo", kind="opportunity",
            title="No question-led content or FAQ structure found", severity="medium", confidence=0.85,
            affected_url=s.crawl.get("final_root_url"),
            evidence={"type": "html_check", "description": f"0 of {len(html)} crawled pages have question headings or FAQPage markup."},
            business_impact="Answer engines favour content that directly answers specific questions.",
            recommended_action="Add concise Q&A sections to key service pages.", effort="medium"))
    elif svc_no_q:
        await r.finding(FindingDraft(check_id="service_pages_no_questions", category="aeo", kind="opportunity",
            title=f"{len(svc_no_q)} service page(s) have no question-based headings", severity="low", confidence=0.85,
            affected_url=svc_no_q[0], affected_urls=svc_no_q,
            evidence={"type": "html_check", "description": "No H2–H6 heading ending with '?' on these pages.", "data": {"pages_with_questions": len(with_q)}},
            business_impact="Specific customer questions are less likely to be matched to these pages.",
            recommended_action="Add 3–5 real customer questions with 40–60 word direct answers per service page.", effort="low"))
    if with_q and not faq_schema:
        await r.finding(FindingDraft(check_id="faq_without_schema", category="aeo", kind="opportunity",
            title="Question content exists but no FAQPage structured data", severity="info", confidence=0.85,
            affected_url=next(iter(with_q)), affected_urls=list(with_q)[:10],
            evidence={"type": "schema_check", "description": "Question headings present; FAQPage not in JSON-LD/microdata.", "data": {"examples": {u: q[:3] for u, q in list(with_q.items())[:3]}}},
            business_impact="Markup makes Q&A explicit to machines. It does not guarantee rich results or answer-engine inclusion.",
            recommended_action="Mark up genuine on-page FAQs with FAQPage JSON-LD where appropriate.", effort="low"))
    authorless = [p["url"] for p in html if (p.get("signals") or {}).get("published_time") and not (p.get("signals") or {}).get("author_meta")
                  and "Person" not in (p.get("schema_types") or [])]
    if authorless:
        await r.finding(FindingDraft(check_id="articles_no_author", category="aeo", title=f"{len(authorless)} article(s) without visible author attribution",
            severity="low", confidence=0.75, affected_url=authorless[0], affected_urls=authorless,
            evidence={"type": "html_check", "description": "Published articles lacking author meta and Person markup."},
            business_impact="Weaker expertise and source-attribution signals.", recommended_action="Add author bylines with short bios and Person markup.", effort="low"))

    analysis = None
    model = None
    async with r.tool("llm_answer_coverage", "missing questions, FAQs and briefs") as t:
        try:
            analysis, res = await structured(
                AEOAnalysis, GROUNDING_RULES + " You are the AEO (Answer Engine Optimization) specialist. Do not claim FAQ "
                "schema improves rankings or guarantees inclusion in answer engines.",
                f"BUSINESS\n{business_brief(s)}\n\nSERVICES MAPPED BY CONTENT AGENT\n{json.dumps(services)[:2500]}\n\n"
                + (f"QUESTIONS GOOGLE SHOWS FOR THESE SERVICES (People also ask; prefer these as missing questions when the "
                   f"site does not answer them)\n{json.dumps([p['question'] for p in paa[:15]])}\n\n" if paa else "") +
                f"EXISTING QUESTION HEADINGS\n{json.dumps(with_q)[:2500]}\n\nPAGES\n{digest_pages(s, 10, 600, prefer='service|faq|about')}",
                tier="fast", ctx=r.llm, purpose="aeo analysis", max_tokens=5000)
            model = f"{res.provider}:{res.model}"
            t["summary"] = f"{len(analysis.missing_questions)} missing questions, {len(analysis.suggested_faqs)} FAQs drafted"
        except LLMUnavailable as e:
            t["summary"] = f"LLM unavailable: {str(e)[:120]}"
            await r.warn("AI answer-coverage analysis skipped: no model available.")
    if analysis:
        await save_ai_findings(r, s, analysis.findings, "aeo", "aeo_ai", model or "")

    return AgentOutput(
        summary=f"{len(with_q)} pages with question headings, {len(faq_schema)} with FAQPage markup.",
        data={"faq_schema_pages": faq_schema, "question_heading_pages": len(with_q), "speakable_pages": speakable,
              "missing_questions": analysis.missing_questions if analysis else [],
              "suggested_faqs": [f.model_dump() for f in analysis.suggested_faqs] if analysis else [],
              "content_briefs": [b.model_dump() for b in analysis.content_briefs] if analysis else [],
              "people_also_ask": paa[:20],
              "note": "FAQ drafts use only on-site facts and require business review before publishing."},
        pages_checked=len(html), partial=analysis is None,
    )
