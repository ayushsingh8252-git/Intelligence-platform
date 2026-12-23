"use client";

import * as React from "react";
import { MapPin, Quote, Search, Star } from "lucide-react";
import { Badge, EmptyState, Select } from "@/components/ui";
import { cn } from "@/lib/format";
import type { SerpLocalPackItem, SerpQuerySummary, SerpResult, SerpSnapshotRow } from "@/lib/serp-types";
import { ExtLink, FeatureChips, PositionPill, SourceChip, titleCase } from "./common";

export function isOwnDomain(domain: string | null | undefined, own: string | null | undefined): boolean {
  if (!domain || !own) return false;
  const d = domain.toLowerCase().replace(/^www\./, "");
  const o = own.toLowerCase().replace(/^www\./, "");
  return d === o || d.endsWith(`.${o}`);
}

interface Item {
  key: string;
  query: string;
  location: string | null;
  summary: SerpQuerySummary | null;
  snap: SerpSnapshotRow | null;
}

/** Joins query summaries with their stored snapshots (by snapshot_id, then by query + location). */
export function joinQueries(queries: SerpQuerySummary[], snapshots: SerpSnapshotRow[]): Item[] {
  const used = new Set<string>();
  const out: Item[] = queries.map((q, i) => {
    const snap =
      snapshots.find((s) => q.snapshot_id && s.id === q.snapshot_id) ??
      snapshots.find((s) => !used.has(s.id) && s.query === q.query && (s.location ?? null) === (q.location ?? null)) ??
      snapshots.find((s) => !used.has(s.id) && s.query === q.query) ??
      null;
    if (snap) used.add(snap.id);
    return { key: `q${i}`, query: q.query, location: q.location, summary: q, snap };
  });
  for (const s of snapshots) if (!used.has(s.id)) out.push({ key: s.id, query: s.query, location: s.location, summary: null, snap: s });
  return out;
}

export function LocalPackList({ items, ownName }: { items: SerpLocalPackItem[]; ownName?: string | null }) {
  return (
    <ol className="divide-y divide-border rounded-lg border border-border">
      {items.map((p) => {
        const own = !!ownName && p.title.toLowerCase().includes(ownName.toLowerCase());
        return (
          <li key={`${p.position}-${p.title}`} className={cn("flex items-start gap-3 px-3 py-2.5 text-[12.5px]", own && "bg-accent-soft")}>
            <PositionPill position={p.position} own={own} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-fg">{p.title}</span>
                {own && <Badge tone="accent">You</Badge>}
                {p.type && <span className="text-subtle">{p.type}</span>}
              </div>
              <div className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-muted">
                {p.rating != null && (
                  <span className="inline-flex items-center gap-0.5">
                    <Star className="size-3" aria-hidden /> {p.rating.toFixed(1)}
                    {p.reviews != null && <span className="text-subtle"> ({p.reviews.toLocaleString("en-IN")} reviews)</span>}
                  </span>
                )}
                {p.address && <span className="min-w-0 truncate">{p.address}</span>}
                {p.phone && <span>{p.phone}</span>}
              </div>
            </div>
            {p.website && <ExtLink href={p.website} className="hidden max-w-[180px] text-[12px] sm:inline-flex" />}
          </li>
        );
      })}
    </ol>
  );
}

