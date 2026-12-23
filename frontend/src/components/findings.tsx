"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, ExternalLink, ListTodo, MessageSquare, Quote, ShieldAlert, Download } from "lucide-react";
import { api, downloadFile, errorMessage } from "@/lib/api";
import {
  CATEGORY_LABELS,
  EVIDENCE_LABELS,
  SEVERITY_ORDER,
  ago,
  cn,
  date,
  path as urlPath,
  titleCase,
} from "@/lib/format";
import type { Finding, Task } from "@/lib/types";
import { useSession, useWsKey } from "@/lib/session";
import {
  Badge,
  Button,
  Callout,
  Drawer,
  EmptyState,
  EvidenceBadge,
  Input,
  KV,
  LoadingBlock,
  Select,
  SeverityBadge,
  Switch,
  Table,
  Td,
  Textarea,
  Th,
  ErrorState,
} from "@/components/ui";

export interface FindingFilters {
  severity: string;
  category: string;
  evidence_type: string;
  status: string;
  kind: string;
  q: string;
}

export const emptyFilters: FindingFilters = { severity: "", category: "", evidence_type: "", status: "", kind: "", q: "" };

export function FindingFiltersBar({
  value,
  onChange,
  exportQuery,
}: {
  value: FindingFilters;
  onChange: (v: FindingFilters) => void;
  exportQuery?: string;
}) {
  const set = (k: keyof FindingFilters) => (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) =>
    onChange({ ...value, [k]: e.target.value });
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Input placeholder="Search title or URL" aria-label="Search findings" value={value.q} onChange={set("q")} className="h-8 w-56" />
      <Select value={value.severity} onChange={set("severity")} className="h-8 w-36" aria-label="Severity">
        <option value="">All severities</option>
        {SEVERITY_ORDER.map((s) => (
          <option key={s} value={s}>
            {titleCase(s)}
          </option>
        ))}
      </Select>
      <Select value={value.category} onChange={set("category")} className="h-8 w-40" aria-label="Category">
        <option value="">All categories</option>
        {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </Select>
      <Select value={value.evidence_type} onChange={set("evidence_type")} className="h-8 w-44" aria-label="Evidence">
        <option value="">All evidence types</option>
        {Object.entries(EVIDENCE_LABELS).map(([k, v]) => (
          <option key={k} value={k}>
            {v.label}
          </option>
        ))}
      </Select>
      <Select value={value.kind} onChange={set("kind")} className="h-8 w-44" aria-label="Kind">
        <option value="">Issues & opps</option>
        <option value="issue">Issues</option>
        <option value="opportunity">Opportunities</option>
      </Select>
      <Select value={value.status} onChange={set("status")} className="h-8 w-52" aria-label="Status">
        <option value="">Active (not dismissed)</option>
        <option value="open">Open</option>
        <option value="reviewed">Reviewed</option>
        <option value="in_progress">In progress</option>
        <option value="resolved">Resolved</option>
        <option value="dismissed">Dismissed</option>
      </Select>
      {Object.values(value).some(Boolean) && (
        <Button size="sm" variant="ghost" onClick={() => onChange(emptyFilters)}>
          Clear
        </Button>
      )}
      {exportQuery !== undefined && (
        <Button
          size="sm"
          variant="secondary"
          className="ml-auto"
          onClick={() => downloadFile(`/findings/export.csv${exportQuery}`, "findings.csv").catch((e) => toast.error(errorMessage(e)))}
        >
          <Download className="size-3.5" /> Export CSV
        </Button>
      )}
    </div>
  );
}

export function filtersToQuery(f: FindingFilters, extra: Record<string, string | undefined> = {}) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries({ ...f, ...extra })) if (v) q.set(k, v);
  const s = q.toString();
  return s ? `?${s}` : "";
}

export function useFindings(query: string) {
  const key = useWsKey("findings", query);
  return useQuery({ queryKey: key, queryFn: () => api<Finding[]>(`/findings${query}`) });
}

