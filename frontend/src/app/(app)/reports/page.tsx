"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Download, FileText, RefreshCw, Share2 } from "lucide-react";
import { api, downloadFile, errorMessage } from "@/lib/api";
import { bytes, date, host } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Client, Report } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorState, LoadingBlock, PageHeader, Select, Switch, Table, Td, Th } from "@/components/ui";
import { ShareModal } from "@/components/share";

export default function ReportsPage() {
  const qc = useQueryClient();
  const [client, setClient] = React.useState("");
  const key = useWsKey("reports", client);
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<Report[]>(`/reports${client ? `?client_id=${client}` : ""}`),
    refetchInterval: (qq) => (qq.state.data?.some((r) => r.status === "pending") ? 3000 : false),
  });
  const clients = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients") });
  const [share, setShare] = React.useState<Report | null>(null);
  const toggle = useMutation({
    mutationFn: ({ id, v }: { id: string; v: boolean }) => api(`/reports/${id}`, { method: "PATCH", body: { shared_with_client: v } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const regen = useMutation({
    mutationFn: (id: string) => api(`/reports/${id}/regenerate`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Regenerating with current branding…");
      qc.invalidateQueries({ queryKey: key });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const rows = q.data ?? [];
  return (
    <div>
      <PageHeader
        title="Reports"
        description="White-label PDF reports built from validated findings. They use your workspace branding. Regenerate one after changing branding."
        actions={
          <Select className="h-8 w-48" value={client} onChange={(e) => setClient(e.target.value)} aria-label="Client">
            <option value="">All clients</option>
            {(clients.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        }
      />
      <Card>
        {q.isLoading ? (
          <LoadingBlock rows={6} />
        ) : q.error ? (
          <ErrorState error={q.error} retry={() => q.refetch()} />
        ) : !rows.length ? (
          <EmptyState icon={FileText} title="No reports yet" description="Each completed investigation generates a report automatically. Open an investigation to create one." />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Report</Th>
                <Th>Client</Th>
                <Th>Status</Th>
                <Th>Size</Th>
                <Th>Created</Th>
                <Th>Client portal</Th>
                <Th className="text-right">Actions</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="hover:bg-bg-subtle">
                  <Td>
                    <div className="font-medium">{r.title}</div>
                    <div className="font-mono text-[11px] text-subtle">{r.number}</div>
                  </Td>
                  <Td>
                    <Link href={`/investigations/${r.investigation_id}`} className="hover:underline">
                      {r.business_name}
                    </Link>
                    <div className="text-[11px] text-subtle">{host(r.url)}</div>
                  </Td>
                  <Td>
                    <Badge tone={r.status === "ready" ? "ok" : r.status === "failed" ? "err" : "accent"}>{r.status === "pending" ? "building…" : r.status}</Badge>
                    {r.error && <div className="mt-0.5 max-w-[200px] truncate text-[11px] text-err">{r.error}</div>}
                  </Td>
                  <Td className="text-muted">{r.page_count ? `${r.page_count} pages · ${bytes(r.pdf_bytes)}` : "—"}</Td>
                  <Td className="whitespace-nowrap text-muted">{date(r.created_at, true)}</Td>
                  <Td>
                    <Switch
                      checked={r.shared_with_client}
                      disabled={r.status !== "ready"}
                      onChange={(v) => toggle.mutate({ id: r.id, v })}
                      label={<span className="text-xs text-muted">{r.shared_with_client ? "Visible" : "Hidden"}</span>}
                    />
                  </Td>
                  <Td className="text-right">
                    <div className="flex justify-end gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={r.status !== "ready"}
                        onClick={() => downloadFile(`/reports/${r.id}/pdf`, `${r.number}.pdf`).catch((e) => toast.error(errorMessage(e)))}
                        aria-label="Download PDF"
                      >
                        <Download className="size-3.5" />
                      </Button>
                      <Button size="sm" variant="ghost" disabled={r.status !== "ready"} onClick={() => setShare(r)} aria-label="Share">
                        <Share2 className="size-3.5" />
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => regen.mutate(r.id)} disabled={r.status === "pending"} aria-label="Regenerate">
                        <RefreshCw className="size-3.5" />
                      </Button>
                    </div>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      {share && <ShareModal open={!!share} onClose={() => setShare(null)} resourceType="report" resourceId={share.id} title={share.title} />}
    </div>
  );
}
