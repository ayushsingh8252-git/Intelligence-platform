"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Briefcase, CheckCircle2, Clock, FileText, Radar, Wallet } from "lucide-react";
import { api } from "@/lib/api";
import { CATEGORY_LABELS, ago, host, isTerminal } from "@/lib/format";
import { useSession, useWsKey } from "@/lib/session";
import type { AuditRow, Client, Finding, Investigation } from "@/lib/types";
import { DailyColumns, HBarList } from "@/components/charts";
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingBlock,
  PageHeader,
  ScoreRing,
  Segmented,
  Select,
  SeverityBadge,
  Stat,
  StatusBadge,
} from "@/components/ui";

interface Dashboard {
  period_days: number;
  stats: {
    clients: number;
    investigations: number;
    completed: number;
    pending: number;
    reports: number;
    proposals: number;
    proposal_status: Record<string, number>;
    llm_calls: number;
  };
  recent: Investigation[];
  high_priority: (Finding & { business_name: string })[];
  activity: AuditRow[];
  daily_investigations: { day: string; count: number }[];
  findings_by_category: Record<string, number>;
}

function activityText(a: AuditRow) {
  const m = a.meta as Record<string, string>;
  const map: Record<string, string> = {
    "investigation.created": `started an investigation of ${m?.url ? host(m.url) : "a site"}`,
    "investigation.rerun": "re-ran an investigation",
    "investigation.cancel_requested": "cancelled an investigation",
    "investigation.deleted": "deleted an investigation",
    "report.generated": "generated a report",
    "report.downloaded": "downloaded a report",
    "report.share_toggled": "changed report sharing",
    "proposal.created": "created a proposal",
    "proposal.sent": "marked a proposal sent",
    "proposal.accepted": "recorded a proposal as accepted",
    "proposal.rejected": "recorded a proposal as rejected",
    "proposal.accepted_by_client": "— client accepted a proposal",
    "proposal.rejected_by_client": "— client rejected a proposal",
    "share.created": "created a share link",
    "share.revoked": "revoked a share link",
    "client.created": `added client ${m?.name ?? ""}`,
    "client.updated": "updated a client",
    "finding.updated": "updated a finding",
    "task.created": "created a task",
    "task.created_from_finding": "turned a finding into a task",
    "member.invited": `invited ${m?.email ?? "a member"}`,
    "schedule.created": "scheduled monitoring",
    "workspace.branding_updated": "updated branding",
    "integration.key_saved": "connected an integration",
    "service.updated": "updated a service",
  };
  return map[a.action] ?? a.action.replace(/[._]/g, " ");
}

