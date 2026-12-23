"use client";

import * as React from "react";
import { Download, FileText, Lightbulb, Plus, Search } from "lucide-react";
import { Badge, Button, EmptyState, Input, Segmented, Select, Table, Td, Th } from "@/components/ui";
import { cn } from "@/lib/format";
import type { ContentOpportunity, KeywordRow } from "@/lib/serp-types";
import { ExtLink, FeatureChips, IntentBadge, OpportunityBadge, PositionPill, titleCase } from "./common";

export const SOURCE_LABELS: Record<string, string> = {
  people_also_ask: "People also ask",
  related_search: "Related search",
  serp_title: "Result title",
  site_service: "Site service",
};

const INTENTS = ["commercial", "transactional", "local", "informational", "navigational"];

function csvCell(v: unknown): string {
  const s = v == null ? "" : String(v);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function keywordsCsv(rows: KeywordRow[]): string {
  const head = [
    "keyword",
    "intent",
    "source",
    "originating_query",
    "long_tail",
    "own_position",
    "ranking_domains",
    "directories",
    "serp_features",
    "opportunity",
    "opportunity_reason",
    "search_volume",
  ];
  const lines = rows.map((k) =>
    [
      k.keyword,
      k.intent,
      SOURCE_LABELS[k.source] ?? k.source,
      k.query,
      k.long_tail ? "yes" : "no",
      k.observed?.own_position ?? "",
      (k.observed?.ranking_domains ?? []).join(" | "),
      k.observed?.directories ?? 0,
      (k.observed?.features ?? []).join(" | "),
      k.opportunity,
      k.opportunity_reason,
      `not available (${k.volume_note || "No search-volume data source connected"})`,
    ]
      .map(csvCell)
      .join(","),
  );
  return [head.join(","), ...lines].join("\r\n");
}

function download(name: string, text: string) {
  const blob = new Blob(["\ufeff" + text], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** B. Keyword opportunities discovered from Google results. Volume is never estimated. */
export function KeywordOpportunities({
  keywords,
  filename = "keyword-opportunities.csv",
  onTrack,
}: {
  keywords: KeywordRow[];
  filename?: string;
  onTrack?: (k: KeywordRow) => void;
}) {
  const [intent, setIntent] = React.useState("");
  const [opp, setOpp] = React.useState<"all" | "high" | "medium" | "low">("all");
  const [text, setText] = React.useState("");
  const rows = keywords.filter(
    (k) => (!intent || k.intent === intent) && (opp === "all" || k.opportunity === opp) && (!text || k.keyword.toLowerCase().includes(text.toLowerCase())),
  );
  const volumeNote = keywords.find((k) => k.volume_note)?.volume_note || "No search-volume data source connected";
  const order = { high: 0, medium: 1, low: 2 } as Record<string, number>;
  const sorted = [...rows].sort((a, b) => (order[a.opportunity] ?? 3) - (order[b.opportunity] ?? 3));
  if (!keywords.length)
    return <EmptyState icon={Search} title="No keywords discovered" description="Google returned no People-also-ask questions, related searches or result titles to learn from for these queries." />;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
        <Input placeholder="Filter keywords" value={text} onChange={(e) => setText(e.target.value)} className="h-8 w-full sm:w-52" aria-label="Filter keywords" />
        <Select className="h-8 w-full sm:w-44" value={intent} onChange={(e) => setIntent(e.target.value)} aria-label="Filter by intent">
          <option value="">All intents</option>
          {INTENTS.map((i) => (
            <option key={i} value={i}>
              {titleCase(i)}
            </option>
          ))}
        </Select>
        <Segmented
          size="xs"
          value={opp}
          onChange={setOpp}
          options={[
            { value: "all", label: "All" },
            { value: "high", label: "High" },
            { value: "medium", label: "Medium" },
            { value: "low", label: "Low" },
          ]}
        />
        <Button size="sm" variant="secondary" className="sm:ml-auto" onClick={() => download(filename, keywordsCsv(sorted))} disabled={!sorted.length}>
          <Download className="size-3.5" /> Export CSV
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-border bg-bg-subtle px-4 py-2 text-[12px] text-muted">
        <span className="font-medium text-fg">Search volume: not available.</span>
        <span>{volumeNote}. These keywords are discovered from what Google shows for real searches, not ranked by estimated demand.</span>
      </div>
      {!sorted.length ? (
        <EmptyState title="No keywords match these filters" className="py-10" />
      ) : (
        <>
          <ul className="divide-y divide-border md:hidden">
            {sorted.map((k, i) => {
              const doms = k.observed?.ranking_domains ?? [];
              return (
                <li key={`m-${k.keyword}-${i}`} className="space-y-1.5 px-4 py-3 text-[12.5px]">
                  <div className="flex items-start justify-between gap-2">
                    <span className="min-w-0 font-medium text-fg">{k.keyword}</span>
                    <OpportunityBadge level={k.opportunity} reason={k.opportunity_reason} />
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <IntentBadge intent={k.intent} />
                    <Badge>{SOURCE_LABELS[k.source] ?? titleCase(k.source)}</Badge>
                    {k.long_tail && <Badge>Long tail</Badge>}
                    <span className="inline-flex items-center gap-1 text-subtle">
                      You: <PositionPill position={k.observed?.own_position} own />
                    </span>
                  </div>
                  <div className="text-muted">
                    {doms.length ? `Ranking: ${doms.slice(0, 3).join(", ")}${doms.length > 3 ? ` +${doms.length - 3}` : ""}` : "No ranking domains recorded"} · {k.observed?.directories ?? 0} director
                    {(k.observed?.directories ?? 0) === 1 ? "y" : "ies"}
                  </div>
                  {k.opportunity_reason && <div className="text-[12px] text-muted">{k.opportunity_reason}</div>}
                  <div className="flex items-center justify-between gap-2 text-[11.5px] text-subtle">
                    <span className="min-w-0 truncate">
                      from “{k.query}” · volume not available
                    </span>
                    {onTrack && (
                      <Button size="xs" variant="secondary" onClick={() => onTrack(k)} aria-label={`Track ${k.keyword}`}>
                        <Plus className="size-3.5" /> Track
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
          <Table className="hidden md:block">
            <thead>
              <tr>
                <Th>Keyword</Th>
                <Th>Intent</Th>
                <Th>Found via</Th>
                <Th>Observed competition</Th>
                <Th>Your position</Th>
                <Th>Opportunity</Th>
                <Th>Volume</Th>
                {onTrack && <Th className="text-right"> </Th>}
              </tr>
            </thead>
            <tbody>
              {sorted.map((k, i) => {
                const doms = k.observed?.ranking_domains ?? [];
                return (
                  <tr key={`${k.keyword}-${i}`} className="align-top hover:bg-bg-subtle">
                    <Td className="min-w-[200px] max-w-[280px]">
                      <div className="font-medium">{k.keyword}</div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11.5px] text-subtle">
                        {k.long_tail && <Badge>Long tail</Badge>}
                        <span className="truncate" title={`Seen while searching “${k.query}”`}>
                          from “{k.query}”
                        </span>
                      </div>
                    </Td>
                    <Td>
                      <IntentBadge intent={k.intent} />
                    </Td>
                    <Td className="whitespace-nowrap text-[12px] text-muted">{SOURCE_LABELS[k.source] ?? titleCase(k.source)}</Td>
                    <Td className="min-w-[200px] max-w-[260px] text-[12px]">
                      <div className="text-fg" title={doms.join(", ")}>
                        {doms.length ? (
                          <>
                            {doms.slice(0, 3).join(", ")}
                            {doms.length > 3 && <span className="text-subtle"> +{doms.length - 3}</span>}
                        </>
                      ) : (
                        <span className="text-subtle">No ranking domains recorded</span>
                      )}
                    </div>
                    <div className="mt-0.5 text-subtle">
                      {k.observed?.directories ?? 0} director{(k.observed?.directories ?? 0) === 1 ? "y" : "ies"} in the results
                    </div>
                    {(k.observed?.features?.length ?? 0) > 0 && <FeatureChips features={k.observed.features} className="mt-1" />}
                  </Td>
                  <Td>
                    <PositionPill position={k.observed?.own_position} own />
                  </Td>
                  <Td className="min-w-[180px] max-w-[260px]">
                    <OpportunityBadge level={k.opportunity} reason={k.opportunity_reason} />
                    {k.opportunity_reason && <div className="mt-1 text-[11.5px] text-muted">{k.opportunity_reason}</div>}
                  </Td>
                  <Td className="whitespace-nowrap text-[12px] text-subtle">
                    <span title={k.volume_note || volumeNote}>Not available</span>
                  </Td>
                  {onTrack && (
                    <Td className="text-right">
                      <Button size="xs" variant="ghost" onClick={() => onTrack(k)} aria-label={`Track ${k.keyword}`}>
                        <Plus className="size-3.5" /> Track
                      </Button>
                    </Td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </Table>
        </>
      )}
    </div>
  );
}

const EVIDENCE_LABEL: Record<string, string> = {
  people_also_ask: "People also ask",
  related_search: "Related search",
  featured_snippet: "Featured snippet",
  competitor_title: "Competitor page",
};
const FORMAT_LABEL: Record<string, string> = {
  faq: "FAQ",
  guide: "Guide",
  service_page: "Service page",
  comparison: "Comparison",
  location_page: "Location page",
};

/** D. Content opportunities, each backed by what Google actually showed. */
export function ContentOpportunities({ items }: { items: ContentOpportunity[] }) {
  if (!items.length)
    return <EmptyState icon={Lightbulb} title="No content opportunities" description="Nothing in the collected results pointed to a clear content gap." />;
  return (
    <div className="grid gap-4 p-5 md:grid-cols-2">
      {items.map((o, i) => (
        <div key={`${o.title}-${i}`} className="flex min-w-0 flex-col rounded-xl border border-border bg-surface p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex min-w-0 items-start gap-2">
              <FileText className="mt-0.5 size-4 shrink-0 text-subtle" />
              <div className="text-[13.5px] font-medium leading-snug text-fg">{o.title}</div>
            </div>
            <Badge tone="accent">{FORMAT_LABEL[o.format] ?? titleCase(o.format)}</Badge>
          </div>
          {o.rationale && <p className="mt-2 text-[12.5px] text-muted">{o.rationale}</p>}
          {o.evidence?.length > 0 && (
            <div className="mt-3">
              <div className="mb-1.5 text-[11.5px] font-medium text-subtle">Evidence from Google</div>
              <ul className="flex flex-wrap gap-1.5">
                {o.evidence.map((e, j) => (
                  <li
                    key={j}
                    className={cn("inline-flex max-w-full items-center gap-1.5 rounded-md border border-border bg-bg-subtle px-2 py-1 text-[11.5px]")}
                    title={`${EVIDENCE_LABEL[e.type] ?? e.type} for “${e.query}”`}
                  >
                    <span className="shrink-0 font-medium text-muted">{EVIDENCE_LABEL[e.type] ?? titleCase(e.type)}</span>
                    {e.url ? (
                      <ExtLink href={e.url} className="text-fg">
                        {e.text}
                      </ExtLink>
                    ) : (
                      <span className="min-w-0 truncate text-fg">{e.text}</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
