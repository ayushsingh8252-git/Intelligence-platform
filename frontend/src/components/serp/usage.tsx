"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, CircleSlash } from "lucide-react";
import { Badge, Card, CardHeader, EmptyState, LoadingBlock, Table, Td, Th, Unavailable } from "@/components/ui";
import { ProviderIcon } from "@/components/brand-icons";
import { ago, cn, date, num, type Tone } from "@/lib/format";
import { useSerpUsage } from "@/lib/serp";
import { SerpLoadError, titleCase } from "./common";

/** Meter: fill carries state (accent → warning → error) with the numbers always written beside it. */
function Meter({ used, total, label }: { used: number; total: number; label: string }) {
  const r = total > 0 ? used / total : 0;
  const pct = Math.min(100, Math.round(r * 100));
  const color = r >= 1 ? "var(--err)" : r >= 0.8 ? "var(--warn)" : "var(--accent)";
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-bg-muted" role="meter" aria-label={label} aria-valuenow={used} aria-valuemin={0} aria-valuemax={total}>
      <div className="h-full rounded-full" style={{ width: `${used > 0 ? Math.max(3, pct) : 0}%`, background: color }} />
    </div>
  );
}

function Tile({ label, value, hint, children }: { label: string; value: React.ReactNode; hint?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl border border-border bg-surface p-4">
      <div className="text-[13px] text-muted">{label}</div>
      <div className="mt-2 text-[24px] font-medium leading-none text-fg">{value}</div>
      {children && <div className="mt-2.5">{children}</div>}
      {hint && <div className="mt-2 text-xs text-subtle">{hint}</div>}
    </div>
  );
}

const STATUS_TONE: Record<string, Tone> = { ok: "ok", cached: "neutral", error: "err", budget: "warn" };
const STATUS_LABEL: Record<string, string> = { ok: "Live search", cached: "Cache hit", error: "Error", budget: "Blocked by budget" };

/** F. SerpApi block for Settings → Usage. */
export function SerpUsageSection() {
  const q = useSerpUsage();
  return (
    <Card>
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <ProviderIcon provider="google" className="inline-block size-4" />
            Google search results (SerpApi)
          </span>
        }
        description="Searches used for SERP intelligence, keyword discovery, competitor discovery and the rank tracker. Repeat searches are served from cache at no cost."
        className="flex-wrap"
        action={q.data ? <EnabledBadge enabled={q.data.enabled} configured={q.data.configured} /> : undefined}
      />
      {q.isLoading ? (
        <LoadingBlock rows={3} />
      ) : q.error ? (
        <div className="p-5">
          <SerpLoadError error={q.error} what="SerpApi usage" retry={() => q.refetch()} />
        </div>
      ) : (
        <SerpUsageBody />
      )}
    </Card>
  );
}

function EnabledBadge({ enabled, configured }: { enabled: boolean; configured: boolean }) {
  if (!configured)
    return (
      <Badge tone="warn">
        <AlertTriangle className="size-3" /> Not configured
      </Badge>
    );
  if (!enabled)
    return (
      <Badge tone="neutral">
        <CircleSlash className="size-3" /> Disabled
      </Badge>
    );
  return (
    <Badge tone="ok">
      <CheckCircle2 className="size-3" /> Enabled
    </Badge>
  );
}

