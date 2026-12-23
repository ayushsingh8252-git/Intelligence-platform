"use client";

import { ProviderIcon } from "@/components/brand-icons";
import * as React from "react";
import { CheckCircle2, CircleSlash, Info, PlugZap } from "lucide-react";
import { AREA_LABELS, CATEGORY_LABELS, EVIDENCE_LABELS, isTerminal, num, titleCase } from "@/lib/format";
import type { Finding, InvestigationDetail } from "@/lib/types";
import { HBarList, SeverityStrip } from "@/components/charts";
import { Badge, Callout, Card, CardHeader, EmptyState, KV, ScoreRing, SeverityBadge } from "@/components/ui";
import { useFindings } from "@/components/findings";

const AVAIL_LABEL: Record<string, string> = {
  browser: "Live browser inspection",
  pagespeed: "PageSpeed Insights / Core Web Vitals",
  google_places: "Google Places (ratings, nearby competitors)",
  grounded_search: "Grounded web search (third-party mentions)",
  competitor_discovery: "Automatic competitor discovery",
  google_business_profile: "Google Business Profile",
  search_console: "Google Search Console",
  ga4: "Google Analytics 4",
};

function availTone(status: string) {
  if (["available", "ok", "connected", "measured", "used"].includes(status)) return "ok" as const;
  if (["partial", "limited", "fallback", "keyless_limited", "rate_limited", "unavailable", "error"].includes(status)) return "warn" as const;
  return "neutral" as const;
}

