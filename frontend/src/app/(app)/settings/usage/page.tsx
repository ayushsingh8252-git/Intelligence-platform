"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { num } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import { DailyColumns } from "@/components/charts";
import { SerpUsageSection } from "@/components/serp/usage";
import { Badge, Bar, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Stat, Table, Td, Th } from "@/components/ui";

interface Usage {
  period_days: number;
  investigations: number;
  investigation_limit: number;
  llm: { provider: string; model: string; status: string; calls: number; prompt_tokens: number; completion_tokens: number; est_cost_usd: number }[];
  daily_calls: { day: string; calls: number }[];
  cost_note: string;
}

export default function UsageSettings() {
  return (
    <div className="space-y-5">
      <WorkspaceUsage />
      <SerpUsageSection />
    </div>
  );
}

function WorkspaceUsage() {
  const q = useQuery({ queryKey: useWsKey("usage"), queryFn: () => api<Usage>("/workspaces/current/usage") });
  if (q.isLoading) return <LoadingBlock rows={6} />;
  if (q.error) return <ErrorState error={q.error} />;
  const u = q.data!;
  const calls = u.llm.reduce((s, r) => s + r.calls, 0);
  const ok = u.llm.filter((r) => r.status === "ok").reduce((s, r) => s + r.calls, 0);
  const tokens = u.llm.reduce((s, r) => s + r.prompt_tokens + r.completion_tokens, 0);
  const cost = u.llm.reduce((s, r) => s + r.est_cost_usd, 0);
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Investigations (30 days)"
          value={`${u.investigations} / ${u.investigation_limit}`}
          hint={<Bar value={u.investigations} max={Math.max(1, u.investigation_limit)} className="mt-1" />}
        />
        <Stat label="AI calls" value={num(calls)} hint={calls ? `${Math.round((ok / calls) * 100)}% succeeded` : "None yet"} />
        <Stat label="Tokens" value={num(tokens)} />
        <Stat label="Estimated AI cost" value={`$${cost.toFixed(4)}`} hint={u.cost_note} />
      </div>
      <Card>
        <CardHeader title="AI calls per day" description="Last 30 days, including failed or rate-limited attempts" />
        <div className="p-5">
          <DailyColumns data={u.daily_calls.map((d) => ({ day: d.day, count: d.calls }))} days={30} unit="calls" />
        </div>
      </Card>
      <Card>
        <CardHeader title="By model" />
        {u.llm.length === 0 ? (
          <EmptyState title="No AI usage yet" description="Usage appears here once an investigation runs." />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Provider / model</Th>
                <Th>Result</Th>
                <Th className="text-right">Calls</Th>
                <Th className="text-right">Prompt tokens</Th>
                <Th className="text-right">Completion tokens</Th>
                <Th className="text-right">Est. cost</Th>
              </tr>
            </thead>
            <tbody>
              {[...u.llm]
                .sort((a, b) => b.calls - a.calls)
                .map((r, i) => (
                  <tr key={i}>
                    <Td>
                      <span className="capitalize">{r.provider}</span> <span className="font-mono text-[12px] text-muted">{r.model}</span>
                    </Td>
                    <Td>
                      <Badge tone={r.status === "ok" ? "ok" : r.status === "rate_limited" ? "warn" : "err"}>{r.status.replace(/_/g, " ")}</Badge>
                    </Td>
                    <Td className="tabular text-right">{num(r.calls)}</Td>
                    <Td className="tabular text-right">{num(r.prompt_tokens)}</Td>
                    <Td className="tabular text-right">{num(r.completion_tokens)}</Td>
                    <Td className="tabular text-right">${r.est_cost_usd.toFixed(4)}</Td>
                  </tr>
                ))}
            </tbody>
          </Table>
        )}
      </Card>
    </div>
  );
}
