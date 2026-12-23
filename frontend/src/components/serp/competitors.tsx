"use client";

import * as React from "react";
import { Swords } from "lucide-react";
import { Badge, EmptyState } from "@/components/ui";
import { cn, host } from "@/lib/format";
import type { CompetitorSerpEvidence, SerpCompetitor, SharedQuery } from "@/lib/serp-types";
import { ExtLink, PositionPill, ScoreBar, SourceChip } from "./common";

/** Reads SERP evidence off a Competitor row (`evidence.type === "serp"`), tolerating partial objects. */
export function serpEvidenceOf(c: { source?: string; evidence?: Record<string, unknown> | null }): CompetitorSerpEvidence | null {
  const e = c.evidence;
  if (!e || typeof e !== "object" || e.type !== "serp") return null;
  return {
    type: "serp",
    relevance: typeof e.relevance === "number" ? e.relevance : 0,
    confidence: typeof e.confidence === "number" ? e.confidence : 0,
    classification: e.classification === "indirect" ? "indirect" : "direct",
    reason: typeof e.reason === "string" ? e.reason : "",
    shared_queries: Array.isArray(e.shared_queries) ? (e.shared_queries as SharedQuery[]) : [],
    source: typeof e.source === "string" ? e.source : "SerpApi · Google",
    collected_at: typeof e.collected_at === "string" ? e.collected_at : "",
  };
}

export function ClassificationBadge({ value }: { value: string | null | undefined }) {
  if (!value) return null;
  return (
    <Badge
      tone={value === "direct" ? "accent" : "neutral"}
      title={value === "direct" ? "Offers the same services to the same audience" : "Competes for the same searches with a different offer (e.g. a directory or publisher)"}
    >
      {value === "direct" ? "Direct" : "Indirect"}
    </Badge>
  );
}

export function SharedQueriesList({ queries, max = 6, className }: { queries: SharedQuery[]; max?: number; className?: string }) {
  const [all, setAll] = React.useState(false);
  if (!queries.length) return <div className="text-[12px] text-subtle">No shared queries recorded.</div>;
  const shown = all ? queries : queries.slice(0, max);
  return (
    <div className={className}>
      <ul className="divide-y divide-border rounded-lg border border-border">
        {shown.map((q, i) => (
          <li key={`${q.query}-${i}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-[12.5px] sm:flex-nowrap">
            <PositionPill position={q.position} title={q.position != null ? `Google position for “${q.query}”` : undefined} />
            <span className="min-w-0 flex-1 truncate text-fg" title={q.query}>
              {q.query}
            </span>
            {q.url ? <ExtLink href={q.url} className="max-w-full text-[12px] sm:max-w-[45%]">{q.url.replace(/^https?:\/\/(www\.)?/, "")}</ExtLink> : <span className="text-[12px] text-subtle">—</span>}
          </li>
        ))}
      </ul>
      {queries.length > max && (
        <button className="mt-1.5 text-[12px] font-medium text-accent hover:underline" onClick={() => setAll((x) => !x)}>
          {all ? "Show fewer" : `Show all ${queries.length} queries`}
        </button>
      )}
    </div>
  );
}

/** Compact SERP evidence for a competitor card: relevance, confidence, classification, reason, shared queries, source + date. */
export function SerpEvidenceBlock({ ev, className }: { ev: CompetitorSerpEvidence; className?: string }) {
  return (
    <div className={cn("space-y-2.5 rounded-lg border border-border bg-bg-subtle p-3", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[12px] font-medium text-fg">Found in Google results</span>
        <ClassificationBadge value={ev.classification} />
      </div>
      <div className="grid gap-x-4 gap-y-1.5 sm:grid-cols-2">
        <div>
          <div className="text-[11.5px] text-subtle">Relevance</div>
          <ScoreBar value={ev.relevance} label="Relevance" />
        </div>
        <div>
          <div className="text-[11.5px] text-subtle">Confidence</div>
          <ScoreBar value={ev.confidence} label="Confidence" />
        </div>
      </div>
      {ev.reason && <p className="text-[12px] text-muted">{ev.reason}</p>}
      <div>
        <div className="mb-1 text-[11.5px] text-subtle">Shared search queries ({ev.shared_queries.length})</div>
        <SharedQueriesList queries={ev.shared_queries} max={4} />
      </div>
      <SourceChip at={ev.collected_at || null} />
    </div>
  );
}

/** A. Competitor intelligence list for the Search intelligence tab. */
export function SerpCompetitorList({ competitors }: { competitors: SerpCompetitor[] }) {
  const rows = React.useMemo(() => [...competitors].sort((a, b) => (b.relevance ?? -1) - (a.relevance ?? -1)), [competitors]);
  if (!rows.length)
    return (
      <EmptyState
        icon={Swords}
        title="No competitors found in Google results"
        description="No domain shared enough of this business's searches to count as a competitor. Directories and marketplaces are not counted as direct competitors."
      />
    );
  return (
    <ul className="divide-y divide-border">
      {rows.map((c) => (
        <li key={c.id} className="grid gap-4 px-5 py-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
          <div className="min-w-0 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[14px] font-medium text-fg">{c.name || c.domain}</span>
              <ClassificationBadge value={c.classification} />
              {c.source && c.source !== "serp" && <Badge>{c.source === "user" ? "Added by your team" : c.source}</Badge>}
            </div>
            <ExtLink href={c.website || `https://${c.domain}`} className="text-[12.5px]">
              {c.domain || host(c.website)}
            </ExtLink>
            <div className="grid max-w-sm gap-1.5">
              <div className="flex items-center gap-3">
                <span className="w-20 shrink-0 text-[12px] text-subtle">Relevance</span>
                <ScoreBar value={c.relevance} label="Relevance" className="flex-1" />
              </div>
              <div className="flex items-center gap-3">
                <span className="w-20 shrink-0 text-[12px] text-subtle">Confidence</span>
                <ScoreBar value={c.confidence} label="Confidence" className="flex-1" />
              </div>
            </div>
            {c.reason && <p className="text-[12.5px] text-muted">{c.reason}</p>}
            <SourceChip at={c.collected_at} />
          </div>
          <div className="min-w-0">
            <div className="mb-1.5 text-[12px] font-medium text-subtle">Shared search queries · their position and ranking page</div>
            <SharedQueriesList queries={c.shared_queries ?? []} />
          </div>
        </li>
      ))}
    </ul>
  );
}
