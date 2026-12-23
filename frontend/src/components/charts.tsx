"use client";

import * as React from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { cn } from "@/lib/format";

/** Horizontal bar list — single series, single hue; labels and values in text ink; hover tooltip per row. */
export function HBarList({
  rows,
  max,
  format = (v) => String(v),
  colorFor,
  className,
  onClick,
}: {
  rows: { key: string; label: React.ReactNode; value: number; hint?: string }[];
  max?: number;
  format?: (v: number) => string;
  colorFor?: (key: string) => string;
  className?: string;
  onClick?: (key: string) => void;
}) {
  const m = max ?? Math.max(1, ...rows.map((r) => r.value));
  const [hover, setHover] = React.useState<string | null>(null);
  return (
    <div className={cn("space-y-2", className)}>
      {rows.map((r) => (
        <div
          key={r.key}
          className={cn("group relative", onClick && "cursor-pointer")}
          onMouseEnter={() => setHover(r.key)}
          onMouseLeave={() => setHover(null)}
          onClick={() => onClick?.(r.key)}
        >
          <div className="mb-1 flex items-center justify-between text-[12.5px]">
            <span className="text-fg">{r.label}</span>
            <span className="tabular font-medium text-fg">{format(r.value)}</span>
          </div>
          <div className="h-2 w-full rounded-full bg-bg-muted">
            <div
              className="h-full rounded-full transition-[width]"
              style={{ width: `${Math.max(r.value > 0 ? 2 : 0, (r.value / m) * 100)}%`, background: colorFor?.(r.key) ?? "var(--accent)" }}
            />
          </div>
          {hover === r.key && r.hint && (
            <div className="pointer-events-none absolute right-0 top-full z-10 mt-1 max-w-xs rounded-lg border border-border bg-surface-raised px-2.5 py-1.5 text-[11.5px] text-muted shadow-pop">
              {r.hint}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function ChartTooltip({ active, payload, label, unit }: { active?: boolean; payload?: { value: number }[]; label?: string; unit: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-border bg-surface-raised px-2.5 py-1.5 text-xs shadow-pop">
      <div className="text-subtle">{label}</div>
      <div className="tabular font-semibold text-fg">
        {payload[0].value} {unit}
      </div>
    </div>
  );
}

/** Daily counts as columns (one series → no legend). Zero-filled for the window so gaps read as zero, not missing. */
export function DailyColumns({
  data,
  days,
  unit,
  height = 180,
}: {
  data: { day: string; count: number }[];
  days: number;
  unit: string;
  height?: number;
}) {
  const filled = React.useMemo(() => {
    const map = new Map(data.map((d) => [d.day, d.count]));
    const out: { day: string; label: string; count: number }[] = [];
    const today = new Date();
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(today);
      d.setDate(today.getDate() - i);
      const iso = d.toISOString().slice(0, 10);
      out.push({ day: iso, label: d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }), count: map.get(iso) ?? 0 });
    }
    return out;
  }, [data, days]);
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={filled} margin={{ top: 8, right: 4, left: -24, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--fg-subtle)" }} interval="preserveStartEnd" minTickGap={24} />
          <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--fg-subtle)" }} />
          <Tooltip cursor={{ fill: "var(--bg-muted)" }} content={<ChartTooltip unit={unit} />} />
          <Bar dataKey="count" fill="var(--accent)" radius={[4, 4, 0, 0]} maxBarSize={18} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Severity distribution as a single segmented bar with a labelled legend (status colours never carry meaning alone). */
export function SeverityStrip({ counts }: { counts: Record<string, number> }) {
  const order = ["critical", "high", "medium", "low", "info"];
  const total = order.reduce((s, k) => s + (counts[k] ?? 0), 0);
  if (!total) return <div className="text-xs text-subtle">No findings.</div>;
  return (
    <div>
      <div className="flex h-2.5 w-full gap-[2px] overflow-hidden rounded-full">
        {order
          .filter((k) => counts[k])
          .map((k) => (
            <div
              key={k}
              title={`${k}: ${counts[k]}`}
              style={{ width: `${(counts[k] / total) * 100}%`, background: `var(--sev-${k})` }}
              className="h-full first:rounded-l-full last:rounded-r-full"
            />
          ))}
      </div>
      <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1">
        {order.map((k) => (
          <span key={k} className="inline-flex items-center gap-1.5 text-xs text-muted">
            <span className="size-2 rounded-sm" style={{ background: `var(--sev-${k})` }} />
            <span className="capitalize">{k}</span>
            <span className="tabular font-medium text-fg">{counts[k] ?? 0}</span>
          </span>
        ))}
      </div>
    </div>
  );
}
