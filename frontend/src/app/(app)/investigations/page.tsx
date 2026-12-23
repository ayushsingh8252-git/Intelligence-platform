"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Plus, Radar } from "lucide-react";
import { api } from "@/lib/api";
import { ago, duration, host, isTerminal } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useSession, useWsKey } from "@/lib/session";
import type { Investigation } from "@/lib/types";
import { Button, Card, EmptyState, ErrorState, Input, LoadingBlock, PageHeader, ScoreRing, Select, StatusBadge, Table, Td, Th } from "@/components/ui";

export default function InvestigationsPage() {
  const router = useRouter();
  const { canRun } = useSession();
  const [q, setQ] = React.useState("");
  const [status, setStatus] = React.useState("");
  const dq = useDebounced(q);
  const params = new URLSearchParams();
  if (dq) params.set("q", dq);
  if (status) params.set("status", status);
  const query = useQuery({
    queryKey: useWsKey("investigations", params.toString()),
    queryFn: () => api<Investigation[]>(`/investigations?${params.toString()}`),
    refetchInterval: (qq) => (qq.state.data?.some((i) => !isTerminal(i.status)) ? 5000 : false),
  });
  const rows = query.data ?? [];
  return (
    <div>
      <PageHeader
        title="Investigations"
        description="Every multi-agent investigation in this workspace. Open one to watch it live or review its evidence."
        actions={
          canRun && (
            <Button variant="primary" href="/investigations/new">
              <Plus className="size-4" /> New investigation
            </Button>
          )
        }
      />
      <Card>
        <div className="flex flex-wrap gap-2 border-b border-border p-3">
          <Input placeholder="Search business or URL" value={q} onChange={(e) => setQ(e.target.value)} className="h-8 w-64" />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="h-8 w-48" aria-label="Status">
            <option value="">All statuses</option>
            <option value="queued,validating,planning,crawling,investigating,synthesising,generating_report">Running</option>
            <option value="completed">Completed</option>
            <option value="partially_completed">Partially completed</option>
            <option value="failed">Failed</option>
            <option value="cancelled">Cancelled</option>
          </Select>
        </div>
        {query.isLoading ? (
          <LoadingBlock rows={6} />
        ) : query.error ? (
          <ErrorState error={query.error} retry={() => query.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={Radar}
            title={q || status ? "No investigations match" : "No investigations yet"}
            description={q || status ? "Try a different search or status." : "Start one to crawl a website and put the agent team to work."}
            action={
              canRun && !(q || status) ? (
                <Button variant="primary" href="/investigations/new">
                  New investigation
                </Button>
              ) : undefined
            }
          />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Business</Th>
                <Th>Status</Th>
                <Th className="text-center">Score</Th>
                <Th className="text-right">Pages</Th>
                <Th className="text-right">Findings</Th>
                <Th>Depth</Th>
                <Th>Duration</Th>
                <Th>Created</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.id} className="cursor-pointer hover:bg-bg-subtle" onClick={() => router.push(`/investigations/${i.id}`)}>
                  <Td>
                    <Link href={`/investigations/${i.id}`} className="font-medium hover:underline" onClick={(e) => e.stopPropagation()}>
                      {i.business_name}
                    </Link>
                    <div className="text-[11.5px] text-subtle">{host(i.url)}</div>
                  </Td>
                  <Td>
                    <StatusBadge status={i.status} />
                    {!isTerminal(i.status) && i.phase_detail && <div className="mt-0.5 max-w-[220px] truncate text-[11px] text-subtle">{i.phase_detail}</div>}
                  </Td>
                  <Td className="text-center">
                    {i.scores?.overall != null ? <ScoreRing value={i.scores.overall} size={34} /> : <span className="text-subtle">—</span>}
                  </Td>
                  <Td className="tabular text-right">{i.pages_crawled || "—"}</Td>
                  <Td className="tabular text-right">{i.findings_count || "—"}</Td>
                  <Td className="capitalize text-muted">{i.depth}</Td>
                  <Td className="tabular text-muted">
                    {i.started_at && i.completed_at ? duration(new Date(i.completed_at).getTime() - new Date(i.started_at).getTime()) : "—"}
                  </Td>
                  <Td className="whitespace-nowrap text-muted">{ago(i.created_at)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </div>
  );
}
