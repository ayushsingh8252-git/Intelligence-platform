"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, ExternalLink, Minus } from "lucide-react";
import { ProviderIcon } from "@/components/brand-icons";
import { Badge, Unavailable } from "@/components/ui";
import { ApiError, errorMessage } from "@/lib/api";
import { ago, cn, date, host, type Tone } from "@/lib/format";
import { SERP_SOURCE, type Intent, type Opportunity } from "@/lib/serp-types";

/** "SerpApi · Google · collected 23 Dec 2026, 10:12" — every SERP-derived result carries its source and date. */
export function SourceChip({
  at,
  cached,
  label = "Collected",
  className,
}: {
  at?: string | null;
  cached?: boolean;
  label?: string;
  className?: string;
}) {
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11.5px] text-subtle", className)}>
      <span className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-1.5 py-0.5 font-medium text-muted">
        <ProviderIcon provider="google" className="inline-block size-3" />
        {SERP_SOURCE}
      </span>
      {at && (
        <span title={date(at, true)}>
          {label} {date(at, true)}
        </span>
      )}
      {cached && (
        <Badge tone="neutral" title="Served from the 24-hour result cache: no search credit was used">
          Cached
        </Badge>
      )}
    </span>
  );
}

/** External link that never leaks the opener. */
export function ExtLink({ href, children, className }: { href: string; children?: React.ReactNode; className?: string }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={cn("inline-flex min-w-0 items-center gap-1 text-accent hover:underline", className)}>
      <span className="min-w-0 truncate">{children ?? host(href)}</span>
      <ExternalLink className="size-3 shrink-0" />
    </a>
  );
}

export function PositionPill({ position, own, title, depth }: { position: number | null | undefined; own?: boolean; title?: string; depth?: number | null }) {
  if (position == null)
    return (
      <span className="whitespace-nowrap text-[12px] text-subtle" title={title ?? (depth ? `Not found in the top ${depth} Google results` : "Not found in the results checked")}>
        {depth ? `Not in top ${depth}` : "Not ranked"}
      </span>
    );
  return (
    <span
      title={title}
      className={cn(
        "tabular inline-flex h-5 min-w-7 items-center justify-center rounded-md px-1.5 text-[11.5px] font-semibold",
        own ? "bg-accent text-accent-fg" : "bg-bg-muted text-fg",
      )}
    >
      #{position}
    </span>
  );
}

const INTENT_TONE: Record<Intent, Tone> = {
  commercial: "accent",
  transactional: "ok",
  local: "info",
  informational: "neutral",
  navigational: "neutral",
};
export function IntentBadge({ intent }: { intent: Intent | string }) {
  return <Badge tone={INTENT_TONE[intent as Intent] ?? "neutral"}>{titleCase(intent)}</Badge>;
}

const OPP_TONE: Record<Opportunity, Tone> = { high: "ok", medium: "warn", low: "neutral" };
export function OpportunityBadge({ level, reason }: { level: Opportunity | string; reason?: string }) {
  return (
    <Badge tone={OPP_TONE[level as Opportunity] ?? "neutral"} title={reason}>
      <OppGlyph level={level} />
      {titleCase(level)}
    </Badge>
  );
}
function OppGlyph({ level }: { level: string }) {
  const n = level === "high" ? 3 : level === "medium" ? 2 : 1;
  return (
    <span className="inline-flex items-end gap-[1.5px]" aria-hidden>
      {[1, 2, 3].map((i) => (
        <span key={i} className="w-[2px] rounded-sm bg-current" style={{ height: 3 + i * 2, opacity: i <= n ? 1 : 0.25 }} />
      ))}
    </span>
  );
}

export const FEATURE_LABELS: Record<string, string> = {
  answer_box: "Featured snippet",
  featured_snippet: "Featured snippet",
  local_pack: "Google local pack",
  people_also_ask: "People also ask",
  related_searches: "Related searches",
  knowledge_graph: "Knowledge panel",
  top_stories: "Top stories",
  videos: "Videos",
  images: "Images",
  shopping: "Shopping",
  ads: "Ads",
};