export function OverviewTab({
  detail,
  onCategory,
  onFinding,
}: {
  detail: InvestigationDetail;
  onCategory: (c: string) => void;
  onFinding: (id: string) => void;
}) {
  const inv = detail.investigation;
  const allFindings = useFindings(`?investigation_id=${inv.id}`);
  const byId = React.useMemo(() => new Map((allFindings.data ?? []).map((f) => [f.id, f])), [allFindings.data]);
  const scores = inv.scores ?? {};
  const areas = scores.areas ?? {};
  const summary = inv.summary ?? {};
  const avail = inv.data_availability ?? {};
  const bc = inv.business_context ?? {};
  const done = isTerminal(inv.status);

  if (!done)
    return (
      <EmptyState
        icon={Info}
        title="Results appear when the investigation finishes"
        description="Follow the agents in the Studio tab. Scores and the executive summary are calculated after validation and synthesis."
      />
    );

  return (
    <div className="space-y-5">
      {inv.status === "failed" && (
        <Callout tone="err" title="This investigation failed">
          {inv.error || "See the Studio tab for the agent that failed and why."}
        </Callout>
      )}
      {inv.status === "partially_completed" && (
        <Callout tone="warn" title="Partially completed">
          One or more agents could not finish. Results below include everything that completed; missing areas are marked.
        </Callout>
      )}
      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <Card className="p-5">
          <div className="flex items-center gap-4">
            <ScoreRing value={scores.overall} size={84} />
            <div>
              <div className="text-sm font-semibold">Overall readiness</div>
              <p className="mt-0.5 text-xs text-muted">
                Deterministic score from validated findings, weighted by severity and confidence. Not a ranking or traffic prediction.
              </p>
            </div>
          </div>
          <div className="mt-5">
            <HBarList
              max={100}
              rows={Object.entries(areas).map(([k, v]) => ({
                key: k,
                label: (
                  <span className="flex items-center gap-1.5">
                    {AREA_LABELS[k] ?? titleCase(k)}
                    {scores.partial_areas?.includes(k) && <Badge tone="warn">partial</Badge>}
                  </span>
                ),
                value: v,
                hint: scores.partial_areas?.includes(k) ? "Some inputs for this area were unavailable, so the score covers fewer checks." : undefined,
              }))}
            />
          </div>
        </Card>
        <Card>
          <CardHeader
            title="Executive summary"
            description={
              summary.synthesis_model ? (
                <span className="inline-flex items-center gap-1.5">
                  <ProviderIcon provider={summary.synthesis_model} className="size-3.5" />
                  Synthesised by {summary.synthesis_model} from validated findings
                </span>
              ) : (
                "Generated from validated findings"
              )
            }
          />
          <div className="space-y-4 p-5">
            {summary.executive_summary ? (
              <p className="whitespace-pre-line text-[14px] leading-relaxed text-fg">
                <CitedText text={summary.executive_summary} byId={byId} onFinding={onFinding} />
              </p>
            ) : (
              <p className="text-sm text-muted">No summary available.</p>
            )}
            {summary.overall_assessment && (
              <p className="text-[13px] text-muted">
                <CitedText text={summary.overall_assessment} byId={byId} onFinding={onFinding} />
              </p>
            )}
            {summary.top_findings && summary.top_findings.length > 0 && (
              <div>
                <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Top priorities</h4>
                <ol className="space-y-1 text-[13px]">
                  {summary.top_findings.map((t, i) => {
                    const f = byId.get(t);
                    if (!f && /^[0-9a-f]{32}$/.test(t)) return null; // finding since dismissed or deleted
                    return (
                      <li key={i} className="flex items-start gap-2">
                        <span className="tabular w-4 shrink-0 pt-0.5 text-right text-subtle">{i + 1}.</span>
                        {f ? (
                          <button onClick={() => onFinding(f.id)} className="flex min-w-0 items-start gap-2 text-left hover:text-accent">
                            <SeverityBadge severity={f.severity} className="mt-px shrink-0" />
                            <span>{f.title}</span>
                          </button>
                        ) : (
                          <span>{t}</span>
                        )}
                      </li>
                    );
                  })}
                </ol>
              </div>
            )}
            <div>
              <h4 className="mb-2 text-[12.5px] font-medium text-subtle">Findings by severity</h4>
              <SeverityStrip counts={detail.severity_counts} />
            </div>
          </div>
        </Card>
      </div>

      {summary.themes && summary.themes.length > 0 && (
        <Card>
          <CardHeader title="Themes" description="How the findings group together" />
          <div className="grid gap-3 p-5 md:grid-cols-2">
            {summary.themes.map((t, i) => (
              <div key={i} className="rounded-lg border border-border p-3">
                <div className="text-[13px] font-semibold">{t.title}</div>
                {t.summary && <p className="mt-1 text-[12.5px] text-muted">{t.summary}</p>}
              </div>
            ))}
          </div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader title="Findings by category" description="Click a category to filter findings" />
          <div className="p-5">
            <HBarList
              rows={Object.entries(detail.category_counts)
                .sort((a, b) => b[1] - a[1])
                .map(([k, v]) => ({ key: k, label: CATEGORY_LABELS[k] ?? k, value: v }))}
              onClick={onCategory}
            />
          </div>
        </Card>
        <Card>
          <CardHeader title="Evidence mix" description="How each finding is supported" />
          <div className="space-y-2 p-5">
            {Object.entries(EVIDENCE_LABELS).map(([k, m]) => (
              <div key={k} className="flex items-start justify-between gap-3 text-[13px]">
                <div>
                  <div className="font-medium">{m.label}</div>
                  <div className="text-[11.5px] text-subtle">{m.hint}</div>
                </div>
                <span className="tabular font-semibold">{detail.evidence_counts[k] ?? 0}</span>
              </div>
            ))}
          </div>
        </Card>
        <Card>
          <CardHeader title="Data availability" description="What was measured, and what could not be" />
          <ul className="divide-y divide-border">
            {Object.entries(avail).map(([k, v]) => {
              const tone = availTone(v.status);
              return (
                <li key={k} className="flex items-start gap-2.5 px-5 py-2.5">
                  {tone === "ok" ? (
                    <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" />
                  ) : tone === "warn" ? (
                    <CircleSlash className="mt-0.5 size-4 shrink-0 text-warn" />
                  ) : (
                    <PlugZap className="mt-0.5 size-4 shrink-0 text-subtle" />
                  )}
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium">{AVAIL_LABEL[k] ?? titleCase(k)}</div>
                    <div className="text-[11.5px] text-muted">{v.detail}</div>
                  </div>
                </li>
              );
            })}
            {!Object.keys(avail).length && <li className="px-5 py-4 text-xs text-subtle">Not recorded.</li>}
          </ul>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Business context"
            description={
              bc.model ? (
                <span className="inline-flex items-center gap-1.5">
                  <ProviderIcon provider={bc.model} className="size-3.5" />
                  Extracted from the site by {bc.model}
                </span>
              ) : (
                "Extracted from the site"
              )
            }
          />
          <div className="space-y-3 p-5 text-[13px]">
            {bc.summary && <p>{bc.summary}</p>}
            {bc.audience && (
              <p>
                <span className="text-muted">Audience: </span>
                {bc.audience}
              </p>
            )}
            {bc.offerings?.length ? (
              <div className="flex flex-wrap gap-1.5">
                {bc.offerings.map((o) => (
                  <Badge key={o}>{o}</Badge>
                ))}
              </div>
            ) : null}
            {bc.discrepancies?.length ? (
              <Callout tone="warn" title="Differences between your brief and the website">
                <ul className="list-disc pl-4">
                  {bc.discrepancies.map((d, i) => (
                    <li key={i}>{d}</li>
                  ))}
                </ul>
              </Callout>
            ) : null}
            {!bc.summary && <p className="text-muted">Not available for this run.</p>}
          </div>
        </Card>
        <Card>
          <CardHeader title="Run details" />
          <div className="divide-y divide-border px-5 py-2">
            <KV k="Depth" v={titleCase(inv.depth)} />
            <KV k="Pages crawled" v={num(inv.pages_crawled)} />
            <KV k="Modules" v={inv.modules.map((m) => titleCase(m)).join(", ")} />
            <KV k="LLM calls (successful / failed)" v={`${inv.cost?.llm_calls ?? 0} / ${inv.cost?.llm_failed_calls ?? 0}`} />
            <KV k="Tokens (prompt / completion)" v={`${num(inv.cost?.prompt_tokens ?? 0)} / ${num(inv.cost?.completion_tokens ?? 0)}`} />
            <KV k="Estimated model cost" v={`$${(inv.cost?.est_cost_usd ?? 0).toFixed(4)} (list price)`} />
            <KV k="Models used" v={<span className="font-mono text-[11px]">{(inv.cost?.models ?? []).join(", ") || "—"}</span>} />
          </div>
          {summary.methodology && <p className="border-t border-border px-5 py-3 text-[11.5px] text-subtle">{summary.methodology}</p>}
        </Card>
      </div>
    </div>
  );
}

/** Renders "[<finding id>]" citations from the synthesis as small numbered links to the cited finding. */
function CitedText({ text, byId, onFinding }: { text: string; byId: Map<string, Finding>; onFinding: (id: string) => void }) {
  const order = new Map<string, number>();
  for (const id of text.match(/[0-9a-f]{32}/g) ?? []) if (byId.has(id) && !order.has(id)) order.set(id, order.size + 1);
  const parts = text.split(/(\s*\[[0-9a-f]{32}(?:\s*,\s*[0-9a-f]{32})*\])/g);
  return (
    <>
      {parts.map((part, i) => {
        const ids = part.match(/[0-9a-f]{32}/g);
        if (!ids || !/^\s*\[/.test(part)) return <React.Fragment key={i}>{part}</React.Fragment>;
        return (
          <sup key={i} className="ml-0.5 space-x-0.5">
            {ids.map((id) => {
              const f = byId.get(id);
              if (!f) return null;
              return (
                <button
                  key={id}
                  onClick={() => onFinding(id)}
                  title={f.title}
                  className="tabular rounded bg-accent-soft px-1 text-[10px] font-semibold text-accent hover:underline"
                >
                  {order.get(id)}
                </button>
              );
            })}
          </sup>
        );
      })}
    </>
  );
}
