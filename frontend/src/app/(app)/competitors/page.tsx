"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Swords } from "lucide-react";
import { api } from "@/lib/api";
import { date, host, titleCase } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Competitor } from "@/lib/types";
import { Badge, Card, EmptyState, ErrorState, Input, LoadingBlock, PageHeader, Table, Td, Th } from "@/components/ui";
import { ScoreBar, SourceChip } from "@/components/serp/common";
import { ClassificationBadge, SharedQueriesList, serpEvidenceOf } from "@/components/serp/competitors";

export default function CompetitorsPage() {
  const q = useQuery({ queryKey: useWsKey("competitors-all"), queryFn: () => api<Competitor[]>("/competitors") });
  const [filter, setFilter] = React.useState("");
  const [open, setOpen] = React.useState<string | null>(null);
  const rows = (q.data ?? []).filter(
    (c) => !filter || [c.name, c.website, c.for_business].some((x) => x?.toLowerCase().includes(filter.toLowerCase())),
  );
  return (
    <div>
      <PageHeader
        title="Competitors"
        description="Competitors profiled across all investigations. Each was found through search evidence or supplied by your team, then crawled and compared."
      />
      <Card>
        <div className="border-b border-border p-3">
          <Input placeholder="Filter by competitor or client" value={filter} onChange={(e) => setFilter(e.target.value)} className="h-8 w-72" />
        </div>
        {q.isLoading ? (
          <LoadingBlock rows={6} />
        ) : q.error ? (
          <ErrorState error={q.error} retry={() => q.refetch()} />
        ) : !rows.length ? (
          <EmptyState
            icon={Swords}
            title="No competitors yet"
            description="Competitors appear after investigations that include the Competitors module. Add known competitors to the brief to guarantee coverage when automatic discovery is unavailable."
          />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Competitor</Th>
                <Th>Compared with</Th>
                <Th>Source</Th>
                <Th>Search evidence</Th>
                <Th>Status</Th>
                <Th>Their strengths</Th>
                <Th>Opportunities for your client</Th>
                <Th>Date</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => {
                const ev = serpEvidenceOf(c);
                return (
                  <React.Fragment key={c.id}>
                    <tr className="align-top hover:bg-bg-subtle">
                      <Td>
                        <div className="font-medium">{c.name}</div>
                        {c.website && (
                          <a href={c.website} target="_blank" rel="noopener noreferrer" className="text-[11.5px] text-accent hover:underline">
                            {host(c.website)}
                          </a>
                        )}
                      </Td>
                      <Td>
                        <Link href={`/investigations/${c.investigation_id}?tab=competitors`} className="hover:underline">
                          {c.for_business}
                        </Link>
                      </Td>
                      <Td>
                        <Badge title={c.source === "serp" ? "Discovered from Google results collected through SerpApi" : undefined}>
                          {c.source === "serp" ? "Google results" : titleCase(c.source)}
                        </Badge>
                      </Td>
                      <Td className="min-w-[180px]">
                        {ev ? (
                          <div className="space-y-1">
                            <div className="flex items-center gap-1.5">
                              <ClassificationBadge value={ev.classification} />
                              <span className="text-[11.5px] text-subtle">relevance</span>
                            </div>
                            <ScoreBar value={ev.relevance} label="Relevance" />
                            <button
                              className="text-[12px] font-medium text-accent hover:underline"
                              aria-expanded={open === c.id}
                              onClick={() => setOpen(open === c.id ? null : c.id)}
                            >
                              {ev.shared_queries.length} shared quer{ev.shared_queries.length === 1 ? "y" : "ies"} {open === c.id ? "▴" : "▾"}
                            </button>
                          </div>
                        ) : (
                          <span className="text-[12px] text-subtle" title="This competitor was not found through Google results">—</span>
                        )}
                      </Td>
                      <Td>
                        <Badge tone={c.crawl_status === "profiled" ? "ok" : "warn"}>{titleCase(c.crawl_status)}</Badge>
                      </Td>
                      <Td className="max-w-[240px] text-[12px] text-muted">{c.strengths.slice(0, 2).join("; ") || "—"}</Td>
                      <Td className="max-w-[240px] text-[12px] text-muted">{c.opportunities.slice(0, 2).join("; ") || "—"}</Td>
                      <Td className="whitespace-nowrap text-muted">{date(c.investigated_at)}</Td>
                    </tr>
                    {ev && open === c.id && (
                      <tr>
                        <Td colSpan={8} className="bg-bg-subtle">
                          <div className="max-w-3xl space-y-2 py-1">
                            {ev.reason && <p className="text-[12.5px] text-muted">{ev.reason}</p>}
                            <div className="text-[11.5px] text-subtle">
                              Confidence <span className="tabular font-medium text-fg">{Math.round(ev.confidence * 100)}%</span> · positions and ranking pages for searches you share
                            </div>
                            <SharedQueriesList queries={ev.shared_queries} max={8} />
                            <SourceChip at={ev.collected_at || null} />
                          </div>
                        </Td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </Table>
        )}
      </Card>
    </div>
  );
}
