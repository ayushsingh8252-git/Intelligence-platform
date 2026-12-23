"use client";

import * as React from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { errorMessage } from "@/lib/api";
import { ago, date } from "@/lib/format";
import { useAddRankKeyword, useRankHistory } from "@/lib/serp";
import type { RankCheck, RankKeyword, RankKeywordCreate } from "@/lib/serp-types";
import { Button, Callout, Drawer, EmptyState, Field, Input, KV, LoadingBlock, Modal, Select, Table, Td, Th } from "@/components/ui";
import { ChangeIndicator, ExtLink, PositionPill, SerpLoadError, SourceChip, lastChecked } from "./common";

export const INTERVALS = [
  { value: 1, label: "Daily" },
  { value: 3, label: "Every 3 days" },
  { value: 7, label: "Weekly" },
  { value: 14, label: "Every 2 weeks" },
  { value: 30, label: "Monthly" },
];

export function cleanDomain(v: string): string {
  return v
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, "")
    .replace(/^www\./, "")
    .replace(/\/.*$/, "");
}

/* ================================================================ add keyword */
export function AddKeywordModal({
  open,
  onClose,
  initial,
  clients,
}: {
  open: boolean;
  onClose: () => void;
  initial?: Partial<RankKeywordCreate>;
  clients?: { id: string; name: string }[];
}) {
  const add = useAddRankKeyword();
  const [f, setF] = React.useState<RankKeywordCreate>({ domain: "", keyword: "", interval_days: 7 });
  const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (open) {
      setF({ domain: "", keyword: "", location: "", target_url: "", interval_days: 7, ...initial });
      setErr(null);
    }
  }, [open, initial]);
  const set = (k: keyof RankKeywordCreate) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((x) => ({ ...x, [k]: e.target.value }));
  const domain = cleanDomain(f.domain);
  const valid = !!domain && domain.includes(".") && f.keyword.trim().length > 1;
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    setErr(null);
    add.mutate(
      {
        domain,
        keyword: f.keyword.trim(),
        location: f.location?.trim() || null,
        target_url: f.target_url?.trim() || null,
        client_id: f.client_id || null,
        interval_days: Number(f.interval_days) || 7,
        ...(f.gl ? { gl: f.gl } : {}),
        ...(f.hl ? { hl: f.hl } : {}),
      },
      {
        onSuccess: () => {
          toast.success(`Tracking “${f.keyword.trim()}” for ${domain}`);
          onClose();
        },
        onError: (e) => setErr(errorMessage(e)),
      },
    );
  };
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Track a keyword"
      description="Checks Google through SerpApi on the schedule you choose. Each live check uses one search credit; repeats within 24 hours come from the cache."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" form="rank-add" loading={add.isPending} disabled={!valid}>
            Start tracking
          </Button>
        </>
      }
    >
      <form id="rank-add" onSubmit={submit} className="space-y-3.5">
        <div className="grid gap-3.5 sm:grid-cols-2">
          <Field label="Domain" hint="The site whose position you want to follow">
            <Input value={f.domain} onChange={set("domain")} placeholder="example.com" autoComplete="off" required />
          </Field>
          <Field label="Keyword">
            <Input value={f.keyword} onChange={set("keyword")} placeholder="dentist in pune" autoComplete="off" required />
          </Field>
          <Field label="Location" optional hint="City or region Google should search from">
            <Input value={f.location ?? ""} onChange={set("location")} placeholder="Pune, Maharashtra, India" />
          </Field>
          <Field label="Check every">
            <Select value={String(f.interval_days ?? 7)} onChange={set("interval_days")}>
              {INTERVALS.map((i) => (
                <option key={i.value} value={i.value}>
                  {i.label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Target URL" optional hint="The page you expect to rank. Leave empty to accept any page on the domain.">
          <Input value={f.target_url ?? ""} onChange={set("target_url")} placeholder="https://example.com/services/implants" type="url" />
        </Field>
        {clients && clients.length > 0 && (
          <Field label="Client" optional>
            <Select value={f.client_id ?? ""} onChange={set("client_id")}>
              <option value="">No client</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {err && (
          <Callout tone="err" title="Couldn't add this keyword">
            {err}
          </Callout>
        )}
      </form>
    </Modal>
  );
}

/* ================================================================ history */
function HistoryTooltip({ active, payload }: { active?: boolean; payload?: { payload: { at: string; position: number | null; url: string | null } }[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-lg border border-border bg-surface-raised px-2.5 py-1.5 text-xs shadow-pop">
      <div className="text-subtle">{date(p.at, true)}</div>
      <div className="tabular font-semibold text-fg">{p.position == null ? "Not ranked" : `Position #${p.position}`}</div>
      {p.url && <div className="max-w-[220px] truncate text-muted">{p.url}</div>}
    </div>
  );
}

/** Position over time — one series, inverted y (1 at the top), gaps where the domain wasn't found. */
export function PositionChart({ checks, height = 220 }: { checks: RankCheck[]; height?: number }) {
  const data = React.useMemo(
    () =>
      [...checks]
        .filter((c) => !c.error)
        .sort((a, b) => a.checked_at.localeCompare(b.checked_at))
        .map((c) => ({
          at: c.checked_at,
          label: new Date(c.checked_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
          position: c.position,
          url: c.url,
        })),
    [checks],
  );
  const ranked = data.filter((d) => d.position != null).map((d) => d.position as number);
  if (!ranked.length)
    return <EmptyState title="No ranked positions yet" description="The domain was not found in any completed check, so there is nothing to plot." className="py-8" />;
  const worst = Math.max(...ranked);
  const top = worst <= 10 ? 10 : worst <= 20 ? 20 : worst <= 50 ? 50 : 100;
  const ticks = top === 10 ? [1, 3, 5, 7, 10] : top === 20 ? [1, 5, 10, 15, 20] : top === 50 ? [1, 10, 20, 30, 40, 50] : [1, 20, 40, 60, 80, 100];
  return (
    <div style={{ height }} role="img" aria-label={`Position history: latest ${ranked[ranked.length - 1] != null ? `#${ranked[ranked.length - 1]}` : "not ranked"}, best #${Math.min(...ranked)}`}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 10, right: 12, left: -18, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--fg-subtle)" }} interval="preserveStartEnd" minTickGap={24} />
          <YAxis
            reversed
            domain={[1, top]}
            ticks={ticks}
            allowDecimals={false}
            tickLine={false}
            axisLine={false}
            tickFormatter={(v) => `#${v}`}
            tick={{ fontSize: 11, fill: "var(--fg-subtle)" }}
          />
          <Tooltip cursor={{ stroke: "var(--border-strong)", strokeWidth: 1 }} content={<HistoryTooltip />} />
          <Line
            type="monotone"
            dataKey="position"
            stroke="var(--accent)"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            connectNulls={false}
            isAnimationActive={false}
            dot={{ r: 4, fill: "var(--accent)", stroke: "var(--surface-raised)", strokeWidth: 2 }}
            activeDot={{ r: 5, fill: "var(--accent)", stroke: "var(--surface-raised)", strokeWidth: 2 }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function RankHistoryDrawer({ keyword, onClose }: { keyword: RankKeyword | null; onClose: () => void }) {
  const q = useRankHistory(keyword?.id ?? null);
  const checks = q.data ?? [];
  const sorted = [...checks].sort((a, b) => b.checked_at.localeCompare(a.checked_at));
  return (
    <Drawer open={!!keyword} onClose={onClose} title={keyword ? `“${keyword.keyword}”` : "History"} width={640}>
      {keyword && (
        <div className="space-y-5 p-5">
          <div className="divide-y divide-border rounded-lg border border-border px-3">
            <KV k="Domain" v={keyword.domain} />
            <KV k="Location" v={keyword.location || `Country: ${keyword.gl?.toUpperCase() || "default"}`} />
            <KV k="Target URL" v={keyword.target_url ? <ExtLink href={keyword.target_url}>{keyword.target_url}</ExtLink> : "Any page on the domain"} />
            <KV
              k="Current position"
              v={
                <span className="inline-flex items-center gap-2">
                  {keyword.last_checked_at ? <PositionPill position={keyword.last_position} own depth={keyword.checked_depth} /> : <span className="text-[12px] text-subtle">Not checked yet</span>}
                  <ChangeIndicator current={keyword.last_position} previous={keyword.previous_position} />
                </span>
              }
            />
            <KV k="Schedule" v={`${keyword.active ? "Every" : "Paused · every"} ${keyword.interval_days} day${keyword.interval_days === 1 ? "" : "s"}`} />
            <KV k="Checks" v={lastChecked(keyword.last_checked_at)} />
          </div>
          {q.isLoading ? (
            <LoadingBlock rows={4} />
          ) : q.error ? (
            <SerpLoadError error={q.error} what="Rank history" retry={() => q.refetch()} />
          ) : !checks.length ? (
            <EmptyState title="No checks yet" description="The first check runs on schedule, or use “Check now”. Positions appear here once Google has been checked." className="py-8" />
          ) : (
            <>
              <div>
                <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                  <h4 className="text-[13px] font-medium">Position over time</h4>
                  <span className="text-[11.5px] text-subtle">Higher is better · #1 at the top</span>
                </div>
                <PositionChart checks={checks} />
                {checks.some((c) => c.position == null && !c.error) && (
                  <p className="mt-1.5 text-[11.5px] text-subtle">
                    Gaps in the line are checks where the domain was not found in the top {keyword.checked_depth ?? ""} results.
                  </p>
                )}
              </div>
              <div className="overflow-hidden rounded-lg border border-border">
                <Table>
                  <thead>
                    <tr>
                      <Th>Checked</Th>
                      <Th>Position</Th>
                      <Th>Ranking URL</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {sorted.map((c) => (
                      <tr key={c.id}>
                        <Td className="whitespace-nowrap">
                          <div>{date(c.checked_at, true)}</div>
                          <div className="text-[11px] text-subtle">{ago(c.checked_at)}</div>
                        </Td>
                        <Td>{c.error ? <span className="text-[12px] text-err">Check failed</span> : <PositionPill position={c.position} own depth={keyword.checked_depth} />}</Td>
                        <Td className="max-w-[260px] text-[12px]">
                          {c.error ? <span className="text-muted">{c.error}</span> : c.url ? <ExtLink href={c.url}>{c.url.replace(/^https?:\/\/(www\.)?/, "")}</ExtLink> : <span className="text-subtle">—</span>}
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
              <SourceChip at={sorted[0]?.checked_at} label="Latest check" />
            </>
          )}
        </div>
      )}
    </Drawer>
  );
}