export function FeatureChips({ features, className }: { features: string[]; className?: string }) {
  if (!features?.length) return <span className="text-[12px] text-subtle">None</span>;
  return (
    <span className={cn("flex flex-wrap gap-1", className)}>
      {features.map((f) => (
        <Badge key={f}>{FEATURE_LABELS[f] ?? titleCase(f)}</Badge>
      ))}
    </span>
  );
}

/** Single-hue proportion bar with its value as text beside it (the bar never carries the number alone). */
export function ScoreBar({ value, label, className }: { value: number | null | undefined; label?: string; className?: string }) {
  if (value == null) return <span className="text-[12px] text-subtle">—</span>;
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <span className={cn("flex min-w-[96px] items-center gap-2", className)} title={label ? `${label}: ${pct}%` : `${pct}%`}>
      <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-bg-muted" role="meter" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <span className="block h-full rounded-full bg-accent" style={{ width: `${Math.max(pct > 0 ? 3 : 0, pct)}%` }} />
      </span>
      <span className="tabular w-9 text-right text-[12px] font-medium text-fg">{pct}%</span>
    </span>
  );
}

/** Rank change: positive = moved up (e.g. #8 → #5 is +3). Arrow and sign, never colour alone. */
export function rankChange(current: number | null | undefined, previous: number | null | undefined): number | null {
  if (current == null || previous == null) return null;
  return previous - current;
}

export function ChangeIndicator({ current, previous }: { current: number | null | undefined; previous: number | null | undefined }) {
  if (previous == null && current != null) return <span className="whitespace-nowrap text-[12px] text-subtle">First check</span>;
  if (current == null && previous != null)
    return (
      <span className="inline-flex items-center gap-0.5 whitespace-nowrap text-[12px] font-medium text-err" title={`Was #${previous}, not found in the latest check`}>
        <ArrowDown className="size-3.5" /> Dropped out
      </span>
    );
  const c = rankChange(current, previous);
  if (c == null) return <span className="text-[12px] text-subtle">—</span>;
  if (c === 0)
    return (
      <span className="inline-flex items-center gap-0.5 text-[12px] text-muted">
        <Minus className="size-3.5" /> 0
      </span>
    );
  const up = c > 0;
  return (
    <span className={cn("tabular inline-flex items-center gap-0.5 whitespace-nowrap text-[12px] font-semibold", up ? "text-ok" : "text-err")} title={up ? `Up ${c} places` : `Down ${-c} places`}>
      {up ? <ArrowUp className="size-3.5" /> : <ArrowDown className="size-3.5" />}
      {up ? `+${c}` : `−${-c}`}
    </span>
  );
}

export function lastChecked(at: string | null | undefined): string {
  return at ? `Last checked ${ago(at)}` : "Not checked yet";
}

export function titleCase(s: string): string {
  return String(s ?? "").replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

/** Calm explanation for an endpoint that failed. 404 means the SERP API is not available on this server (or the item is gone). */
export function SerpLoadError({ error, what = "Search intelligence", retry }: { error: unknown; what?: string; retry?: () => void }) {
  const nf = error instanceof ApiError && error.status === 404;
  return (
    <Unavailable
      title={nf ? `${what} is not available on this server yet` : `${what} could not be loaded`}
      detail={
        nf
          ? "The API answered 404 for this request. The search-results service may not be deployed on this environment yet. Nothing is shown rather than estimated."
          : errorMessage(error)
      }
      action={
        retry && !nf ? (
          <button className="text-xs font-medium text-accent hover:underline" onClick={retry}>
            Try again
          </button>
        ) : undefined
      }
    />
  );
}

/** Status "unavailable" (with reason) or "not_run" for a SERP-derived block. */
export function SerpStatusNote({
  status,
  reason,
  what = "Search results",
  className,
}: {
  status: string;
  reason?: string | null;
  what?: string;
  className?: string;
}) {
  if (status === "not_run")
    return (
      <Unavailable
        className={className}
        title={`${what} were not collected for this investigation`}
        detail={reason || "This investigation ran before search-result collection was part of the audit, or the module was not selected. Re-run it to collect Google results through SerpApi."}
      />
    );
  return (
    <Unavailable
      className={className}
      title={`${what} unavailable`}
      detail={
        <>
          {reason || "Google results could not be collected for this run."} Nothing has been estimated in their place.
        </>
      }
    />
  );
}
