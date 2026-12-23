"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";
import { Badge, Callout, Card, CardHeader, LoadingBlock, Segmented } from "@/components/ui";
import { cn } from "@/lib/format";
import { useInvestigationSerp } from "@/lib/serp";
import { isNotRun, type KeywordRow, type KeywordsData, type RankKeywordCreate, type SerpData } from "@/lib/serp-types";
import { SerpLoadError, SerpStatusNote, SourceChip } from "./common";
import { SerpCompetitorList } from "./competitors";
import { ContentOpportunities, KeywordOpportunities } from "./keywords";
import { AddKeywordModal } from "./rank-tracker";
import { SerpOverview, joinQueries } from "./serp-overview";

type View = "serps" | "keywords" | "competitors" | "content";

function Fact({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="min-w-0" title={hint}>
      <div className="text-[12px] text-subtle">{label}</div>
      <div className="tabular mt-0.5 text-[18px] font-medium leading-tight text-fg">{value}</div>
    </div>
  );
}

/** "Search intelligence" tab: Google results collected through SerpApi for one investigation. */
export function SearchIntelligenceTab({
  invId,
  ownDomain,
  ownName,
  live,
  clientId,
}: {
  invId: string;
  ownDomain: string;
  ownName?: string | null;
  live?: boolean;
  clientId?: string | null;
}) {
  const q = useInvestigationSerp(invId, { live });
  const [view, setView] = React.useState<View>("serps");
  const [track, setTrack] = React.useState<Partial<RankKeywordCreate> | null>(null);

  if (q.isLoading) return <LoadingBlock rows={6} />;
  if (q.error) return <SerpLoadError error={q.error} retry={() => q.refetch()} />;
  const d = q.data!;
  const serpNR = isNotRun(d.serp);
  const kwNR = isNotRun(d.keywords);
  const serp = serpNR ? null : (d.serp as SerpData);
  const kw = kwNR ? null : (d.keywords as KeywordsData);
  const snapshots = d.snapshots ?? [];
  const competitors = d.competitors ?? [];

  if (serpNR && kwNR && !snapshots.length && !competitors.length) {
    return live ? (
      <Card className="flex items-center gap-3 p-5 text-[13px] text-muted">
        <Loader2 className="size-4 animate-spin text-subtle" /> Search results are collected after the crawl. This tab fills in as the SERP Intelligence agent works.
      </Card>
    ) : (
      <SerpStatusNote status="not_run" reason={(d.serp as { reason?: string | null })?.reason} what="Google search results" />
    );
  }

  const queries = serp?.queries ?? [];
  const ranked = queries.filter((x) => x.own_position != null).length;
  const keywords = kw?.keywords ?? [];
  const content = kw?.content_opportunities ?? [];
  const onTrack = (k: KeywordRow) =>
    setTrack({
      domain: ownDomain,
      keyword: k.keyword,
      location: serp?.location ?? "",
      gl: serp?.gl || undefined,
      hl: serp?.hl || undefined,
      client_id: clientId ?? undefined,
      interval_days: 7,
    });

  if (serp?.status === "unavailable" && !queries.length && !snapshots.length && !competitors.length && !keywords.length) {
    return (
      <div className="space-y-3">
        <SerpStatusNote status="unavailable" reason={serp.reason} what="Google search results" />
        <p className="px-1 text-[12.5px] text-muted">
          Search results, keyword opportunities, search-based competitors and content ideas all depend on these results, so none are shown for this
          run. The rest of the audit is unaffected.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {serp?.status === "unavailable" && <SerpStatusNote status="unavailable" reason={serp.reason} what="Google search results" />}
      {serp?.status === "available" && (serp.reason || (serp.failed_queries?.length ?? 0) > 0) && (
        <Callout tone="warn" title="Some searches were not run">
          {serp.reason}
          {serp.failed_queries?.length ? (
            <ul className="mt-1 space-y-0.5">
              {serp.failed_queries.slice(0, 6).map((f) => (
                <li key={f.query}>
                  “{f.query}”: {f.reason}
                </li>
              ))}
            </ul>
          ) : null}
          <div className="mt-1">Results below cover only the searches that completed. Nothing has been filled in.</div>
        </Callout>
      )}

      {serp && (
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
            <div className="min-w-0">
              <h3 className="text-[14px] font-medium text-fg">Google search results</h3>
              <p className="mt-0.5 text-[13px] text-muted">
                What Google showed for this business&apos;s services, brand and location, collected during the audit. Positions are observations at the time of collection.
              </p>
            </div>
            <SourceChip at={serp.collected_at} />
          </div>
          <div className="grid grid-cols-2 gap-4 px-5 py-4 sm:grid-cols-4">
            <Fact label="Queries checked" value={queries.length} />
            <Fact
              label="You rank for"
              value={queries.length ? `${ranked} of ${queries.length}` : "—"}
              hint={`Queries where ${ownDomain} appeared in the organic results collected`}
            />
            <Fact label="Search credits used" value={serp.credits_used} hint="Live SerpApi searches for this audit" />
            <Fact label="Served from cache" value={serp.cache_hits} hint="Repeat searches within 24 hours cost nothing" />
          </div>
          {serp.note && <div className="border-t border-border px-5 py-2.5 text-[12px] text-muted">{serp.note}</div>}
          <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border px-5 py-2.5 text-[12px] text-muted">
            <span>
              Searched from <span className="text-fg">{serp.location || "no specific location"}</span>
            </span>
            <span>
              Country <span className="text-fg">{serp.gl?.toUpperCase()}</span> · language <span className="text-fg">{serp.hl}</span>
            </span>
            {serp.local && (
              <span>
                Google local pack:{" "}
                <span className="text-fg">
                  {!serp.local.pack_present ? "not shown for the local queries" : serp.local.own_in_pack ? "shown, and you appear in it" : serp.local.own_in_pack === false ? "shown, you are not in it" : "shown"}
                </span>
              </span>
            )}
          </div>
        </Card>
      )}

      <div className="-mx-1 overflow-x-auto px-1">
        <Segmented<View>
          value={view}
          onChange={setView}
          options={[
            { value: "serps", label: <Lbl text="Search results" n={joinQueries(queries, snapshots).length} /> },
            { value: "keywords", label: <Lbl text="Keyword opportunities" n={keywords.length} /> },
            { value: "competitors", label: <Lbl text="Competitors" n={competitors.length} /> },
            { value: "content", label: <Lbl text="Content ideas" n={content.length} /> },
          ]}
        />
      </div>

      {view === "serps" && (
        <Card>
          {serp?.status === "unavailable" && !snapshots.length ? (
            <div className="p-5 text-[13px] text-muted">No search results were collected in this run.</div>
          ) : (
            <SerpOverview queries={queries} snapshots={snapshots} ownDomain={ownDomain} ownName={ownName} />
          )}
        </Card>
      )}

      {view === "keywords" && (
        <Card>
          <CardHeader
            title="Keyword opportunities"
            description="Discovered from People-also-ask questions, related searches, competitor titles and your own services. Competition is what Google actually showed."
            className="flex-wrap"
          />
          {kwNR ? (
            <div className="p-5">
              <SerpStatusNote status="not_run" reason={(d.keywords as { reason?: string | null }).reason} what="Keyword opportunities" />
            </div>
          ) : kw?.status === "unavailable" ? (
            <div className="p-5">
              <SerpStatusNote status="unavailable" reason={kw.reason} what="Keyword opportunities" />
            </div>
          ) : (
            <KeywordOpportunities keywords={keywords} filename={`keywords-${ownDomain || "audit"}.csv`} onTrack={onTrack} />
          )}
          {!kwNR && kw && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border px-5 py-2.5">
              <SourceChip at={kw.collected_at ?? serp?.collected_at} />
              {kw.note && <span className="text-[11.5px] text-subtle">{kw.note}</span>}
            </div>
          )}
        </Card>
      )}

      {view === "competitors" && (
        <Card>
          <CardHeader
            title="Competitors in Google results"
            description="Domains that rank for the same searches, scored by how many queries they share and how directly they compete."
          />
          {serp?.status === "unavailable" && !competitors.length ? (
            <div className="p-5">
              <SerpStatusNote status="unavailable" reason={serp.reason} what="Search-based competitor discovery" />
            </div>
          ) : (
            <SerpCompetitorList competitors={competitors} />
          )}
        </Card>
      )}

      {view === "content" && (
        <Card>
          <CardHeader title="Content opportunities" description="Pages and sections worth creating, each backed by evidence from the collected results." />
          {kwNR || kw?.status === "unavailable" ? (
            <div className="p-5">
              <SerpStatusNote status={kwNR ? "not_run" : "unavailable"} reason={kw?.reason} what="Content opportunities" />
            </div>
          ) : (
            <ContentOpportunities items={content} />
          )}
        </Card>
      )}

      <AddKeywordModal open={!!track} onClose={() => setTrack(null)} initial={track ?? undefined} />
    </div>
  );
}

function Lbl({ text, n }: { text: string; n: number }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      {text}
      <Badge className={cn("h-4 px-1 text-[10.5px]")}>{n}</Badge>
    </span>
  );
}