function ResultView({ r, own, ownName, summary }: { r: SerpResult; own: string; ownName?: string | null; summary: SerpQuerySummary | null }) {
  const ownPos = summary?.own_position ?? r.organic.find((o) => isOwnDomain(o.domain, own))?.position ?? null;
  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-[15px] font-medium text-fg">“{r.query}”</h3>
          {summary?.kind && <Badge>{titleCase(summary.kind)} query</Badge>}
          {summary?.service && <Badge title="Site service this search was planned from">{summary.service}</Badge>}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-muted">
          <span className="inline-flex items-center gap-1">
            <MapPin className="size-3.5" aria-hidden />
            {r.location || "No location"} · {r.gl.toUpperCase()} · {r.hl}
          </span>
          <span className="inline-flex items-center gap-1.5">
            Your position:
            <PositionPill position={ownPos} own title={ownPos == null ? `${own} was not found in the ${r.organic.length} organic results collected` : undefined} />
          </span>
          {r.total_results != null && <span>{r.total_results.toLocaleString("en-IN")} results reported by Google</span>}
        </div>
        <SourceChip at={r.fetched_at} cached={r.cached} label="Fetched" />
        <div>
          <span className="mr-2 text-[12px] text-subtle">SERP features</span>
          <FeatureChips features={r.features} className="mt-1" />
        </div>
      </div>

      {r.featured_snippet && (
        <section>
          <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Featured snippet</h4>
          <div className={cn("rounded-lg border border-border p-3", isOwnDomain(r.featured_snippet.domain, own) && "border-accent bg-accent-soft")}>
            <div className="flex items-start gap-2">
              <Quote className="mt-0.5 size-3.5 shrink-0 text-subtle" aria-hidden />
              <div className="min-w-0 text-[12.5px]">
                {r.featured_snippet.title && <div className="font-medium text-fg">{r.featured_snippet.title}</div>}
                {r.featured_snippet.snippet && <p className="mt-0.5 text-muted">{r.featured_snippet.snippet}</p>}
                {r.featured_snippet.link && (
                  <ExtLink href={r.featured_snippet.link} className="mt-1 text-[12px]">
                    {r.featured_snippet.domain || r.featured_snippet.link}
                  </ExtLink>
                )}
              </div>
            </div>
          </div>
        </section>
      )}

      {r.local_pack.length > 0 && (
        <section>
          <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Google local pack · as shown by Google</h4>
          <LocalPackList items={r.local_pack} ownName={ownName} />
        </section>
      )}

      <section>
        <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Organic results ({r.organic.length})</h4>
        {r.organic.length ? (
          <ol className="divide-y divide-border rounded-lg border border-border">
            {r.organic.map((o) => {
              const mine = isOwnDomain(o.domain, own);
              return (
                <li key={`${o.position}-${o.link}`} className={cn("flex gap-3 px-3 py-2.5", mine && "bg-accent-soft")}>
                  <div className="pt-0.5">
                    <PositionPill position={o.position} own={mine} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <a href={o.link} target="_blank" rel="noopener noreferrer" className="text-[13px] font-medium text-fg hover:text-accent hover:underline">
                        {o.title}
                      </a>
                      {mine && <Badge tone="accent">You</Badge>}
                    </div>
                    <div className="truncate text-[11.5px] text-muted" title={o.link}>
                      {o.domain}
                      {o.displayed_link && o.displayed_link !== o.domain ? <span className="text-subtle"> · {o.displayed_link}</span> : null}
                    </div>
                    {o.snippet && <p className="mt-0.5 line-clamp-2 text-[12px] text-muted">{o.snippet}</p>}
                  </div>
                </li>
              );
            })}
          </ol>
        ) : (
          <div className="text-[12.5px] text-subtle">Google returned no organic results for this query.</div>
        )}
      </section>

      {(r.people_also_ask.length > 0 || r.related_searches.length > 0) && (
        <div className="grid gap-5 md:grid-cols-2">
          {r.people_also_ask.length > 0 && (
            <section className="min-w-0">
              <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">People also ask</h4>
              <ul className="divide-y divide-border rounded-lg border border-border">
                {r.people_also_ask.map((p, i) => (
                  <li key={i} className="px-3 py-2 text-[12.5px]">
                    <details>
                      <summary className="cursor-pointer font-medium text-fg">{p.question}</summary>
                      {p.snippet && <p className="mt-1 text-muted">{p.snippet}</p>}
                      {p.link && (
                        <ExtLink href={p.link} className="mt-1 text-[12px]">
                          {p.domain || p.link}
                        </ExtLink>
                      )}
                    </details>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {r.related_searches.length > 0 && (
            <section className="min-w-0">
              <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Related searches</h4>
              <div className="flex flex-wrap gap-1.5">
                {r.related_searches.map((s) => (
                  <span key={s} className="rounded-md border border-border bg-bg-subtle px-2 py-1 text-[12px] text-fg">
                    {s}
                  </span>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}

/** C. Per-query SERP view with a query switcher. */
export function SerpOverview({
  queries,
  snapshots,
  ownDomain,
  ownName,
}: {
  queries: SerpQuerySummary[];
  snapshots: SerpSnapshotRow[];
  ownDomain: string;
  ownName?: string | null;
}) {
  const items = React.useMemo(() => joinQueries(queries, snapshots), [queries, snapshots]);
  const [sel, setSel] = React.useState<string | null>(null);
  const cur = items.find((i) => i.key === sel) ?? items[0];
  if (!items.length) return <EmptyState icon={Search} title="No searches recorded" description="No Google queries were run for this investigation." />;
  return (
    <div className="grid lg:grid-cols-[260px_minmax(0,1fr)]">
      <div className="border-b border-border p-3 lg:hidden">
        <Select value={cur.key} onChange={(e) => setSel(e.target.value)} aria-label="Choose a query">
          {items.map((i) => (
            <option key={i.key} value={i.key}>
              {i.query}
              {i.location ? ` · ${i.location}` : ""}
            </option>
          ))}
        </Select>
      </div>
      <nav aria-label="Queries" className="hidden border-r border-border p-2 lg:block">
        <ul className="space-y-0.5">
          {items.map((i) => {
            const pos = i.summary?.own_position ?? null;
            return (
              <li key={i.key}>
                <button
                  onClick={() => setSel(i.key)}
                  aria-current={cur.key === i.key}
                  className={cn(
                    "flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left transition",
                    cur.key === i.key ? "bg-bg-muted" : "hover:bg-bg-subtle",
                  )}
                >
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-2 text-[12.5px] font-medium text-fg">{i.query}</span>
                    <span className="mt-0.5 block truncate text-[11px] text-subtle">
                      {[i.summary?.kind && titleCase(i.summary.kind), i.summary?.service, i.location].filter(Boolean).join(" · ") || "—"}
                      {(i.summary?.cached ?? i.snap?.cached) ? " · cached" : ""}
                    </span>
                  </span>
                  <PositionPill position={pos} own title={pos == null ? "Not found in the results collected" : `Your position for “${i.query}”`} />
                </button>
              </li>
            );
          })}
        </ul>
      </nav>
      <div className="min-w-0 p-5">
        {cur.snap ? (
          <ResultView r={cur.snap.result} own={ownDomain} ownName={ownName} summary={cur.summary} />
        ) : (
          <div className="space-y-3">
            <h3 className="text-[15px] font-medium">“{cur.query}”</h3>
            {cur.summary && (
              <>
                <SourceChip at={cur.summary.fetched_at} cached={cur.summary.cached} label="Fetched" />
                <FeatureChips features={cur.summary.features} />
              </>
            )}
            <p className="text-[12.5px] text-muted">The full result page for this query was not stored, so only the summary is shown.</p>
          </div>
        )}
      </div>
    </div>
  );
}
