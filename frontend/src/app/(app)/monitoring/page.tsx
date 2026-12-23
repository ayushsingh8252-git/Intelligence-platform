"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Activity, GitCompare, Trash2 } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { date, host } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Investigation } from "@/lib/types";
import { Badge, Button, Card, CardHeader, ConfirmButton, EmptyState, ErrorState, Field, LoadingBlock, PageHeader, Select, Switch, Table, Td, Th } from "@/components/ui";

interface Schedule {
  id: string;
  template_investigation_id: string;
  interval: string;
  interval_days: number;
  next_run_at: string;
  last_run_at: string | null;
  last_investigation_id: string | null;
  active: boolean;
  business_name: string;
  url: string;
}

export default function MonitoringPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const key = useWsKey("schedules");
  const q = useQuery({ queryKey: key, queryFn: () => api<Schedule[]>("/schedules") });
  const invs = useQuery({
    queryKey: useWsKey("investigations", "status=completed,partially_completed"),
    queryFn: () => api<Investigation[]>("/investigations?status=completed,partially_completed"),
  });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<Schedule> }) => api(`/schedules/${id}`, { method: "PATCH", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/schedules/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const [a, setA] = React.useState("");
  const [b, setB] = React.useState("");
  const list = invs.data ?? [];
  return (
    <div>
      <PageHeader title="Monitoring" description="Scheduled re-investigations and before/after comparisons. Changes are observations between runs, not attributed to specific actions." />
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Schedules" description="Create one from any completed investigation (⋯ → Schedule monitoring)" />
          {q.isLoading ? (
            <LoadingBlock rows={4} />
          ) : q.error ? (
            <ErrorState error={q.error} />
          ) : !q.data?.length ? (
            <EmptyState icon={Activity} title="No schedules" description="Open a completed investigation and choose “Schedule monitoring” to re-run it weekly, monthly or on a custom interval." />
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Business</Th>
                  <Th>Frequency</Th>
                  <Th>Next run</Th>
                  <Th>Last run</Th>
                  <Th>Active</Th>
                  <Th />
                </tr>
              </thead>
              <tbody>
                {q.data.map((s) => (
                  <tr key={s.id}>
                    <Td>
                      <div className="font-medium">{s.business_name}</div>
                      <div className="text-[11px] text-subtle">{host(s.url)}</div>
                    </Td>
                    <Td>
                      <Badge>{s.interval === "custom" ? `every ${s.interval_days}d` : s.interval}</Badge>
                    </Td>
                    <Td className="text-muted">{date(s.next_run_at, true)}</Td>
                    <Td className="text-muted">
                      {s.last_investigation_id ? (
                        <Link className="text-accent hover:underline" href={`/investigations/${s.last_investigation_id}`}>
                          {date(s.last_run_at)}
                        </Link>
                      ) : (
                        "—"
                      )}
                    </Td>
                    <Td>
                      <Switch checked={s.active} onChange={(v) => patch.mutate({ id: s.id, body: { active: v } })} />
                    </Td>
                    <Td>
                      <ConfirmButton title="Delete this schedule?" onConfirm={() => del.mutateAsync(s.id)} size="xs">
                        <Trash2 className="size-3.5" />
                      </ConfirmButton>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
        <Card>
          <CardHeader title="Compare two investigations" description="Baseline first, then the later run" />
          <div className="space-y-4 p-5">
            <Field label="Baseline">
              <Select value={a} onChange={(e) => setA(e.target.value)}>
                <option value="">Select…</option>
                {list.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.business_name} — {date(i.created_at, true)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Later run">
              <Select value={b} onChange={(e) => setB(e.target.value)}>
                <option value="">Select…</option>
                {list
                  .filter((i) => !a || i.id !== a)
                  .map((i) => (
                    <option key={i.id} value={i.id}>
                      {i.business_name} — {date(i.created_at, true)}
                    </option>
                  ))}
              </Select>
            </Field>
            <Button variant="primary" disabled={!a || !b} onClick={() => router.push(`/monitoring/compare?a=${a}&b=${b}`)}>
              <GitCompare className="size-4" /> Compare
            </Button>
          </div>
        </Card>
      </div>
    </div>
  );
}
