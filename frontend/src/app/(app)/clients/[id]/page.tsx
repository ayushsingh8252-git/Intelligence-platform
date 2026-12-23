"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, ExternalLink, Pencil, Radar, Trash2 } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { ago, date, host, titleCase } from "@/lib/format";
import { useSession, useWsKey } from "@/lib/session";
import type { AuditRow, Client, Investigation, Proposal, Report, Task } from "@/lib/types";
import {
  Badge,
  Button,
  Card,

  ConfirmButton,
  ErrorState,
  KV,
  LoadingBlock,
  ScoreRing,
  StatusBadge,
  Table,
  Td,
  Th,
  Tabs,
} from "@/components/ui";
import { ClientFormModal } from "@/components/client-form";

interface ClientDetail {
  client: Client;
  investigations: Investigation[];
  reports: Report[];
  proposals: Proposal[];
  tasks: Task[];
  activity: AuditRow[];
  team: { user_id: string; name: string }[];
}

type Tab = "investigations" | "reports" | "proposals" | "tasks" | "activity";

export default function ClientPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { isOwner, canRun } = useSession();
  const q = useQuery({ queryKey: useWsKey("client", id), queryFn: () => api<ClientDetail>(`/clients/${id}`) });
  const [edit, setEdit] = React.useState(false);
  const [tab, setTab] = React.useState<Tab>("investigations");
  const del = useMutation({
    mutationFn: () => api(`/clients/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Client deleted");
      router.replace("/clients");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const d = q.data!;
  const c = d.client;
  const latest = d.investigations.find((i) => i.scores?.overall != null);
  return (
    <div>
      <Link href="/clients" className="mb-1.5 inline-flex items-center gap-1 text-xs text-subtle hover:text-fg">
        <ArrowLeft className="size-3" /> Clients
      </Link>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-[22px] font-semibold tracking-tight">{c.name}</h1>
            <Badge tone={c.status === "active" ? "ok" : c.status === "prospect" ? "accent" : "neutral"}>{c.status}</Badge>
          </div>
          {c.website && (
            <a href={c.website} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-[13px] text-muted hover:text-fg">
              {host(c.website)} <ExternalLink className="size-3" />
            </a>
          )}
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setEdit(true)}>
            <Pencil className="size-3.5" /> Edit
          </Button>
          {canRun && (
            <Button variant="primary" href={`/investigations/new?client=${c.id}`}>
              <Radar className="size-3.5" /> New investigation
            </Button>
          )}
          {isOwner && (
            <ConfirmButton
              title="Delete this client?"
              description="Their investigations, findings, reports and proposals are deleted too. This cannot be undone."
              confirmLabel="Delete client"
              onConfirm={() => del.mutateAsync()}
              variant="ghost"
              size="md"
            >
              <Trash2 className="size-4" />
            </ConfirmButton>
          )}
        </div>
      </div>

      <div className="mb-6 grid gap-4 lg:grid-cols-3">
        <Card className="p-5">
          <div className="flex items-center gap-4">
            <ScoreRing value={latest?.scores?.overall} size={64} />
            <div>
              <div className="text-sm font-semibold">Latest readiness score</div>
              <div className="text-xs text-muted">{latest ? `From ${date(latest.created_at)}` : "No completed investigation yet"}</div>
            </div>
          </div>
        </Card>
        <Card className="px-5 py-3">
          <div className="divide-y divide-border">
            <KV k="Industry" v={c.industry} />
            <KV k="Location" v={[c.city, c.country].filter(Boolean).join(", ") || "—"} />
            <KV k="Service areas" v={c.service_areas?.join(", ") || "—"} />
          </div>
        </Card>
        <Card className="px-5 py-3">
          <div className="divide-y divide-border">
            <KV k="Contact" v={c.contact_name} />
            <KV k="Email" v={c.contact_email} />
            <KV k="Phone" v={c.contact_phone} />
          </div>
        </Card>
      </div>
      {c.notes && (
        <Card className="mb-6 p-5">
          <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-subtle">Notes</div>
          <p className="whitespace-pre-line text-[13px]">{c.notes}</p>
        </Card>
      )}

      <Tabs<Tab>
        value={tab}
        onChange={setTab}
        className="mb-4"
        tabs={[
          { value: "investigations", label: "Investigations", count: d.investigations.length },
          { value: "reports", label: "Reports", count: d.reports.length },
          { value: "proposals", label: "Proposals", count: d.proposals.length },
          { value: "tasks", label: "Tasks", count: d.tasks.length },
          { value: "activity", label: "Activity" },
        ]}
      />
      <Card>
        {tab === "investigations" && (
          <Table>
            <thead>
              <tr>
                <Th>Date</Th>
                <Th>Status</Th>
                <Th className="text-center">Score</Th>
                <Th className="text-right">Findings</Th>
                <Th>Depth</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {d.investigations.map((i, idx) => {
                const prev = d.investigations.slice(idx + 1).find((x) => ["completed", "partially_completed"].includes(x.status));
                return (
                  <tr key={i.id} className="hover:bg-bg-subtle">
                    <Td>
                      <Link href={`/investigations/${i.id}`} className="font-medium hover:underline">
                        {date(i.created_at, true)}
                      </Link>
                    </Td>
                    <Td>
                      <StatusBadge status={i.status} />
                    </Td>
                    <Td className="text-center">{i.scores?.overall ?? "—"}</Td>
                    <Td className="tabular text-right">{i.findings_count}</Td>
                    <Td className="capitalize text-muted">{i.depth}</Td>
                    <Td className="text-right">
                      {prev && ["completed", "partially_completed"].includes(i.status) && (
                        <Link href={`/monitoring/compare?a=${prev.id}&b=${i.id}`} className="text-xs text-accent hover:underline">
                          Compare with previous
                        </Link>
                      )}
                    </Td>
                  </tr>
                );
              })}
              {!d.investigations.length && (
                <tr>
                  <Td colSpan={6} className="py-8 text-center text-xs text-subtle">
                    No investigations yet.
                  </Td>
                </tr>
              )}
            </tbody>
          </Table>
        )}
        {tab === "reports" && (
          <ul className="divide-y divide-border">
            {d.reports.map((r) => (
              <li key={r.id} className="flex items-center justify-between px-5 py-3 text-[13px]">
                <div>
                  <div className="font-medium">{r.title}</div>
                  <div className="text-xs text-subtle">
                    {r.number} · {date(r.created_at)} · {r.shared_with_client ? "shared with client" : "internal"}
                  </div>
                </div>
                <Badge tone={r.status === "ready" ? "ok" : r.status === "failed" ? "err" : "neutral"}>{r.status}</Badge>
              </li>
            ))}
            {!d.reports.length && <li className="px-5 py-8 text-center text-xs text-subtle">No reports yet.</li>}
            <li className="px-5 py-2 text-right">
              <Link className="text-xs text-accent hover:underline" href="/reports">
                Manage reports →
              </Link>
            </li>
          </ul>
        )}
        {tab === "proposals" && (
          <ul className="divide-y divide-border">
            {d.proposals.map((p) => (
              <li key={p.id}>
                <Link href={`/proposals/${p.id}`} className="flex items-center justify-between px-5 py-3 text-[13px] hover:bg-bg-subtle">
                  <div>
                    <div className="font-medium">{p.title}</div>
                    <div className="text-xs text-subtle">
                      {p.number} · {date(p.created_at)}
                    </div>
                  </div>
                  <StatusBadge kind="proposal" status={p.status} />
                </Link>
              </li>
            ))}
            {!d.proposals.length && <li className="px-5 py-8 text-center text-xs text-subtle">No proposals yet.</li>}
          </ul>
        )}
        {tab === "tasks" && (
          <ul className="divide-y divide-border">
            {d.tasks.map((t) => (
              <li key={t.id} className="flex items-center justify-between px-5 py-3 text-[13px]">
                <span>{t.title}</span>
                <span className="text-xs text-muted">
                  {titleCase(t.status)} · {t.priority}
                </span>
              </li>
            ))}
            {!d.tasks.length && <li className="px-5 py-8 text-center text-xs text-subtle">No tasks.</li>}
            <li className="px-5 py-2 text-right">
              <Link className="text-xs text-accent hover:underline" href="/tasks">
                Task board →
              </Link>
            </li>
          </ul>
        )}
        {tab === "activity" && (
          <ul className="divide-y divide-border">
            {d.activity.map((a) => (
              <li key={a.id} className="flex items-center justify-between px-5 py-2.5 text-[13px]">
                <span>
                  <b className="font-medium">{a.user_name ?? "Client / system"}</b> <span className="text-muted">{a.action.replace(/[._]/g, " ")}</span>
                </span>
                <span className="text-xs text-subtle">{ago(a.created_at)}</span>
              </li>
            ))}
            {!d.activity.length && <li className="px-5 py-8 text-center text-xs text-subtle">No activity yet.</li>}
          </ul>
        )}
      </Card>
      <ClientFormModal open={edit} onClose={() => setEdit(false)} client={c} />
    </div>
  );
}
