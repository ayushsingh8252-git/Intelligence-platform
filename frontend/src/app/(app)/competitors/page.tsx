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

export default function CompetitorsPage() {
  const q = useQuery({ queryKey: useWsKey("competitors-all"), queryFn: () => api<Competitor[]>("/competitors") });
  const [filter, setFilter] = React.useState("");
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
                <Th>Status</Th>
                <Th>Their strengths</Th>
                <Th>Opportunities for your client</Th>
                <Th>Date</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="align-top hover:bg-bg-subtle">
                  <Td>
                    <div className="font-medium">{c.name}</div>
                    {c.website && (
                      <a href={c.website} target="_blank" rel="noreferrer" className="text-[11.5px] text-accent hover:underline">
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
                    <Badge>{titleCase(c.source)}</Badge>
                  </Td>
                  <Td>
                    <Badge tone={c.crawl_status === "profiled" ? "ok" : "warn"}>{titleCase(c.crawl_status)}</Badge>
                  </Td>
                  <Td className="max-w-[240px] text-[12px] text-muted">{c.strengths.slice(0, 2).join("; ") || "—"}</Td>
                  <Td className="max-w-[240px] text-[12px] text-muted">{c.opportunities.slice(0, 2).join("; ") || "—"}</Td>
                  <Td className="whitespace-nowrap text-muted">{date(c.investigated_at)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </div>
  );
}
