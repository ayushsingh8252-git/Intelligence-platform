"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, CircleDashed, KeyRound, PlugZap, XCircle } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { ago } from "@/lib/format";
import { useSession, useWsKey } from "@/lib/session";
import { Badge, Button, Card, CardHeader, ErrorState, Field, Input, LoadingBlock, Modal, Table, Td, Th } from "@/components/ui";

interface Integration {
  key: string;
  label: string;
  module: string;
  kind: string;
  status: string;
  source: string | null;
  masked: string | null;
  last_checked_at: string | null;
  last_error: string | null;
  editable: boolean;
  keyless?: string;
}
interface Chain {
  tier: string;
  provider: string;
  model: string;
  configured?: boolean;
  cooldown_seconds?: number;
  available?: boolean;
}

const STATUS: Record<string, { label: string; tone: "ok" | "warn" | "neutral" | "err" }> = {
  connected: { label: "Connected", tone: "ok" },
  configured: { label: "Configured on server", tone: "ok" },
  unverified: { label: "Saved, not verified", tone: "warn" },
  keyless_limited: { label: "Keyless (low shared quota)", tone: "warn" },
  pending_credentials: { label: "Pending credentials", tone: "neutral" },
  requires_owner_authorisation: { label: "Requires owner authorisation", tone: "neutral" },
  error: { label: "Error", tone: "err" },
};

export default function IntegrationsSettings() {
  const { isOwner } = useSession();
  const qc = useQueryClient();
  const key = useWsKey("integrations");
  const q = useQuery({ queryKey: key, queryFn: () => api<{ integrations: Integration[]; llm_chains: Chain[] }>("/integrations") });
  const [edit, setEdit] = React.useState<Integration | null>(null);
  const [val, setVal] = React.useState("");
  const [results, setResults] = React.useState<Record<string, { ok: boolean; error: string | null; detail: string | null; elapsed_ms: number }>>({});
  const save = useMutation({
    mutationFn: () => api<{ ok: boolean; error: string | null; detail: string | null; elapsed_ms: number }>(`/integrations/${edit!.key}`, { method: "PUT", body: { api_key: val } }),
    onSuccess: (r) => {
      setResults((s) => ({ ...s, [edit!.key]: r }));
      toast[r.ok ? "success" : "error"](r.ok ? "Key saved and verified" : `Key saved but the test failed: ${r.error}`);
      setEdit(null);
      setVal("");
      qc.invalidateQueries({ queryKey: key });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const test = useMutation({
    mutationFn: (k: string) => api<{ ok: boolean; error: string | null; detail: string | null; elapsed_ms: number }>(`/integrations/${k}/test`, { method: "POST" }),
    onSuccess: (r, k) => {
      setResults((s) => ({ ...s, [k]: r }));
      qc.invalidateQueries({ queryKey: key });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (k: string) => api(`/integrations/${k}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title="Data sources"
          description="Modules that depend on a missing source show “unavailable” in results. They never show estimated or placeholder numbers. Keys are encrypted at rest."
        />
        <ul className="divide-y divide-border">
          {q.data!.integrations.map((i) => {
            const st = STATUS[i.status] ?? { label: i.status, tone: "neutral" as const };
            const r = results[i.key];
            const Icon = st.tone === "ok" ? CheckCircle2 : st.tone === "err" ? XCircle : st.tone === "warn" ? CircleDashed : PlugZap;
            return (
              <li key={i.key} className="flex flex-wrap items-start gap-3 px-5 py-3.5">
                <Icon className={`mt-0.5 size-4 shrink-0 ${st.tone === "ok" ? "text-ok" : st.tone === "err" ? "text-err" : st.tone === "warn" ? "text-warn" : "text-subtle"}`} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-medium">
                    {i.label}
                    <Badge tone={st.tone === "ok" ? "ok" : st.tone === "err" ? "err" : st.tone === "warn" ? "warn" : "neutral"}>{st.label}</Badge>
                    {i.source && <Badge>{i.source === "workspace" ? "workspace key" : "server env"}</Badge>}
                  </div>
                  <div className="text-[12px] text-muted">{i.module}</div>
                  {i.masked && <div className="mt-0.5 font-mono text-[11px] text-subtle">{i.masked}</div>}
                  {i.keyless && i.status === "keyless_limited" && <div className="mt-0.5 text-[11.5px] text-subtle">{i.keyless}</div>}
                  {i.last_error && <div className="mt-0.5 text-[11.5px] text-err">{i.last_error}</div>}
                  {r && (
                    <div className={`mt-1 text-[11.5px] ${r.ok ? "text-ok" : "text-err"}`}>
                      Test {r.ok ? "passed" : "failed"} in {r.elapsed_ms} ms{r.detail ? ` — ${r.detail}` : ""}
                      {r.error ? ` — ${r.error}` : ""}
                    </div>
                  )}
                  {i.last_checked_at && <div className="text-[11px] text-subtle">checked {ago(i.last_checked_at)}</div>}
                </div>
                <div className="flex gap-1.5">
                  {i.kind !== "oauth" && (
                    <Button size="sm" variant="secondary" loading={test.isPending && test.variables === i.key} onClick={() => test.mutate(i.key)}>
                      Test
                    </Button>
                  )}
                  {i.editable && isOwner && (
                    <Button size="sm" variant="secondary" onClick={() => setEdit(i)}>
                      <KeyRound className="size-3.5" /> {i.source === "workspace" ? "Replace key" : "Add key"}
                    </Button>
                  )}
                  {i.source === "workspace" && isOwner && (
                    <Button size="sm" variant="ghost" onClick={() => remove.mutate(i.key)}>
                      Remove
                    </Button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </Card>
      <Card>
        <CardHeader title="AI model routing" description="Fallback chains from server configuration. On rate limits or errors the router moves to the next model, so a single outage does not stop an investigation." />
        <Table>
          <thead>
            <tr>
              <Th>Tier</Th>
              <Th>Provider</Th>
              <Th>Model</Th>
              <Th>State</Th>
            </tr>
          </thead>
          <tbody>
            {q.data!.llm_chains.map((c, idx) => (
              <tr key={idx}>
                <Td className="capitalize">{c.tier}</Td>
                <Td className="capitalize">{c.provider}</Td>
                <Td className="font-mono text-[12px]">{c.model}</Td>
                <Td>
                  {c.configured === false ? (
                    <Badge>No key</Badge>
                  ) : c.cooldown_seconds && c.cooldown_seconds > 0 ? (
                    <Badge tone="warn">Cooling down {c.cooldown_seconds}s</Badge>
                  ) : (
                    <Badge tone="ok">Ready</Badge>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Card>
      <Modal
        open={!!edit}
        onClose={() => setEdit(null)}
        title={`${edit?.label} API key`}
        description="Stored encrypted for this workspace only, and tested immediately."
        footer={
          <>
            <Button variant="ghost" onClick={() => setEdit(null)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={val.length < 8} loading={save.isPending} onClick={() => save.mutate()}>
              Save & test
            </Button>
          </>
        }
      >
        <Field label="API key">
          <Input type="password" autoComplete="off" value={val} onChange={(e) => setVal(e.target.value)} />
        </Field>
      </Modal>
    </div>
  );
}
