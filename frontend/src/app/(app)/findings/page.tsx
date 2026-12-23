"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useDebounced, useQueryParams } from "@/lib/hooks";
import { useWsKey } from "@/lib/session";
import type { Client } from "@/lib/types";
import { Card, ErrorState, LoadingBlock, PageHeader, Select, Switch } from "@/components/ui";
import { FindingDrawer, FindingFiltersBar, FindingsTable, emptyFilters, filtersToQuery, useFindings, type FindingFilters } from "@/components/findings";

export default function FindingsPage() {
  const params = useQueryParams();
  const [filters, setFilters] = React.useState<FindingFilters>(emptyFilters);
  const [client, setClient] = React.useState("");
  const [latest, setLatest] = React.useState(true);
  const [open, setOpen] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!params) return;
    setFilters((f) => ({ ...f, severity: params.get("severity") ?? "", category: params.get("category") ?? "" }));
    setClient(params.get("client_id") ?? "");
  }, [params]);
  const dq = useDebounced(filters.q);
  const query = filtersToQuery({ ...filters, q: dq }, { client_id: client || undefined, latest: latest ? "true" : undefined });
  const q = useFindings(query);
  const clients = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients") });
  const rows = q.data ?? [];
  return (
    <div>
      <PageHeader
        title="Findings"
        description="Every validated finding across your clients. Each one carries its evidence type, so you always know what was verified and what is interpretation."
        actions={
          <div className="flex items-center gap-3">
          <Switch checked={latest} onChange={setLatest} label="Latest run per client" />
          <Select className="h-8 w-48" value={client} onChange={(e) => setClient(e.target.value)} aria-label="Client">
            <option value="">All clients</option>
            {(clients.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
          </div>
        }
      />
      <Card>
        <div className="border-b border-border p-3">
          <FindingFiltersBar value={filters} onChange={setFilters} exportQuery={query} />
        </div>
        {q.isLoading ? (
          <LoadingBlock rows={8} />
        ) : q.error ? (
          <ErrorState error={q.error} retry={() => q.refetch()} />
        ) : (
          <>
            <FindingsTable findings={rows} onOpen={setOpen} showBusiness />
            {rows.length >= 500 && <div className="p-3 text-center text-xs text-subtle">Showing the top 500 by priority. Narrow the filters to see more.</div>}
          </>
        )}
      </Card>
      <FindingDrawer id={open} onClose={() => setOpen(null)} />
    </div>
  );
}
