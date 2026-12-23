"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { UserPlus } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { ago, date } from "@/lib/format";
import { useSession, useWsKey } from "@/lib/session";
import type { Client } from "@/lib/types";
import {
  Avatar,
  Badge,
  Button,
  Callout,
  Card,
  CardHeader,
  ConfirmButton,
  CopyButton,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Modal,
  Select,
  Switch,
  Table,
  Td,
  Th,
} from "@/components/ui";

interface Members {
  members: {
    id: string;
    user_id: string;
    name: string;
    email: string;
    role: string;
    client_id: string | null;
    can_run_investigations: boolean;
    joined_at: string;
    last_login_at: string | null;
  }[];
  invitations: { id: string; email: string; role: string; expires_at: string; expired: boolean; created_at: string }[];
}

const ROLE_LABEL: Record<string, string> = { owner: "Owner", member: "Team member", client_viewer: "Client viewer" };

export default function TeamSettings() {
  const { isOwner, me } = useSession();
  const qc = useQueryClient();
  const key = useWsKey("members");
  const q = useQuery({ queryKey: key, queryFn: () => api<Members>("/workspaces/current/members") });
  const clients = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients") });
  const [open, setOpen] = React.useState(false);
  const [inv, setInv] = React.useState({ email: "", role: "member", can_run_investigations: true, client_id: "" });
  const [link, setLink] = React.useState<{ link: string; email_sent: boolean } | null>(null);
  const invite = useMutation({
    mutationFn: () => api<{ link: string; email_sent: boolean }>("/workspaces/current/invitations", { method: "POST", body: { ...inv, client_id: inv.client_id || null } }),
    onSuccess: (r) => {
      setLink(r);
      qc.invalidateQueries({ queryKey: key });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/workspaces/current/invitations/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) => api(`/workspaces/current/members/${id}`, { method: "PATCH", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/workspaces/current/members/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (q.isLoading) return <LoadingBlock rows={5} />;
  if (q.error) return <ErrorState error={q.error} />;
  const clientName = (id: string | null) => clients.data?.find((c) => c.id === id)?.name;
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title="Members"
          description="Owners manage billing, branding and people. Team members work on clients. Client viewers see only reports and proposals shared with their client."
          action={
            isOwner && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  setLink(null);
                  setInv({ email: "", role: "member", can_run_investigations: true, client_id: "" });
                  setOpen(true);
                }}
              >
                <UserPlus className="size-3.5" /> Invite
              </Button>
            )
          }
        />
        <Table>
          <thead>
            <tr>
              <Th>Person</Th>
              <Th>Role</Th>
              <Th>Can run investigations</Th>
              <Th>Last sign-in</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {q.data!.members.map((m) => (
              <tr key={m.id}>
                <Td>
                  <div className="flex items-center gap-2.5">
                    <Avatar name={m.name} />
                    <div>
                      <div className="font-medium">
                        {m.name} {m.user_id === me.user.id && <span className="text-subtle">(you)</span>}
                      </div>
                      <div className="text-[11.5px] text-subtle">{m.email}</div>
                    </div>
                  </div>
                </Td>
                <Td>
                  {isOwner && m.user_id !== me.user.id && m.role !== "client_viewer" ? (
                    <Select className="h-8 w-40" value={m.role} onChange={(e) => patch.mutate({ id: m.id, body: { role: e.target.value } })}>
                      <option value="owner">Owner</option>
                      <option value="member">Team member</option>
                    </Select>
                  ) : (
                    <span>
                      {ROLE_LABEL[m.role]}
                      {m.client_id && <span className="text-subtle"> · {clientName(m.client_id) ?? "client"}</span>}
                    </span>
                  )}
                </Td>
                <Td>
                  {m.role === "member" ? (
                    <Switch checked={m.can_run_investigations} disabled={!isOwner} onChange={(v) => patch.mutate({ id: m.id, body: { can_run_investigations: v } })} />
                  ) : (
                    <span className="text-muted">{m.role === "owner" ? "Yes" : "No"}</span>
                  )}
                </Td>
                <Td className="text-muted">{m.last_login_at ? ago(m.last_login_at) : "Never"}</Td>
                <Td className="text-right">
                  {isOwner && m.user_id !== me.user.id && (
                    <ConfirmButton title={`Remove ${m.name}?`} description="They lose access to this workspace immediately." onConfirm={() => remove.mutateAsync(m.id)} size="xs">
                      Remove
                    </ConfirmButton>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Card>
      {q.data!.invitations.length > 0 && (
        <Card>
          <CardHeader title="Pending invitations" />
          <ul className="divide-y divide-border">
            {q.data!.invitations.map((i) => (
              <li key={i.id} className="flex items-center justify-between px-5 py-2.5 text-[13px]">
                <span>
                  {i.email} · {ROLE_LABEL[i.role]} {i.expired ? <Badge tone="warn">Expired</Badge> : <span className="text-subtle">· expires {date(i.expires_at)}</span>}
                </span>
                {isOwner && (
                  <Button size="xs" variant="ghost" onClick={() => revoke.mutate(i.id)}>
                    Revoke
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Modal open={open} onClose={() => setOpen(false)} title="Invite someone" size="md">
        {link ? (
          <div className="space-y-3">
            <Callout tone={link.email_sent ? "ok" : "warn"} title={link.email_sent ? "Invitation emailed" : "Email delivery is not configured"}>
              {link.email_sent ? "They can also use this link:" : "Copy this link and send it to them yourself. It expires in 7 days."}
            </Callout>
            <div className="flex gap-2">
              <Input readOnly value={link.link} className="font-mono text-xs" />
              <CopyButton text={link.link} />
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <Field label="Email">
              <Input type="email" value={inv.email} onChange={(e) => setInv({ ...inv, email: e.target.value })} />
            </Field>
            <Field label="Role">
              <Select value={inv.role} onChange={(e) => setInv({ ...inv, role: e.target.value })}>
                <option value="member">Team member</option>
                <option value="owner">Owner</option>
                <option value="client_viewer">Client viewer (read-only portal)</option>
              </Select>
            </Field>
            {inv.role === "client_viewer" && (
              <Field label="Client" hint="Client viewers only see reports and proposals you share with this client.">
                <Select value={inv.client_id} onChange={(e) => setInv({ ...inv, client_id: e.target.value })}>
                  <option value="">Select client…</option>
                  {(clients.data ?? []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            {inv.role === "member" && <Switch checked={inv.can_run_investigations} onChange={(v) => setInv({ ...inv, can_run_investigations: v })} label="Can start investigations" />}
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button variant="primary" disabled={!inv.email || (inv.role === "client_viewer" && !inv.client_id)} loading={invite.isPending} onClick={() => invite.mutate()}>
                Create invitation
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