function SerpUsageBody() {
  const u = useSerpUsage().data!;
  const a = u.account;
  const monthTotal = u.month.live_calls + u.month.cache_hits + u.month.errors + (u.month.budget_blocked ?? 0);
  return (
    <div className="space-y-5 p-5">
      {!u.configured ? (
        <Unavailable
          title="SerpApi is not configured"
          detail="No API key is set on the server, so Google results, keyword discovery and rank checks are shown as unavailable rather than estimated. Add SERPAPI_API_KEY to the server environment to turn them on."
        />
      ) : !u.enabled ? (
        <Unavailable title="SerpApi is switched off" detail="A key is configured but searches are disabled for this environment (SERPAPI_ENABLED=false). Cached results and history remain visible." />
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile
          label="Account plan"
          value={a?.plan_name ? titleCase(a.plan_name) : "—"}
          hint={
            a
              ? a.searches_per_month != null
                ? `${num(a.searches_per_month)} searches per month${a.account_rate_limit_per_hour ? ` · ${num(a.account_rate_limit_per_hour)}/hour` : ""}`
                : "Plan limits not reported"
              : u.account_error
                ? `Account details unavailable: ${u.account_error}`
                : "Account details unavailable"
          }
        />
        <Tile
          label="Searches left this month"
          value={a?.total_searches_left != null ? num(a.total_searches_left) : "—"}
          hint={
            a
              ? [
                  a.this_month_usage != null ? `${num(a.this_month_usage)} used this month across the whole SerpApi account` : null,
                  a.checked_at ? `read from SerpApi ${ago(a.checked_at)}` : null,
                ]
                  .filter(Boolean)
                  .join(" · ") || undefined
              : "Reported by SerpApi; shared by every workspace"
          }
        >
          {a?.searches_per_month != null && a.total_searches_left != null && (
            <Meter used={a.searches_per_month - a.total_searches_left} total={a.searches_per_month} label="Account searches used this month" />
          )}
        </Tile>
        <Tile
          label="Today"
          value={`${num(u.today.used)} / ${num(u.today.budget)}`}
          hint={
            u.today.used >= u.today.budget && u.today.budget > 0
              ? "Daily budget reached. Live searches resume tomorrow (UTC); cached results stay free."
              : "Live searches today (UTC) against the shared daily budget"
          }
        >
          <Meter used={u.today.used} total={u.today.budget} label="Searches used today" />
        </Tile>
        <Tile
          label="Per-audit cap"
          value={`${u.per_audit_cap.quick} · ${u.per_audit_cap.standard} · ${u.per_audit_cap.deep}`}
          hint={`Live searches allowed per quick · standard · deep audit${u.monthly_reserve ? ` · ${num(u.monthly_reserve)} searches kept in reserve each month` : ""}`}
        />
      </div>

      <div>
        <h4 className="mb-2 text-[13px] font-medium text-fg">This month in this workspace</h4>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {(
            [
              ["Live searches", u.month.live_calls, "Each one used a SerpApi credit"],
              ["Cache hits", u.month.cache_hits, `Served from the ${u.cache_ttl_hours ?? 24}-hour cache at no cost`],
              ["Errors", u.month.errors, "Timeouts, rate limits or invalid responses"],
              ["Blocked by budget", u.month.budget_blocked ?? 0, "Searches not made because a per-audit cap or the daily budget was reached"],
            ] as [string, number, string][]
          ).map(([l, v, h]) => (
            <div key={l} className="min-w-0 rounded-lg border border-border px-3 py-2.5" title={h}>
              <div className="truncate text-[12px] text-subtle">{l}</div>
              <div className={cn("tabular mt-0.5 text-[18px] font-medium", l === "Errors" && v > 0 ? "text-err" : "text-fg")}>{num(v)}</div>
            </div>
          ))}
        </div>
        {monthTotal > 0 && (
          <p className="mt-2 text-[12px] text-subtle">
            {Math.round((u.month.cache_hits / monthTotal) * 100)}% of requests this month were answered from cache.
          </p>
        )}
      </div>

      <div>
        <h4 className="mb-2 text-[13px] font-medium text-fg">Recent calls</h4>
        {u.recent.length === 0 ? (
          <EmptyState title="No searches yet" description="Calls appear here once an audit or rank check uses Google results." className="rounded-lg border border-border py-8" />
        ) : (
          <div className="overflow-hidden rounded-lg border border-border">
            <Table>
              <thead>
                <tr>
                  <Th>When</Th>
                  <Th>Purpose</Th>
                  <Th>Result</Th>
                  <Th>Investigation</Th>
                </tr>
              </thead>
              <tbody>
                {u.recent.slice(0, 15).map((r, i) => (
                  <tr key={i}>
                    <Td className="whitespace-nowrap">
                      <span title={date(r.created_at, true)}>{ago(r.created_at)}</span>
                    </Td>
                    <Td className="text-[12.5px]">
                      {r.purpose ? titleCase(r.purpose) : "—"}
                      {r.agent_key && <span className="text-subtle"> · {r.agent_key}</span>}
                    </Td>
                    <Td>
                      <Badge tone={STATUS_TONE[r.status] ?? "neutral"} title={r.error ?? (r.latency_ms != null ? `${r.latency_ms} ms` : undefined)}>
                        {STATUS_LABEL[r.status] ?? titleCase(r.status)}
                      </Badge>
                      {r.error && <div className="mt-0.5 max-w-[260px] truncate text-[11px] text-subtle">{r.error}</div>}
                    </Td>
                    <Td className="text-[12.5px]">
                      {r.investigation_id ? (
                        <Link href={`/investigations/${r.investigation_id}?tab=search`} className="text-accent hover:underline">
                          Open
                        </Link>
                      ) : (
                        <span className="text-subtle">—</span>
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </div>
    </div>
  );
}
