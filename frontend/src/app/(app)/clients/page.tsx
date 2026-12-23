"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Briefcase, Plus } from "lucide-react";
import { api } from "@/lib/api";
import { ago, host } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useWsKey } from "@/lib/session";
import type { Client } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorState, Input, LoadingBlock, PageHeader, Select, Table, Td, Th } from "@/components/ui";
import { ClientFormModal } from "@/components/client-form";

export default function ClientsPage() {
  const router = useRouter();
  const [q, setQ] = React.useState("");
  const [status, setStatus] = React.useState("");
  const [open, setOpen] = React.useState(false);
  const dq = useDebounced(q);
  const params = new URLSearchParams({ ...(dq && { q: dq }), ...(status && { status }) }).toString();
  const query = useQuery({ queryKey: useWsKey("clients", params), queryFn: () => api<Client[]>(`/clients?${params}`) });
  const rows = query.data ?? [];
  return (
    <div>
      <PageHeader
        title="Clients"
        description="Your agency's clients and prospects, with their investigations, reports, proposals and tasks."
        actions={
          <Button variant="primary" onClick={() => setOpen(true)}>
            <Plus className="size-4" /> Add client
          </Button>
        }
      />
      <Card>
        <div className="flex flex-wrap gap-2 border-b border-border p-3">
          <Input placeholder="Search name, website or city" value={q} onChange={(e) => setQ(e.target.value)} className="h-8 w-64" />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="h-8 w-40" aria-label="Status">
            <option value="">All statuses</option>
            <option value="prospect">Prospects</option>
            <option value="active">Active</option>
            <option value="archived">Archived</option>
          </Select>
        </div>
        {query.isLoading ? (
          <LoadingBlock rows={6} />
        ) : query.error ? (
          <ErrorState error={query.error} retry={() => query.refetch()} />
        ) : !rows.length ? (
          <EmptyState
            icon={Briefcase}
            title={q || status ? "No clients match" : "No clients yet"}
            description="Clients are created automatically when you start an investigation, or add one manually."
            action={<Button onClick={() => setOpen(true)}>Add client</Button>}
          />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Client</Th>
                <Th>Status</Th>
                <Th>Location</Th>
                <Th>Industry</Th>
                <Th className="text-right">Investigations</Th>
                <Th className="text-right">Proposals</Th>
                <Th>Last investigated</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="cursor-pointer hover:bg-bg-subtle" onClick={() => router.push(`/clients/${c.id}`)}>
                  <Td>
                    <div className="font-medium">{c.name}</div>
                    <div className="text-[11.5px] text-subtle">{host(c.website)}</div>
                  </Td>
                  <Td>
                    <Badge tone={c.status === "active" ? "ok" : c.status === "prospect" ? "accent" : "neutral"}>{c.status}</Badge>
                  </Td>
                  <Td className="text-muted">{[c.city, c.country].filter(Boolean).join(", ") || "—"}</Td>
                  <Td className="text-muted">{c.industry || "—"}</Td>
                  <Td className="tabular text-right">{c.investigations}</Td>
                  <Td className="tabular text-right">{c.proposals}</Td>
                  <Td className="text-muted">{c.last_investigation_at ? ago(c.last_investigation_at) : "Never"}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <ClientFormModal open={open} onClose={() => setOpen(false)} onSaved={(c) => router.push(`/clients/${c.id}`)} />
    </div>
  );
}
