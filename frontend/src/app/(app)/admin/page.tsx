"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Activity, AlertTriangle, Building2, Cpu, Users, Wallet } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { ago, date, num } from "@/lib/format";
import { useSession } from "@/lib/session";
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Input,
  KV,
  LoadingBlock,
  PageHeader,
  Stat,
  Switch,
  Table,
  Tabs,
  Td,
  Th,
} from "@/components/ui";

type Tab = "overview" | "workspaces" | "users" | "usage" | "health" | "logs";

interface Overview {
  workspaces: number;
  users: number;
  investigations_30d: number;
  failed_30d: number;
  llm_calls_30d: number;
  llm_cost_30d: number;
}
interface WsRow {
  id: string;
  name: string;
  slug: string;
  plan: string;
  is_suspended: boolean;
  monthly_investigation_limit: number;
  members: number;
  investigations: number;
  created_at: string;
}
interface UserRow {
  id: string;
  email: string;
  name: string;
  is_active: boolean;
  is_platform_admin: boolean;
  last_login_at: string | null;
  created_at: string;
}
interface Check {
  ok: boolean;
  latency_ms?: number;
  error?: string;
  [k: string]: unknown;
}

export default function AdminPage() {
  const { me } = useSession();
  const [tab, setTab] = React.useState<Tab>("overview");
  if (!me.user.is_platform_admin)
    return <EmptyState title="Platform admins only" description="You don't have access to platform administration." />;
  return (
    <div>
      <PageHeader title="Platform admin" description="Every workspace on this installation" />
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "overview", label: "Overview" },
          { value: "workspaces", label: "Workspaces" },
          { value: "users", label: "Users" },
          { value: "usage", label: "AI usage" },
          { value: "health", label: "System health" },
          { value: "logs", label: "Logs & errors" },
        ]}
      />
      <div className="mt-5">
        {tab === "overview" && <OverviewTab />}
        {tab === "workspaces" && <WorkspacesTab />}
        {tab === "users" && <UsersTab />}
        {tab === "usage" && <UsageTab />}
        {tab === "health" && <HealthTab />}
        {tab === "logs" && <LogsTab />}
      </div>
    </div>
  );
}

function OverviewTab() {
  const q = useQuery({ queryKey: ["admin", "overview"], queryFn: () => api<Overview>("/admin/overview") });
  if (q.isLoading) return <LoadingBlock />;
  if (q.error) return <ErrorState error={q.error} />;
  const o = q.data!;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <Stat label="Workspaces" value={num(o.workspaces)} icon={Building2} />
      <Stat label="Users" value={num(o.users)} icon={Users} />
      <Stat label="Investigations (30d)" value={num(o.investigations_30d)} icon={Activity} />
      <Stat label="Failed investigations (30d)" value={num(o.failed_30d)} icon={AlertTriangle} />
      <Stat label="AI calls (30d)" value={num(o.llm_calls_30d)} icon={Cpu} />
      <Stat label="Estimated AI cost (30d)" value={`$${o.llm_cost_30d.toFixed(4)}`} icon={Wallet} />
    </div>
  );
}

