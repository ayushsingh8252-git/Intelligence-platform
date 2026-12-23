"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Link2 } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { date } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { ShareLinkRow } from "@/lib/types";
import { Badge, Button, Callout, CopyButton, Field, Input, Modal, Select, Switch } from "@/components/ui";

export function ShareModal({
  open,
  onClose,
  resourceType,
  resourceId,
  title,
}: {
  open: boolean;
  onClose: () => void;
  resourceType: "report" | "proposal";
  resourceId: string;
  title: string;
}) {
  const qc = useQueryClient();
  const key = useWsKey("shares", resourceType, resourceId);
  const list = useQuery({
    queryKey: key,
    queryFn: () => api<ShareLinkRow[]>(`/shares?resource_type=${resourceType}&resource_id=${resourceId}`),
    enabled: open,
  });
  const [days, setDays] = React.useState("14");
  const [passcode, setPasscode] = React.useState("");
  const [download, setDownload] = React.useState(true);
  const [decision, setDecision] = React.useState(true);
  const [created, setCreated] = React.useState<{ url: string; note: string } | null>(null);
  React.useEffect(() => {
    if (!open) setCreated(null);
  }, [open]);

  const create = useMutation({
    mutationFn: () =>
      api<{ url: string; note: string }>(`/shares`, {
        method: "POST",
        body: {
          resource_type: resourceType,
          resource_id: resourceId,
          expires_days: Number(days),
          passcode: passcode || null,
          allow_download: download,
          allow_decision: decision,
        },
      }),
    onSuccess: (r) => {
      setCreated(r);
      setPasscode("");
      qc.invalidateQueries({ queryKey: key });
      qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("proposal") || x.queryKey.includes("proposals") });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/shares/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Modal open={open} onClose={onClose} title={`Share ${resourceType}`} description={title} size="lg">
      <div className="space-y-5">
        {created ? (
          <Callout tone="ok" title="Link created">
            <div className="mt-2 flex items-center gap-2">
              <Input readOnly value={created.url} className="font-mono text-xs" onFocus={(e) => e.currentTarget.select()} />
              <CopyButton text={created.url} />
            </div>
            <p className="mt-2 text-xs">{created.note}</p>
          </Callout>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Expires after">
              <Select value={days} onChange={(e) => setDays(e.target.value)}>
                {["3", "7", "14", "30", "60", "90"].map((d) => (
                  <option key={d} value={d}>
                    {d} days
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Passcode" optional hint="At least 4 characters. Share it separately.">
              <Input value={passcode} onChange={(e) => setPasscode(e.target.value)} type="text" autoComplete="off" />
            </Field>
            <Switch checked={download} onChange={setDownload} label="Allow PDF download" />
            {resourceType === "proposal" && <Switch checked={decision} onChange={setDecision} label="Allow accept / reject" />}
            <div className="sm:col-span-2">
              <Button
                variant="primary"
                loading={create.isPending}
                disabled={!!passcode && passcode.length < 4}
                onClick={() => create.mutate()}
              >
                <Link2 className="size-4" /> Create share link
              </Button>
              {resourceType === "proposal" && (
                <p className="mt-2 text-xs text-subtle">Sharing a draft proposal marks it as sent. It becomes “viewed” only when the client actually opens the link.</p>
              )}
            </div>
          </div>
        )}
        <div>
          <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-subtle">Existing links</h4>
          <ul className="divide-y divide-border rounded-lg border border-border">
            {(list.data ?? []).map((l) => {
              const expired = new Date(l.expires_at) < new Date();
              return (
                <li key={l.id} className="flex items-center justify-between gap-3 px-3 py-2 text-[12.5px]">
                  <div>
                    <span className="font-mono">…{l.token_hint}</span>{" "}
                    {l.revoked_at ? <Badge tone="err">Revoked</Badge> : expired ? <Badge tone="warn">Expired</Badge> : <Badge tone="ok">Active</Badge>}{" "}
                    {l.has_passcode && <Badge>Passcode</Badge>}
                    <div className="text-[11px] text-subtle">
                      Expires {date(l.expires_at)} · {l.view_count} view{l.view_count === 1 ? "" : "s"}
                      {l.last_viewed_at ? ` · last ${date(l.last_viewed_at, true)}` : ""}
                    </div>
                  </div>
                  {!l.revoked_at && !expired && (
                    <Button size="xs" variant="ghost" onClick={() => revoke.mutate(l.id)}>
                      Revoke
                    </Button>
                  )}
                </li>
              );
            })}
            {!list.data?.length && <li className="px-3 py-4 text-center text-xs text-subtle">No links yet.</li>}
          </ul>
        </div>
      </div>
    </Modal>
  );
}