export function FindingsTable({
  findings,
  onOpen,
  showBusiness,
}: {
  findings: Finding[];
  onOpen: (id: string) => void;
  showBusiness?: boolean;
}) {
  if (!findings.length)
    return <EmptyState icon={CheckCircle2} title="No findings match" description="Adjust the filters, or run an investigation to generate evidence-backed findings." />;
  return (
    <Table>
      <thead>
        <tr>
          <Th className="w-[96px]">Severity</Th>
          <Th>Finding</Th>
          {showBusiness && <Th>Client</Th>}
          <Th>Category</Th>
          <Th>Evidence</Th>
          <Th className="text-right">Priority</Th>
          <Th>Status</Th>
        </tr>
      </thead>
      <tbody>
        {findings.map((f) => (
          <tr key={f.id} onClick={() => onOpen(f.id)} className="cursor-pointer transition hover:bg-bg-subtle">
            <Td>
              <SeverityBadge severity={f.severity} />
            </Td>
            <Td className="max-w-[460px]">
              <div className="flex items-center gap-1.5">
                {f.kind === "opportunity" && <Badge tone="accent">Opportunity</Badge>}
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onOpen(f.id);
                  }}
                  className="truncate text-left font-medium outline-none hover:underline focus-visible:underline focus-visible:ring-2 focus-visible:ring-[var(--ring)] rounded-sm"
                >
                  {f.title}
                </button>
              </div>
              {f.affected_url && <div className="mt-0.5 truncate font-mono text-[11px] text-subtle">{urlPath(f.affected_url)}</div>}
            </Td>
            {showBusiness && <Td className="whitespace-nowrap text-muted">{f.business_name}</Td>}
            <Td className="whitespace-nowrap text-muted">{CATEGORY_LABELS[f.category] ?? f.category}</Td>
            <Td>
              <div className="flex items-center gap-1">
                <EvidenceBadge type={f.evidence_type} />
                {f.evidence_type === "ai_interpretation" && f.validated && (
                  <span title="Quoted evidence was verified verbatim against the crawled page">
                    <CheckCircle2 className="size-3.5 text-ok" />
                  </span>
                )}
              </div>
            </Td>
            <Td className="tabular text-right font-medium">{f.priority_score.toFixed(1)}</Td>
            <Td className="whitespace-nowrap text-muted">
              {titleCase(f.status)}
              {f.notes_count ? (
                <span className="ml-1.5 inline-flex items-center gap-0.5 text-[11px] text-subtle">
                  <MessageSquare className="size-3" />
                  {f.notes_count}
                </span>
              ) : null}
            </Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

interface FindingDetail {
  finding: Finding;
  notes: { id: string; body: string; user_name: string | null; created_at: string }[];
  tasks: Task[];
  roadmap: { id: string; objective: string; phase: string }[];
}

function EvidenceView({ f }: { f: Finding }) {
  const ev = f.evidence || {};
  const data = ev.data;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <EvidenceBadge type={f.evidence_type} />
        {ev.type && ev.type !== f.evidence_type && <Badge>{titleCase(String(ev.type))}</Badge>}
        <span className="text-xs text-subtle">Confidence {(f.confidence * 100).toFixed(0)}%</span>
        {f.evidence_type === "ai_interpretation" &&
          (f.validated ? (
            <Badge tone="ok">Quote verified on page</Badge>
          ) : ev.snippet ? (
            <Badge tone="warn">Quote not verified</Badge>
          ) : (
            <Badge>About absence — no quote</Badge>
          ))}
      </div>
      {ev.description && <p className="text-[13px] text-fg">{ev.description}</p>}
      {ev.snippet && (
        <blockquote className="flex gap-2 rounded-lg border border-border bg-bg-subtle p-3 text-[13px] italic text-fg">
          <Quote className="size-3.5 shrink-0 text-subtle" />
          {ev.snippet}
        </blockquote>
      )}
      {f.validation_note && <Callout tone="info">{f.validation_note}</Callout>}
      {ev.source_url && (
        <a href={ev.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-accent hover:underline">
          Source: {ev.source_url} <ExternalLink className="size-3" />
        </a>
      )}
      {ev.model && <div className="text-[11px] text-subtle">Interpreted by {ev.model}</div>}
      {data !== undefined && data !== null && (
        <details className="group rounded-lg border border-border">
          <summary className="cursor-pointer list-none px-3 py-2 text-xs font-medium text-muted hover:text-fg">Raw evidence data</summary>
          <pre className="max-h-80 overflow-auto border-t border-border bg-bg-subtle p-3 font-mono text-[11px] leading-relaxed text-fg">
            {JSON.stringify(data, null, 2)}
          </pre>
        </details>
      )}
    </div>
  );
}

export function FindingDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { isViewer } = useSession();
  const qc = useQueryClient();
  const key = useWsKey("finding", id);
  const q = useQuery({ queryKey: key, queryFn: () => api<FindingDetail>(`/findings/${id}`), enabled: !!id });
  const [note, setNote] = React.useState("");
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: key });
    qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("findings") });
  };
  const patch = useMutation({
    mutationFn: (body: Record<string, unknown>) => api(`/findings/${id}`, { method: "PATCH", body }),
    onSuccess: invalidate,
    onError: (e) => toast.error(errorMessage(e)),
  });
  const addNote = useMutation({
    mutationFn: () => api(`/findings/${id}/notes`, { method: "POST", body: { body: note } }),
    onSuccess: () => {
      setNote("");
      invalidate();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const toTask = useMutation({
    mutationFn: () => api(`/findings/${id}/task`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Task created");
      invalidate();
      qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("tasks") });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const f = q.data?.finding;
  return (
    <Drawer open={!!id} onClose={onClose} title={f ? f.title : "Finding"} width={620}>
      {q.isLoading && <LoadingBlock rows={6} />}
      {q.error && <ErrorState error={q.error} retry={() => q.refetch()} />}
      {f && q.data && (
        <div className="space-y-6 p-5">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={f.severity} />
            <Badge tone={f.kind === "opportunity" ? "accent" : "neutral"}>{f.kind === "opportunity" ? "Opportunity" : "Issue"}</Badge>
            <Badge>{CATEGORY_LABELS[f.category] ?? f.category}</Badge>
            <span className="text-xs text-subtle">Found {ago(f.created_at)}</span>
          </div>
          {f.description && <p className="text-sm text-fg">{f.description}</p>}

          <section>
            <h4 className="mb-2 text-[12.5px] font-medium text-subtle">Evidence</h4>
            <EvidenceView f={f} />
          </section>

          {(f.affected_url || f.affected_urls.length > 0) && (
            <section>
              <h4 className="mb-2 text-[12.5px] font-medium text-subtle">Affected URLs</h4>
              <ul className="space-y-1">
                {[...new Set([f.affected_url, ...f.affected_urls].filter(Boolean) as string[])].slice(0, 20).map((u) => (
                  <li key={u}>
                    <a href={u} target="_blank" rel="noreferrer" className="break-all font-mono text-xs text-accent hover:underline">
                      {u}
                    </a>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="grid gap-4 sm:grid-cols-2">
            <div>
              <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Business impact</h4>
              <p className="text-[13px] text-fg">{f.business_impact || "—"}</p>
            </div>
            <div>
              <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Recommended action</h4>
              <p className="text-[13px] text-fg">{f.recommended_action || "—"}</p>
            </div>
          </section>

          <section className="rounded-lg border border-border p-3">
            <h4 className="mb-1 text-[12.5px] font-medium text-subtle">Priority score {f.priority_score.toFixed(1)}</h4>
            <div className="divide-y divide-border">
              {Object.entries(f.priority_breakdown || {}).map(([k, v]) => (
                <KV key={k} k={titleCase(k)} v={typeof v === "number" ? v.toFixed(2) : String(v)} />
              ))}
              <KV k="Effort" v={titleCase(f.effort)} />
            </div>
          </section>

          {!isViewer && (
            <section className="space-y-3">
              <h4 className="text-[12.5px] font-medium text-subtle">Workflow</h4>
              <div className="flex flex-wrap items-center gap-3">
                <Select
                  className="h-8 w-44"
                  value={f.status}
                  onChange={(e) => patch.mutate({ status: e.target.value })}
                  aria-label="Finding status"
                >
                  {["open", "reviewed", "in_progress", "resolved", "dismissed"].map((s) => (
                    <option key={s} value={s}>
                      {titleCase(s)}
                    </option>
                  ))}
                </Select>
                <Switch
                  checked={f.client_visible}
                  onChange={(v) => patch.mutate({ client_visible: v })}
                  label="Visible to client"
                />
                <Button size="sm" variant="secondary" loading={toTask.isPending} onClick={() => toTask.mutate()}>
                  <ListTodo className="size-3.5" /> Create task
                </Button>
              </div>
              {f.status === "resolved" && (
                <p className="text-xs text-subtle">
                  &ldquo;Resolved&rdquo; is your team&apos;s workflow state. It is verified only when a later investigation re-runs the same check.
                </p>
              )}
              {q.data.tasks.length > 0 && (
                <div className="text-xs text-muted">
                  Linked tasks:{" "}
                  {q.data.tasks.map((t) => (
                    <Link key={t.id} href="/tasks" className="mr-2 text-accent hover:underline">
                      {t.title.slice(0, 50)} ({titleCase(t.status)})
                    </Link>
                  ))}
                </div>
              )}
              {q.data.roadmap.length > 0 && (
                <div className="text-xs text-muted">
                  In roadmap: {q.data.roadmap.map((r) => `${r.objective} (${r.phase})`).join("; ")}
                </div>
              )}
            </section>
          )}

          {!isViewer && (
            <section>
              <h4 className="mb-2 text-[12.5px] font-medium text-subtle">Notes</h4>
              <div className="space-y-2">
                {q.data.notes.map((n) => (
                  <div key={n.id} className="rounded-lg border border-border bg-bg-subtle p-2.5">
                    <div className="text-[11px] text-subtle">
                      {n.user_name ?? "Someone"} · {date(n.created_at, true)}
                    </div>
                    <div className="mt-0.5 whitespace-pre-wrap text-[13px]">{n.body}</div>
                  </div>
                ))}
                <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add an internal note…" className="min-h-[64px]" />
                <div className="flex justify-end">
                  <Button size="sm" variant="primary" disabled={!note.trim()} loading={addNote.isPending} onClick={() => addNote.mutate()}>
                    Add note
                  </Button>
                </div>
              </div>
            </section>
          )}
          {f.merged_from?.length > 0 && (
            <p className="flex items-center gap-1.5 text-xs text-subtle">
              <ShieldAlert className="size-3.5" /> Merged from {f.merged_from.length} overlapping agent finding(s).
            </p>
          )}
          <div className={cn("text-[11px] text-subtle")}>
            Finding {f.id.slice(0, 8)} · check <span className="font-mono">{f.check_id}</span> · agent {f.agent_key}
          </div>
        </div>
      )}
    </Drawer>
  );
}