function WorkspacesTab() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "workspaces"], queryFn: () => api<WsRow[]>("/admin/workspaces") });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<WsRow> }) => api(`/admin/workspaces/${id}`, { method: "PATCH", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "workspaces"] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (q.isLoading) return <LoadingBlock />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <Card>
      <Table>
        <thead>
          <tr>
            <Th>Workspace</Th>
            <Th>Plan</Th>
            <Th className="text-right">Members</Th>
            <Th className="text-right">Investigations</Th>
            <Th>Monthly limit</Th>
            <Th>Suspended</Th>
            <Th>Created</Th>
          </tr>
        </thead>
        <tbody>
          {q.data!.map((w) => (
            <tr key={w.id}>
              <Td>
                <div className="font-medium">{w.name}</div>
                <div className="font-mono text-[11px] text-subtle">{w.slug}</div>
              </Td>
              <Td>{w.plan}</Td>
              <Td className="tabular text-right">{w.members}</Td>
              <Td className="tabular text-right">{w.investigations}</Td>
              <Td>
                <Input
                  type="number"
                  className="h-8 w-24"
                  defaultValue={w.monthly_investigation_limit}
                  onBlur={(e) => {
                    const v = Number(e.target.value);
                    if (v !== w.monthly_investigation_limit) patch.mutate({ id: w.id, body: { monthly_investigation_limit: v } });
                  }}
                />
              </Td>
              <Td>
                <Switch checked={w.is_suspended} onChange={(v) => patch.mutate({ id: w.id, body: { is_suspended: v } })} />
              </Td>
              <Td className="text-muted">{date(w.created_at)}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}

function UsersTab() {
  const qc = useQueryClient();
  const { me } = useSession();
  const q = useQuery({ queryKey: ["admin", "users"], queryFn: () => api<UserRow[]>("/admin/users") });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<UserRow> }) => api(`/admin/users/${id}`, { method: "PATCH", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "users"] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (q.isLoading) return <LoadingBlock />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <Card>
      <Table>
        <thead>
          <tr>
            <Th>User</Th>
            <Th>Last sign-in</Th>
            <Th>Joined</Th>
            <Th>Active</Th>
            <Th>Platform admin</Th>
          </tr>
        </thead>
        <tbody>
          {q.data!.map((u) => (
            <tr key={u.id}>
              <Td>
                <div className="font-medium">{u.name}</div>
                <div className="text-[11.5px] text-subtle">{u.email}</div>
              </Td>
              <Td className="text-muted">{u.last_login_at ? ago(u.last_login_at) : "Never"}</Td>
              <Td className="text-muted">{date(u.created_at)}</Td>
              <Td>
                <Switch checked={u.is_active} disabled={u.id === me.user.id} onChange={(v) => patch.mutate({ id: u.id, body: { is_active: v } })} />
              </Td>
              <Td>
                <Switch
                  checked={u.is_platform_admin}
                  disabled={u.id === me.user.id}
                  onChange={(v) => patch.mutate({ id: u.id, body: { is_platform_admin: v } })}
                />
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}

function UsageTab() {
  const q = useQuery({
    queryKey: ["admin", "usage"],
    queryFn: () =>
      api<{ workspace: string; provider: string; model: string; status: string; calls: number; tokens: number; est_cost_usd: number; avg_latency_ms: number }[]>(
        "/admin/usage",
      ),
  });
  if (q.isLoading) return <LoadingBlock />;
  if (q.error) return <ErrorState error={q.error} />;
  if (!q.data!.length) return <EmptyState title="No AI usage in the last 30 days" />;
  return (
    <Card>
      <Table>
        <thead>
          <tr>
            <Th>Workspace</Th>
            <Th>Model</Th>
            <Th>Result</Th>
            <Th className="text-right">Calls</Th>
            <Th className="text-right">Tokens</Th>
            <Th className="text-right">Avg latency</Th>
            <Th className="text-right">Est. cost</Th>
          </tr>
        </thead>
        <tbody>
          {q.data!.map((r, i) => (
            <tr key={i}>
              <Td>{r.workspace}</Td>
              <Td>
                <span className="capitalize">{r.provider}</span> <span className="font-mono text-[12px] text-muted">{r.model}</span>
              </Td>
              <Td>
                <Badge tone={r.status === "ok" ? "ok" : r.status === "rate_limited" ? "warn" : "err"}>{r.status.replace(/_/g, " ")}</Badge>
              </Td>
              <Td className="tabular text-right">{num(r.calls)}</Td>
              <Td className="tabular text-right">{num(r.tokens)}</Td>
              <Td className="tabular text-right">{num(r.avg_latency_ms)} ms</Td>
              <Td className="tabular text-right">${r.est_cost_usd.toFixed(4)}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}

function HealthTab() {
  const q = useQuery({ queryKey: ["admin", "health"], queryFn: () => api<Record<string, Check>>("/admin/health"), refetchInterval: 15000 });
  if (q.isLoading) return <LoadingBlock />;
  if (q.error) return <ErrorState error={q.error} />;
  const h = q.data!;
  const workers = (h.workers?.list as { id: string; last_seen: string; alive: boolean; info: Record<string, unknown> }[]) ?? [];
  const chains = (h.llm?.chains as { tier: string; provider: string; model: string; configured: boolean; cooldown_seconds: number }[]) ?? [];
  const card = (k: string, title: string, body: React.ReactNode) => (
    <Card key={k}>
      <CardHeader title={title} action={<Badge tone={h[k]?.ok ? "ok" : "err"}>{h[k]?.ok ? "Healthy" : "Problem"}</Badge>} />
      <div className="space-y-1.5 p-5 text-[13px]">{body}</div>
    </Card>
  );
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {card("database", "Database", h.database.ok ? <KV k="Latency" v={`${h.database.latency_ms} ms`} /> : <p className="text-err">{h.database.error}</p>)}
      {card("redis", "Redis (events)", h.redis.ok ? <KV k="Latency" v={`${h.redis.latency_ms} ms`} /> : <p className="text-err">{h.redis.error}</p>)}
      {card(
        "workers",
        "Background workers",
        workers.length ? (
          workers.map((w) => (
            <KV key={w.id} k={<span className="font-mono text-[12px]">{w.id}</span>} v={<Badge tone={w.alive ? "ok" : "warn"}>{w.alive ? "alive" : `last seen ${ago(w.last_seen)}`}</Badge>} />
          ))
        ) : (
          <p className="text-err">No worker has ever reported in. Start one with “python -m app.workers.runner”.</p>
        ),
      )}
      {card(
        "queue",
        "Job queue",
        Object.entries(h.queue)
          .filter(([k]) => k !== "ok")
          .map(([k, v]) => <KV key={k} k={k} v={String(v)} />),
      )}
      {card(
        "storage",
        "Storage",
        <>
          <KV k="Free disk" v={`${h.storage.free_gb} GB`} />
          <KV k="Artifacts & reports" v={`${h.storage.data_mb} MB`} />
        </>,
      )}
      {card(
        "llm",
        "AI providers",
        <>
          {chains.map((c, i) => (
            <KV
              key={i}
              k={
                <span>
                  {c.tier} · <span className="font-mono text-[12px]">{c.provider}:{c.model}</span>
                </span>
              }
              v={!c.configured ? <Badge>No key</Badge> : c.cooldown_seconds ? <Badge tone="warn">cooldown {c.cooldown_seconds}s</Badge> : <Badge tone="ok">ready</Badge>}
            />
          ))}
          <p className="pt-1 text-[11.5px] text-subtle">{String(h.llm.note)}</p>
        </>,
      )}
    </div>
  );
}

function LogsTab() {
  const q = useQuery({
    queryKey: ["admin", "logs"],
    queryFn: () =>
      api<{
        audit: { id: string; action: string; email: string | null; target_type: string | null; created_at: string; meta: Record<string, unknown> }[];
        failed_investigations: { id: string; business_name: string; url: string; status: string; error: string | null; phase: string | null; updated_at: string }[];
        failed_jobs: { id: string; kind: string; last_error: string | null; created_at: string }[];
        llm_errors: { id: string; provider: string; model: string; status: string; error: string | null; purpose: string | null; created_at: string }[];
      }>("/admin/logs"),
  });
  if (q.isLoading) return <LoadingBlock />;
  if (q.error) return <ErrorState error={q.error} />;
  const l = q.data!;
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Failed or partial investigations" />
        {l.failed_investigations.length === 0 ? (
          <div className="p-5 text-[13px] text-muted">None.</div>
        ) : (
          <ul className="divide-y divide-border">
            {l.failed_investigations.map((i) => (
              <li key={i.id} className="px-5 py-2.5 text-[13px]">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{i.business_name}</span>
                  <Badge tone={i.status === "failed" ? "err" : "warn"}>{i.status.replace(/_/g, " ")}</Badge>
                  <span className="ml-auto text-xs text-subtle">{ago(i.updated_at)}</span>
                </div>
                <div className="text-xs text-muted">{i.error || i.phase || "—"}</div>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card>
        <CardHeader title="Recent AI errors and rate limits" description="Expected on free tiers. The router falls back to other models." />
        {l.llm_errors.length === 0 ? (
          <div className="p-5 text-[13px] text-muted">None.</div>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>Model</Th>
                <Th>Status</Th>
                <Th>Purpose</Th>
                <Th>Error</Th>
              </tr>
            </thead>
            <tbody>
              {l.llm_errors.slice(0, 50).map((e) => (
                <tr key={e.id}>
                  <Td className="whitespace-nowrap text-muted">{ago(e.created_at)}</Td>
                  <Td className="font-mono text-[12px]">
                    {e.provider}:{e.model}
                  </Td>
                  <Td>
                    <Badge tone={e.status === "rate_limited" ? "warn" : "err"}>{e.status}</Badge>
                  </Td>
                  <Td className="text-muted">{e.purpose ?? "—"}</Td>
                  <Td className="max-w-[360px] truncate text-xs text-muted" >{e.error ?? "—"}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <Card>
        <CardHeader title="Audit log" description="Most recent 200 actions across all workspaces" />
        <Table>
          <thead>
            <tr>
              <Th>When</Th>
              <Th>Who</Th>
              <Th>Action</Th>
              <Th>Target</Th>
            </tr>
          </thead>
          <tbody>
            {l.audit.map((a) => (
              <tr key={a.id}>
                <Td className="whitespace-nowrap text-muted">{ago(a.created_at)}</Td>
                <Td>{a.email ?? "system / client link"}</Td>
                <Td className="font-mono text-[12px]">{a.action}</Td>
                <Td className="text-muted">{a.target_type ?? "—"}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Card>
    </div>
  );
}
