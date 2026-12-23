"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Route } from "lucide-react";
import { api } from "@/lib/api";
import { date, host } from "@/lib/format";
import { useQueryParams } from "@/lib/hooks";
import { useWsKey } from "@/lib/session";
import type { Investigation } from "@/lib/types";
import { Button, Card, EmptyState, ErrorState, LoadingBlock, PageHeader, Select } from "@/components/ui";
import { RoadmapBoard } from "@/components/investigation/tabs";
import { FindingDrawer } from "@/components/findings";

export default function RoadmapsPage() {
  const params = useQueryParams();
  const q = useQuery({
    queryKey: useWsKey("investigations", "status=completed,partially_completed"),
    queryFn: () => api<Investigation[]>("/investigations?status=completed,partially_completed"),
  });
  const [sel, setSel] = React.useState("");
  const [finding, setFinding] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!q.data?.length || sel) return;
    setSel(params?.get("investigation") ?? q.data[0].id);
  }, [q.data, params, sel]);
  const inv = q.data?.find((i) => i.id === sel);
  return (
    <div>
      <PageHeader
        title="Roadmaps"
        description="Each completed investigation produces a 12-week implementation roadmap, sequenced by priority, effort and dependencies. Track progress here."
        actions={
          q.data?.length ? (
            <Select className="h-8 w-72" value={sel} onChange={(e) => setSel(e.target.value)} aria-label="Investigation">
              {q.data.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.business_name} — {date(i.created_at)}
                </option>
              ))}
            </Select>
          ) : undefined
        }
      />
      {q.isLoading ? (
        <LoadingBlock rows={6} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !q.data?.length ? (
        <Card>
          <EmptyState
            icon={Route}
            title="No roadmaps yet"
            description="Roadmaps are created when an investigation completes."
            action={<Button href="/investigations/new" variant="primary">New investigation</Button>}
          />
        </Card>
      ) : (
        sel && (
          <>
            {inv && (
              <p className="mb-3 text-[13px] text-muted">
                {inv.business_name} · {host(inv.url)} ·{" "}
                <a className="text-accent hover:underline" href={`/investigations/${inv.id}`}>
                  open investigation
                </a>
              </p>
            )}
            <RoadmapBoard invId={sel} onFinding={setFinding} />
          </>
        )
      )}
      <FindingDrawer id={finding} onClose={() => setFinding(null)} />
    </div>
  );
}
