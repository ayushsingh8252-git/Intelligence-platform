"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Plus, Radar, Search } from "lucide-react";
import { api } from "@/lib/api";
import { ago, duration, host, isTerminal } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useSession, useWsKey } from "@/lib/session";
import type { Investigation } from "@/lib/types";
import { Button, Card, EmptyState, ErrorState, Input, LoadingBlock, PageHeader, ScoreRing, Select, StatusBadge, Table, Td, Th, stagger } from "@/components/ui";
import { QuickStart } from "@/components/quick-start";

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
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-subtle" aria-hidden />
            <Input
              placeholder="Search business or URL"
              aria-label="Search investigations"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="h-8 pl-8"
            />
          </div>
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="h-8 w-full sm:w-48" aria-label="Status">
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
          q || status ? (
            <EmptyState icon={Search} title="No investigations match" description="Try a different search or status." />
          ) : (
            <div className="enter mx-auto flex max-w-xl flex-col items-center px-5 py-14 text-center">
              <div className="mb-3 grid size-10 place-items-center rounded-xl border border-border bg-bg-subtle shadow-card">
                <Radar className="size-5 text-subtle" />
              </div>
              <div className="text-sm font-semibold text-fg">No investigations yet</div>
              <p className="mt-1 max-w-sm text-[13px] text-muted">Paste a website to crawl it and put the agent team to work.</p>
              {canRun && (
                <div className="mt-6 w-full text-left">
                  <QuickStart size="md" autoFocus />
                </div>
              )}
            </div>
          )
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
              {rows.map((i, n) => (
                <tr
                  key={i.id}
                  className="enter-row cursor-pointer transition-colors duration-150 hover:bg-bg-subtle"
                  style={stagger(n)}
                  onClick={() => router.push(`/investigations/${i.id}`)}
                >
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
