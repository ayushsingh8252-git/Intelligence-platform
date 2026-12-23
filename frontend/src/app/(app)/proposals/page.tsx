"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Wallet } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { date, money } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Investigation, Proposal } from "@/lib/types";
import { Button, Card, EmptyState, ErrorState, Field, LoadingBlock, Modal, PageHeader, Select, StatusBadge, Table, Td, Th } from "@/components/ui";

export default function ProposalsPage() {
  const router = useRouter();
  const [status, setStatus] = React.useState("");
  const q = useQuery({ queryKey: useWsKey("proposals", status), queryFn: () => api<Proposal[]>(`/proposals${status ? `?status=${status}` : ""}`) });
  const invs = useQuery({
    queryKey: useWsKey("investigations", "status=completed,partially_completed"),
    queryFn: () => api<Investigation[]>("/investigations?status=completed,partially_completed"),
  });
  const [open, setOpen] = React.useState(false);
  const [inv, setInv] = React.useState("");
  const create = useMutation({
    mutationFn: () => api<{ proposal: Proposal }>("/proposals", { method: "POST", body: { investigation_id: inv } }),
    onSuccess: (r) => router.push(`/proposals/${r.proposal.id}`),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const rows = q.data ?? [];
  return (
    <div>
      <PageHeader
        title="Proposals"
        description="Proposals drafted from investigation evidence and priced from your service catalogue. Edit, share with a link, and track the client's decision."
        actions={
          <>
            <Select className="h-8 w-40" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="">All statuses</option>
              {["draft", "sent", "viewed", "accepted", "rejected", "expired"].map((s) => (
                <option key={s} value={s} className="capitalize">
                  {s}
                </option>
              ))}
            </Select>
            <Button variant="primary" onClick={() => setOpen(true)}>
              <Plus className="size-4" /> New proposal
            </Button>
          </>
        }
      />
      <Card>
        {q.isLoading ? (
          <LoadingBlock rows={6} />
        ) : q.error ? (
          <ErrorState error={q.error} retry={() => q.refetch()} />
        ) : !rows.length ? (
          <EmptyState icon={Wallet} title="No proposals" description="Create a proposal from a completed investigation." action={<Button onClick={() => setOpen(true)}>New proposal</Button>} />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Proposal</Th>
                <Th>Client</Th>
                <Th>Status</Th>
                <Th className="text-right">One-time</Th>
                <Th className="text-right">Monthly</Th>
                <Th className="text-right">Total (incl. tax)</Th>
                <Th>Valid until</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className="cursor-pointer hover:bg-bg-subtle" onClick={() => router.push(`/proposals/${p.id}`)}>
                  <Td>
                    <div className="font-medium">{p.title}</div>
                    <div className="font-mono text-[11px] text-subtle">
                      {p.number} · {p.items_count} items
                    </div>
                  </Td>
                  <Td className="text-muted">{p.client_info?.name}</Td>
                  <Td>
                    <StatusBadge kind="proposal" status={p.status} />
                  </Td>
                  <Td className="tabular text-right">{money(p.totals?.one_time, p.currency)}</Td>
                  <Td className="tabular text-right">{p.totals?.monthly ? money(p.totals.monthly, p.currency) : "—"}</Td>
                  <Td className="tabular text-right font-medium">{money(p.totals?.total, p.currency)}</Td>
                  <Td className="text-muted">{date(p.valid_until)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="New proposal"
        description="The draft uses the investigation's validated findings and matches them to services in your catalogue. Nothing is priced outside your catalogue."
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!inv} loading={create.isPending} onClick={() => create.mutate()}>
              Draft proposal
            </Button>
          </>
        }
      >
        <Field label="Investigation">
          <Select value={inv} onChange={(e) => setInv(e.target.value)}>
            <option value="">Select a completed investigation…</option>
            {(invs.data ?? []).map((i) => (
              <option key={i.id} value={i.id}>
                {i.business_name} — {date(i.created_at)}
              </option>
            ))}
          </Select>
        </Field>
        {invs.data && !invs.data.length && <p className="mt-2 text-xs text-subtle">No completed investigations yet.</p>}
      </Modal>
    </div>
  );
}
