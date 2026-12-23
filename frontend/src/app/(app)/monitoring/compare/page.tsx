"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Minus } from "lucide-react";
import { api } from "@/lib/api";
import { AREA_LABELS, CATEGORY_LABELS, date, titleCase } from "@/lib/format";
import { useQueryParams } from "@/lib/hooks";
import { useWsKey } from "@/lib/session";
import { Callout, Card, CardHeader, ErrorState, LoadingBlock, PageHeader, SeverityBadge, Table, Td, Th } from "@/components/ui";

interface Row {
  id: string;
  title: string;
  severity: string;
  category: string;
  previous_severity?: string | null;
  note?: string;
}
interface Compare {
  a: { id: string; created_at: string; overall: number | null; findings: number; pages_crawled: number };
  b: { id: string; created_at: string; overall: number | null; findings: number; pages_crawled: number };
  area_changes: Record<string, { before: number | null; after: number | null; change: string | null }>;
  findings: { new: Row[]; recurring: Row[]; no_longer_detected: Row[]; unable_to_verify: Row[] };
  pagespeed: { before: number | null; after: number | null; note: string | null };
  caveat: string;
}

function Delta({ before, after }: { before: number | null; after: number | null }) {
  if (before == null || after == null) return <span className="text-subtle">unable to compare</span>;
  const d = after - before;
  const Icon = d > 0 ? ArrowUp : d < 0 ? ArrowDown : Minus;
  return (
    <span className={d > 0 ? "text-ok" : d < 0 ? "text-err" : "text-muted"}>
      <Icon className="mr-0.5 inline size-3.5" />
      {d > 0 ? "+" : ""}
      {d}
    </span>
  );
}

function List({ title, desc, rows }: { title: string; desc: string; rows: Row[] }) {
  return (
    <Card>
      <CardHeader title={`${title} (${rows.length})`} description={desc} />
      {rows.length ? (
        <ul className="divide-y divide-border">
          {rows.map((r) => (
            <li key={r.id} className="flex items-start gap-3 px-5 py-2.5">
              <SeverityBadge severity={r.severity} />
              <div className="min-w-0">
                <div className="text-[13px]">{r.title}</div>
                <div className="text-[11.5px] text-subtle">
                  {CATEGORY_LABELS[r.category] ?? r.category}
                  {r.previous_severity && r.previous_severity !== r.severity && ` · was ${r.previous_severity}`}
                  {r.note && ` · ${r.note}`}
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-5 py-5 text-xs text-subtle">None.</p>
      )}
    </Card>
  );
}

export default function ComparePage() {
  const params = useQueryParams();
  const a = params?.get("a");
  const b = params?.get("b");
  const q = useQuery({ queryKey: useWsKey("compare", a, b), queryFn: () => api<Compare>(`/compare?a=${a}&b=${b}`), enabled: !!a && !!b });
  if (!params || q.isLoading) return <LoadingBlock rows={8} />;
  if (!a || !b) return <ErrorState error={new Error("Choose two investigations to compare.")} />;
  if (q.error) return <ErrorState error={q.error} />;
  const d = q.data!;
  return (
    <div>
      <Link href="/monitoring" className="mb-1.5 inline-flex items-center gap-1 text-xs text-subtle hover:text-fg">
        <ArrowLeft className="size-3" /> Monitoring
      </Link>
      <PageHeader
        title="Before / after comparison"
        description={
          <>
            <Link className="hover:underline" href={`/investigations/${d.a.id}`}>
              {date(d.a.created_at, true)}
            </Link>{" "}
            <ArrowRight className="inline size-3.5" />{" "}
            <Link className="hover:underline" href={`/investigations/${d.b.id}`}>
              {date(d.b.created_at, true)}
            </Link>
          </>
        }
      />
      <Callout tone="info" className="mb-5">
        {d.caveat} “No longer detected” only appears when the same deterministic check re-ran on the same URL. Everything else is listed
        as unable to verify.
      </Callout>
      <div className="mb-5 grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Scores" />
          <Table>
            <thead>
              <tr>
                <Th>Area</Th>
                <Th className="text-right">Before</Th>
                <Th className="text-right">After</Th>
                <Th className="text-right">Change</Th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <Td className="font-medium">Overall</Td>
                <Td className="tabular text-right">{d.a.overall ?? "—"}</Td>
                <Td className="tabular text-right">{d.b.overall ?? "—"}</Td>
                <Td className="tabular text-right">
                  <Delta before={d.a.overall} after={d.b.overall} />
                </Td>
              </tr>
              {Object.entries(d.area_changes).map(([k, v]) => (
                <tr key={k}>
                  <Td>{AREA_LABELS[k] ?? titleCase(k)}</Td>
                  <Td className="tabular text-right">{v.before ?? "—"}</Td>
                  <Td className="tabular text-right">{v.after ?? "—"}</Td>
                  <Td className="tabular text-right">
                    <Delta before={v.before} after={v.after} />
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
        <Card>
          <CardHeader title="Run facts" />
          <Table>
            <thead>
              <tr>
                <Th>Metric</Th>
                <Th className="text-right">Before</Th>
                <Th className="text-right">After</Th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <Td>Findings</Td>
                <Td className="tabular text-right">{d.a.findings}</Td>
                <Td className="tabular text-right">{d.b.findings}</Td>
              </tr>
              <tr>
                <Td>Pages crawled</Td>
                <Td className="tabular text-right">{d.a.pages_crawled}</Td>
                <Td className="tabular text-right">{d.b.pages_crawled}</Td>
              </tr>
              <tr>
                <Td>PageSpeed performance</Td>
                <Td className="tabular text-right">{d.pagespeed.before ?? "—"}</Td>
                <Td className="tabular text-right">{d.pagespeed.after ?? "—"}</Td>
              </tr>
            </tbody>
          </Table>
          {d.pagespeed.note && <p className="px-5 py-3 text-xs text-subtle">{d.pagespeed.note}</p>}
        </Card>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <List title="New" desc="Detected in the later run only" rows={d.findings.new} />
        <List title="Recurring" desc="Detected in both runs" rows={d.findings.recurring} />
        <List title="No longer detected" desc="Same check, same URL, not detected again" rows={d.findings.no_longer_detected} />
        <List title="Unable to verify" desc="Not re-checked equivalently in the later run" rows={d.findings.unable_to_verify} />
      </div>
    </div>
  );
}
