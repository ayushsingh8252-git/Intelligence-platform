"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowLeft, Check, ExternalLink, Pencil, Play, Plus, Sparkles, Trash2, X } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { cn, date, duration } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import {
  Badge,
  Button,
  Callout,
  Card,
  CardHeader,
  ConfirmButton,
  Drawer,
  EmptyState,
  ErrorState,
  Input,
  LoadingBlock,
  Select,
  Switch,
  Table,
  Td,
  Th,
  Unavailable,
} from "@/components/ui";
import { HBarList } from "@/components/charts";
import { ProjectForm, type VisProject, type VisProvider } from "@/components/visibility";
import { ProviderIcon } from "@/components/brand-icons";

interface Prompt {
  id: string;
  text: string;
  topic: string | null;
  source: string;
  approved: boolean;
  active: boolean;
}
interface Run {
  id: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  error: string | null;
  summary: {
    responses?: number;
    failed?: number;
    brand_mentions?: number;
    by_provider?: Record<string, { responses: number; brand_mentions: number }>;
    competitor_mentions?: Record<string, number>;
    citation_domains?: Record<string, number>;
    providers_not_connected?: string[];
  };
}
interface Result {
  id: string;
  prompt_text: string;
  provider: string;
  model: string;
  method: string;
  response_text: string | null;
  brand_mentioned: boolean;
  brand_position: number | null;
  competitor_mentions: { name: string; position?: number }[];
  sentiment: string | null;
  citations: { url: string; title?: string }[];
  status: string;
  error: string | null;
  latency_ms: number;
}
interface Detail {
  project: VisProject;
  prompts: Prompt[];
  runs: Run[];
  trend: { run_id: string; at: string; responses: number; brand_mentions: number; by_provider: Record<string, { responses: number; brand_mentions: number }> }[];
}

const pct = (a = 0, b = 0) => (b ? Math.round((a / b) * 100) : 0);