export default function DashboardPage() {
  const { me, workspace, canRun } = useSession();
  const [days, setDays] = React.useState("30");
  const [client, setClient] = React.useState("");
  const clients = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients") });
  const q = useQuery({
    queryKey: useWsKey("dashboard", days, client),
    queryFn: () => api<Dashboard>(`/dashboard?days=${days}${client ? `&client_id=${client}` : ""}`),
    refetchInterval: (qq) => (qq.state.data?.stats.pending ? 6000 : false),
  });
  const d = q.data;
  const first = me.user.name.split(" ")[0];

  return (
    <div>
      <PageHeader
        title={`Welcome back, ${first}`}
        description={`${workspace.brand_name || workspace.name} — what your agents found, what's running, and what needs attention.`}
        actions={
          <>
            <Select className="h-8 w-44" value={client} onChange={(e) => setClient(e.target.value)} aria-label="Client filter">
              <option value="">All clients</option>
              {(clients.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
            <Segmented
              value={days}
              onChange={setDays}
              options={[
                { value: "7", label: "7d" },
                { value: "30", label: "30d" },
                { value: "90", label: "90d" },
              ]}
            />
          </>
        }
      />
      {q.isLoading ? (
        <LoadingBlock rows={8} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : d && d.stats.investigations === 0 && d.recent.length === 0 ? (
        <Card>
          <EmptyState
            icon={Radar}
            title="Run your first investigation"
            description="Point the agent team at a client website. You'll watch the crawl, the live browser and every agent's reasoning, then get findings, a roadmap, a report and a proposal."
            action={
              canRun ? (
                <Button variant="primary" href="/investigations/new">
                  New investigation
                </Button>
              ) : undefined
            }
          />
        </Card>
      ) : (
        d && (
          <div className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <Stat label="Clients" value={d.stats.clients} icon={Briefcase} href="/clients" />
              <Stat label="Investigations" value={d.stats.investigations} hint={`last ${days} days`} icon={Radar} href="/investigations" />
              <Stat label="Completed" value={d.stats.completed} icon={CheckCircle2} hint={`${d.stats.pending} running or queued`} />
              <Stat label="Reports ready" value={d.stats.reports} icon={FileText} href="/reports" />
              <Stat
                label="Proposals"
                value={d.stats.proposals}
                icon={Wallet}
                href="/proposals"
                hint={
                  Object.keys(d.stats.proposal_status).length
                    ? Object.entries(d.stats.proposal_status)
                        .map(([k, v]) => `${v} ${k}`)
                        .join(" · ")
                    : "none yet"
                }
              />
            </div>

            <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
              <Card>
                <CardHeader title="Recent investigations" action={<Button size="sm" variant="ghost" href="/investigations">View all</Button>} />
                <ul className="divide-y divide-border">
                  {d.recent.map((i) => (
                    <li key={i.id}>
                      <Link href={`/investigations/${i.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-bg-subtle">
                        {i.scores?.overall != null ? <ScoreRing value={i.scores.overall} size={38} /> : <div className="grid size-[38px] place-items-center rounded-full bg-bg-muted"><Clock className="size-4 text-subtle" /></div>}
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-[13.5px] font-medium">{i.business_name}</div>
                          <div className="truncate text-[11.5px] text-subtle">
                            {host(i.url)} · {ago(i.created_at)}
                            {!isTerminal(i.status) && i.phase_detail ? ` · ${i.phase_detail}` : ""}
                          </div>
                        </div>
                        <div className="text-right text-[11.5px] text-muted">
                          <StatusBadge status={i.status} />
                          {i.findings_count > 0 && <div className="mt-1">{i.findings_count} findings</div>}
                        </div>
                      </Link>
                    </li>
                  ))}
                  {!d.recent.length && <li className="px-5 py-6 text-center text-xs text-subtle">No investigations in this view.</li>}
                </ul>
              </Card>
              <Card>
                <CardHeader title="Investigations per day" description={`Last ${days} days`} />
                <div className="p-4">
                  <DailyColumns data={d.daily_investigations} days={Number(days)} unit="investigations" />
                </div>
                <div className="border-t border-border px-5 py-3">
                  <div className="mb-3 text-[13px] font-semibold">Findings by category</div>
                  {Object.keys(d.findings_by_category).length ? (
                    <HBarList
                      rows={Object.entries(d.findings_by_category)
                        .sort((a, b) => b[1] - a[1])
                        .slice(0, 7)
                        .map(([k, v]) => ({ key: k, label: CATEGORY_LABELS[k] ?? k, value: v }))}
                    />
                  ) : (
                    <p className="text-xs text-subtle">No findings in this period.</p>
                  )}
                </div>
              </Card>
            </div>

            <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
              <Card>
                <CardHeader title="High-priority open findings" description="Critical and high severity, ranked by priority score" action={<Button size="sm" variant="ghost" href="/findings?severity=critical,high">All findings</Button>} />
                <ul className="divide-y divide-border">
                  {d.high_priority.map((f) => (
                    <li key={f.id}>
                      <Link href={`/investigations/${f.investigation_id}?tab=findings`} className="flex items-start gap-3 px-5 py-3 hover:bg-bg-subtle">
                        <SeverityBadge severity={f.severity} />
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-[13px] font-medium">{f.title}</div>
                          <div className="text-[11.5px] text-subtle">
                            {f.business_name} · {CATEGORY_LABELS[f.category] ?? f.category}
                          </div>
                        </div>
                        <span className="tabular text-[12px] text-muted">{f.priority_score.toFixed(1)}</span>
                      </Link>
                    </li>
                  ))}
                  {!d.high_priority.length && <li className="px-5 py-6 text-center text-xs text-subtle">No open critical or high findings.</li>}
                </ul>
              </Card>
              <Card>
                <CardHeader title="Team activity" />
                <ul className="space-y-0 px-5 py-2">
                  {d.activity.map((a) => (
                    <li key={a.id} className="flex gap-2.5 py-2 text-[12.5px]">
                      <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-border-strong" />
                      <div className="min-w-0">
                        <span className="font-medium">{a.user_name ?? "System"}</span> <span className="text-muted">{activityText(a)}</span>
                        <div className="text-[11px] text-subtle">{ago(a.created_at)}</div>
                      </div>
                    </li>
                  ))}
                  {!d.activity.length && <li className="py-4 text-center text-xs text-subtle">No activity yet.</li>}
                </ul>
                <div className="border-t border-border px-5 py-2.5 text-[11.5px] text-subtle">
                  {d.stats.llm_calls} successful AI model calls in this period · <Link className="hover:text-fg" href="/settings/usage">usage</Link>
                </div>
              </Card>
            </div>
          </div>
        )
      )}
    </div>
  );
}
