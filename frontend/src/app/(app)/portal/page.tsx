"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, FileText, Handshake } from "lucide-react";
import { toast } from "sonner";
import { api, downloadFile, errorMessage } from "@/lib/api";
import { date, host, money } from "@/lib/format";
import { useSession, useWsKey } from "@/lib/session";
import type { Proposal, Report } from "@/lib/types";
import { Button, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, PageHeader, StatusBadge } from "@/components/ui";

export default function PortalPage() {
  const { workspace } = useSession();
  const clientId = workspace.client_id;
  const q = useQuery({
    queryKey: useWsKey("portal", clientId),
    queryFn: () => api<{ client: { id: string; name: string; website: string | null }; reports: Report[]; proposals: Proposal[] }>(`/clients/${clientId}`),
    enabled: !!clientId,
  });
  if (!clientId) return <EmptyState title="No client linked" description="Your account isn't linked to a client yet. Ask your agency contact to resend the invitation." />;
  if (q.isLoading) return <LoadingBlock rows={5} />;
  if (q.error) return <ErrorState error={q.error} />;
  const d = q.data!;
  const dl = (path: string, name: string) => downloadFile(path, name).catch((e) => toast.error(errorMessage(e)));
  return (
    <div>
      <PageHeader
        title={d.client.name}
        description={`Reports and proposals shared with you by ${workspace.brand_name || workspace.name}${d.client.website ? ` · ${host(d.client.website)}` : ""}`}
      />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Reports" />
          {d.reports.length === 0 ? (
            <EmptyState icon={FileText} title="No reports shared yet" description="Reports appear here when your agency shares them with you." />
          ) : (
            <ul className="divide-y divide-border">
              {d.reports.map((r) => (
                <li key={r.id} className="flex items-center gap-3 px-5 py-3">
                  <FileText className="size-4 text-subtle" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13.5px] font-medium">{r.title}</div>
                    <div className="text-xs text-subtle">
                      {r.number} · {date(r.created_at)}
                      {r.page_count ? ` · ${r.page_count} pages` : ""}
                    </div>
                  </div>
                  <Button size="sm" variant="secondary" onClick={() => dl(`/reports/${r.id}/pdf`, `${r.number}.pdf`)}>
                    <Download className="size-3.5" /> PDF
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card>
          <CardHeader title="Proposals" />
          {d.proposals.length === 0 ? (
            <EmptyState icon={Handshake} title="No proposals yet" />
          ) : (
            <ul className="divide-y divide-border">
              {d.proposals.map((p) => (
                <li key={p.id} className="flex items-center gap-3 px-5 py-3">
                  <Handshake className="size-4 text-subtle" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13.5px] font-medium">{p.title}</div>
                    <div className="flex items-center gap-2 text-xs text-subtle">
                      {p.number} · {date(p.sent_at ?? p.created_at)}
                      {p.totals && ` · ${money(p.totals.total, p.currency)}`}
                      <StatusBadge kind="proposal" status={p.status} />
                    </div>
                  </div>
                  <Button size="sm" variant="secondary" onClick={() => dl(`/proposals/${p.id}/pdf`, `${p.number}.pdf`)}>
                    <Download className="size-3.5" /> PDF
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