export default function VisibilityProjectPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const key = useWsKey("vis-project", id);
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<Detail>(`/visibility/projects/${id}`),
    refetchInterval: (qq) => (qq.state.data?.runs.some((r) => ["queued", "running"].includes(r.status)) ? 3000 : false),
  });
  const providers = useQuery({ queryKey: useWsKey("vis-providers"), queryFn: () => api<VisProvider[]>("/visibility/providers") });
  const [runId, setRunId] = React.useState<string | null>(null);
  const latestDone = q.data?.runs.find((r) => r.status === "completed");
  const selRun = runId ?? latestDone?.id ?? null;
  const runQ = useQuery({ queryKey: useWsKey("vis-run", selRun), queryFn: () => api<{ run: Run; results: Result[] }>(`/visibility/runs/${selRun}`), enabled: !!selRun });
  const [newPrompt, setNewPrompt] = React.useState("");
  const [edit, setEdit] = React.useState(false);
  const [open, setOpen] = React.useState<Result | null>(null);

  const setData = (d: Detail) => qc.setQueryData(key, d);
  const suggest = useMutation({
    mutationFn: () => api<Detail>(`/visibility/projects/${id}/suggest`, { method: "POST" }),
    onSuccess: (d) => {
      setData(d);
      toast.success("Suggested prompts added for review");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const add = useMutation({
    mutationFn: () => api<Detail>(`/visibility/projects/${id}/prompts`, { method: "POST", body: { text: newPrompt, approved: true } }),
    onSuccess: (d) => {
      setData(d);
      setNewPrompt("");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const patchPrompt = useMutation({
    mutationFn: ({ pid, body }: { pid: string; body: Partial<Prompt> }) => api(`/visibility/prompts/${pid}`, { method: "PATCH", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const delPrompt = useMutation({
    mutationFn: (pid: string) => api(`/visibility/prompts/${pid}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const run = useMutation({
    mutationFn: () => api<Run>(`/visibility/projects/${id}/runs`, { method: "POST" }),
    onSuccess: (r) => {
      toast.success("Measurement started");
      setRunId(r.id);
      qc.invalidateQueries({ queryKey: key });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const del = useMutation({
    mutationFn: () => api(`/visibility/projects/${id}`, { method: "DELETE" }),
    onSuccess: () => router.replace("/visibility"),
  });

  // keep the selected run's results fresh while it is running
  React.useEffect(() => {
    if (selRun) qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("vis-run") && x.queryKey.includes(selRun) });
  }, [q.data, selRun, qc]);

  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const d = q.data!;
  const p = d.project;
  const running = d.runs.find((r) => ["queued", "running"].includes(r.status));
  const approved = d.prompts.filter((x) => x.approved && x.active).length;
  const results = runQ.data?.results ?? [];
  const sr = runQ.data?.run;
  const provLabel = (k: string) => providers.data?.find((x) => x.key === k)?.label ?? k;
  const prompts = [...new Set(results.map((r) => r.prompt_text))];
  const provs = [...new Set(results.map((r) => r.provider))];

  return (
    <div>
      <Link href="/visibility" className="mb-1.5 inline-flex items-center gap-1 text-xs text-subtle hover:text-fg">
        <ArrowLeft className="size-3" /> AI Visibility
      </Link>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-display text-[28px] leading-tight">{p.brand_name}</h1>
          <p className="mt-1 text-[13px] text-muted">
            {[p.brand_domain, p.industry, [p.city, p.country].filter(Boolean).join(", ")].filter(Boolean).join(" · ")}
            {p.aliases.length > 0 && ` · also matched as ${p.aliases.join(", ")}`}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setEdit(true)}>
            <Pencil className="size-3.5" /> Edit
          </Button>
          <Button variant="primary" loading={run.isPending || !!running} disabled={!approved} onClick={() => run.mutate()}>
            <Play className="size-3.5" /> {running ? "Measuring…" : "Run measurement"}
          </Button>
          <ConfirmButton title="Delete this project and all its runs?" onConfirm={() => del.mutateAsync()} size="md">
            <Trash2 className="size-4" />
          </ConfirmButton>
        </div>
      </div>

      <div className="mb-5 grid gap-3 lg:grid-cols-4">
        {(providers.data ?? []).map((pv) => {
          const on = p.providers.includes(pv.key);
          const bp = latestDone?.summary.by_provider?.[pv.key];
          return (
            <div key={pv.key} className={cn("rounded-xl border p-3.5", pv.connected ? "border-border bg-surface shadow-card" : "border-dashed border-border bg-bg-subtle")}>
              <div className="flex items-center justify-between gap-2 text-[12.5px] font-medium">
                <span className="flex min-w-0 items-center gap-1.5">
                  <ProviderIcon provider={pv.key} className={cn("size-4 shrink-0", !pv.connected && "text-subtle")} />
                  <span className="truncate">{pv.label}</span>
                </span>
                {!pv.connected ? <Badge>Not connected</Badge> : !on ? <Badge>Off</Badge> : pv.grounded ? <Badge tone="accent">grounded</Badge> : null}
              </div>
              {pv.connected && on ? (
                <>
                  <div className="tabular font-display mt-2 text-[28px]">{bp ? `${pct(bp.brand_mentions, bp.responses)}%` : "—"}</div>
                  <div className="text-[11px] text-subtle">{bp ? `mentioned in ${bp.brand_mentions} of ${bp.responses} answers (last run)` : "no completed run yet"}</div>
                </>
              ) : (
                <div className="mt-2 text-[11.5px] text-subtle">{pv.method}</div>
              )}
            </div>
          );
        })}
      </div>

      {running && (
        <Callout tone="info" className="mb-5" title="Measurement in progress">
          Each approved prompt is sent to every selected provider. Results appear when the run finishes.
        </Callout>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.25fr_1fr]">
        <Card>
          <CardHeader
            title={`Prompts (${approved} active and approved)`}
            description="Unbranded questions customers ask. Only approved, active prompts are measured. Maximum 15 per run."
            action={
              <Button size="sm" variant="secondary" loading={suggest.isPending} onClick={() => suggest.mutate()}>
                <Sparkles className="size-3.5" /> Suggest with AI
              </Button>
            }
          />
          <ul className="divide-y divide-border">
            {d.prompts.map((pr) => (
              <li key={pr.id} className="flex items-center gap-3 px-5 py-2.5">
                <div className="min-w-0 flex-1">
                  <div className={cn("text-[13px]", !pr.approved && "text-muted")}>{pr.text}</div>
                  <div className="mt-0.5 flex gap-1.5 text-[11px] text-subtle">
                    {pr.source === "ai_suggested" ? <Badge tone="accent">AI suggested</Badge> : <Badge>Added by you</Badge>}
                    {!pr.approved && <Badge tone="warn">Needs approval</Badge>}
                  </div>
                </div>
                {!pr.approved ? (
                  <Button size="xs" variant="secondary" onClick={() => patchPrompt.mutate({ pid: pr.id, body: { approved: true } })}>
                    <Check className="size-3" /> Approve
                  </Button>
                ) : (
                  <Switch checked={pr.active} onChange={(v) => patchPrompt.mutate({ pid: pr.id, body: { active: v } })} />
                )}
                <Button size="xs" variant="ghost" onClick={() => delPrompt.mutate(pr.id)} aria-label="Delete prompt">
                  <X className="size-3.5" />
                </Button>
              </li>
            ))}
            {!d.prompts.length && <li className="px-5 py-6 text-center text-xs text-subtle">No prompts yet. Suggest some, or add your own.</li>}
          </ul>
          <div className="flex gap-2 border-t border-border p-3">
            <Input value={newPrompt} onChange={(e) => setNewPrompt(e.target.value)} placeholder="e.g. Which agency is best for local SEO in Vadodara?" onKeyDown={(e) => e.key === "Enter" && newPrompt.length >= 5 && add.mutate()} />
            <Button variant="secondary" disabled={newPrompt.length < 5} loading={add.isPending} onClick={() => add.mutate()}>
              <Plus className="size-3.5" /> Add
            </Button>
          </div>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader title="Mention rate over time" description="Share of successful answers that mention the brand, per completed run" />
            <div className="p-4">
              {d.trend.length >= 2 ? (
                <div className="h-[190px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={d.trend.map((t) => ({ label: date(t.at), rate: pct(t.brand_mentions, t.responses), n: t.responses }))} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke="var(--grid)" />
                      <XAxis dataKey="label" tick={{ fontSize: 11, fill: "var(--fg-subtle)" }} tickLine={false} axisLine={false} />
                      <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: "var(--fg-subtle)" }} tickLine={false} axisLine={false} />
                      <Tooltip
                        content={({ active, payload, label }) =>
                          active && payload?.length ? (
                            <div className="rounded-lg border border-border bg-surface-raised px-2.5 py-1.5 text-xs shadow-pop">
                              <div className="text-subtle">{label}</div>
                              <div className="font-semibold">
                                {payload[0].value}% of {(payload[0].payload as { n: number }).n} answers
                              </div>
                            </div>
                          ) : null
                        }
                      />
                      <Line type="monotone" dataKey="rate" stroke="var(--accent)" strokeWidth={2} dot={{ r: 4, fill: "var(--accent)", stroke: "var(--surface)", strokeWidth: 2 }} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <Unavailable title={d.trend.length ? "One run so far" : "No completed runs"} detail="The trend appears after two completed measurements. Schedule regular runs to track change." />
              )}
            </div>
          </Card>
          <Card>
            <CardHeader title="Share of voice (selected run)" description="How many answers mentioned each brand" />
            <div className="p-5">
              {sr?.summary?.responses ? (
                <HBarList
                  rows={[
                    { key: "__brand", label: <b>{p.brand_name}</b>, value: sr.summary.brand_mentions ?? 0 },
                    ...Object.entries(sr.summary.competitor_mentions ?? {})
                      .sort((a, b) => b[1] - a[1])
                      .slice(0, 8)
                      .map(([k, v]) => ({ key: k, label: k, value: v })),
                  ]}
                  max={sr.summary.responses}
                  format={(v) => `${v} / ${sr.summary.responses}`}
                />
              ) : (
                <p className="text-xs text-subtle">No results yet.</p>
              )}
            </div>
          </Card>
        </div>
      </div>

      <Card className="mt-5">
        <CardHeader
          title="Results"
          description={sr ? `Run of ${date(sr.created_at, true)} · ${sr.summary?.responses ?? 0} answers · ${sr.summary?.failed ?? 0} failed` : "Run a measurement to see results"}
          action={
            d.runs.length > 0 && (
              <Select className="h-8 w-60" value={selRun ?? ""} onChange={(e) => setRunId(e.target.value)} aria-label="Run">
                {d.runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {date(r.created_at, true)} — {r.status}
                  </option>
                ))}
              </Select>
            )
          }
        />
        {!selRun ? (
          <EmptyState icon={Sparkles} title="No measurements yet" description="Approve prompts, then run a measurement." />
        ) : runQ.isLoading ? (
          <LoadingBlock rows={5} />
        ) : sr && ["queued", "running"].includes(sr.status) ? (
          <div className="p-6 text-center text-sm text-muted">Measuring… results appear when the run completes.</div>
        ) : sr?.status === "failed" ? (
          <Callout tone="err" className="m-5">
            {sr.error ?? "The run failed."}
          </Callout>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Prompt</Th>
                {provs.map((pv) => (
                  <Th key={pv} className="text-center">
                    <span className="inline-flex items-center gap-1.5">
                      <ProviderIcon provider={pv} className="size-3.5 shrink-0" />
                      {provLabel(pv)}
                    </span>
                  </Th>
                ))}
              </tr>
            </thead>
            <tbody>
              {prompts.map((pt) => (
                <tr key={pt}>
                  <Td className="max-w-[360px] text-[12.5px]">{pt}</Td>
                  {provs.map((pv) => {
                    const r = results.find((x) => x.prompt_text === pt && x.provider === pv);
                    if (!r) return <Td key={pv} className="text-center text-subtle">—</Td>;
                    return (
                      <Td key={pv} className="text-center">
                        <button onClick={() => setOpen(r)} className="mx-auto inline-flex flex-col items-center rounded-md px-2 py-1 hover:bg-bg-muted">
                          {r.status !== "ok" ? (
                            <Badge tone="err">error</Badge>
                          ) : r.brand_mentioned ? (
                            <Badge tone="ok">
                              <Check className="size-3" /> #{r.brand_position ?? "?"}
                            </Badge>
                          ) : (
                            <Badge>not mentioned</Badge>
                          )}
                          {r.competitor_mentions.length > 0 && <span className="mt-0.5 text-[10.5px] text-subtle">{r.competitor_mentions.length} competitor(s)</span>}
                        </button>
                      </Td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </Table>
        )}
        {sr?.summary?.citation_domains && Object.keys(sr.summary.citation_domains).length > 0 && (
          <div className="border-t border-border p-5">
            <div className="mb-2 text-[13px] font-semibold">Most cited sources (grounded answers)</div>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(sr.summary.citation_domains).map(([dmn, n]) => (
                <Badge key={dmn}>
                  {dmn} · {n}
                </Badge>
              ))}
            </div>
          </div>
        )}
      </Card>

      <Drawer open={!!open} onClose={() => setOpen(null)} title={open?.prompt_text ?? ""} width={640}>
        {open && (
          <div className="space-y-4 p-5 text-[13px]">
            <div className="flex flex-wrap gap-1.5">
              <Badge>
                <ProviderIcon provider={open.provider} className="size-3" />
                {provLabel(open.provider)}
              </Badge>
              <Badge>
                <ProviderIcon provider={open.model} className="size-3" />
                {open.model}
              </Badge>
              <Badge>{duration(open.latency_ms)}</Badge>
              {open.sentiment && <Badge tone={open.sentiment === "positive" ? "ok" : open.sentiment === "negative" ? "err" : "neutral"}>{open.sentiment}</Badge>}
              {open.brand_mentioned ? <Badge tone="ok">Brand mentioned at position {open.brand_position ?? "?"}</Badge> : <Badge>Brand not mentioned</Badge>}
            </div>
            <p className="text-[11.5px] text-subtle">{open.method}</p>
            {open.error && <Callout tone="err">{open.error}</Callout>}
            {open.response_text && <div className="whitespace-pre-wrap rounded-lg border border-border bg-bg-subtle p-3 leading-relaxed">{open.response_text}</div>}
            {open.competitor_mentions.length > 0 && (
              <div>
                <div className="mb-1 text-[12.5px] font-medium text-subtle">Competitors mentioned</div>
                <div className="flex flex-wrap gap-1.5">
                  {open.competitor_mentions.map((c) => (
                    <Badge key={c.name}>
                      {c.name}
                      {c.position ? ` #${c.position}` : ""}
                    </Badge>
                  ))}
                </div>
              </div>
            )}
            {open.citations.length > 0 && (
              <div>
                <div className="mb-1 text-[12.5px] font-medium text-subtle">Citations</div>
                <ul className="space-y-1">
                  {open.citations.map((c, i) => (
                    <li key={i}>
                      <a href={c.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 break-all text-xs text-accent hover:underline">
                        {c.title || c.url} <ExternalLink className="size-3" />
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </Drawer>
      <ProjectForm open={edit} onClose={() => setEdit(false)} project={p} onSaved={() => qc.invalidateQueries({ queryKey: key })} />
    </div>
  );
}
