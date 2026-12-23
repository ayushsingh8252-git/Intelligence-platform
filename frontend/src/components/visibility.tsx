"use client";

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, X } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { useWsKey } from "@/lib/session";
import type { Client } from "@/lib/types";
import { Badge, Button, Checkbox, Field, Input, Modal, Select, TagInput } from "@/components/ui";
import { ProviderIcon } from "@/components/brand-icons";

export interface VisProvider {
  key: string;
  label: string;
  method: string;
  connected: boolean;
  grounded: boolean;
  models: string[];
}

export interface VisProject {
  id: string;
  client_id: string | null;
  brand_name: string;
  brand_domain: string | null;
  aliases: string[];
  industry: string | null;
  country: string | null;
  city: string | null;
  competitors: { name: string; domain?: string | null }[];
  topics: string[];
  providers: string[];
  approved_prompts?: number;
  last_run?: { id: string; status: string; created_at: string; completed_at: string | null; summary: { responses?: number; brand_mentions?: number } } | null;
}

export function ProjectForm({
  open,
  onClose,
  project,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  project?: VisProject | null;
  onSaved: (p: VisProject) => void;
}) {
  const providers = useQuery({ queryKey: useWsKey("vis-providers"), queryFn: () => api<VisProvider[]>("/visibility/providers") });
  const clients = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients") });
  const [f, setF] = React.useState<Partial<VisProject>>({});
  React.useEffect(() => {
    if (open)
      setF(
        project ?? { brand_name: "", aliases: [], competitors: [], topics: [], providers: ["gemini_search", "gemini", "groq_oss"], country: "India" },
      );
  }, [open, project]);
  const m = useMutation({
    mutationFn: () => {
      const body = {
        client_id: f.client_id || null,
        brand_name: f.brand_name,
        brand_domain: f.brand_domain || null,
        aliases: f.aliases ?? [],
        industry: f.industry || null,
        country: f.country || null,
        city: f.city || null,
        competitors: (f.competitors ?? []).filter((c) => c.name.trim()),
        topics: f.topics ?? [],
        providers: f.providers ?? [],
      };
      return project ? api<VisProject>(`/visibility/projects/${project.id}`, { method: "PATCH", body }) : api<VisProject>(`/visibility/projects`, { method: "POST", body });
    },
    onSuccess: (p) => {
      onSaved(p);
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={project ? "Edit tracking project" : "Track AI visibility"}
      description="Measure whether AI assistants mention a brand when customers ask unbranded questions."
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!f.brand_name?.trim() || !f.providers?.length} loading={m.isPending} onClick={() => m.mutate()}>
            Save
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Brand name">
          <Input value={f.brand_name ?? ""} onChange={(e) => setF({ ...f, brand_name: e.target.value })} />
        </Field>
        <Field label="Brand domain" optional>
          <Input value={f.brand_domain ?? ""} onChange={(e) => setF({ ...f, brand_domain: e.target.value })} placeholder="example.com" />
        </Field>
        <Field label="Other names / spellings" optional className="sm:col-span-2" hint="Matched case-insensitively in AI answers.">
          <TagInput value={f.aliases ?? []} onChange={(v) => setF({ ...f, aliases: v })} />
        </Field>
        <Field label="Industry" optional>
          <Input value={f.industry ?? ""} onChange={(e) => setF({ ...f, industry: e.target.value })} />
        </Field>
        <Field label="Client" optional>
          <Select value={f.client_id ?? ""} onChange={(e) => setF({ ...f, client_id: e.target.value || null })}>
            <option value="">None</option>
            {(clients.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="City" optional>
          <Input value={f.city ?? ""} onChange={(e) => setF({ ...f, city: e.target.value })} />
        </Field>
        <Field label="Country" optional>
          <Input value={f.country ?? ""} onChange={(e) => setF({ ...f, country: e.target.value })} />
        </Field>
        <Field label="Topics" optional className="sm:col-span-2" hint="Used to suggest realistic customer prompts.">
          <TagInput value={f.topics ?? []} onChange={(v) => setF({ ...f, topics: v })} placeholder="e.g. local SEO services" />
        </Field>
        <Field label="Competitors to track" optional className="sm:col-span-2">
          <div className="space-y-2">
            {(f.competitors ?? []).map((c, i) => (
              <div key={i} className="flex gap-2">
                <Input placeholder="Name" value={c.name} onChange={(e) => setF({ ...f, competitors: f.competitors!.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} />
                <Input placeholder="domain.com" value={c.domain ?? ""} onChange={(e) => setF({ ...f, competitors: f.competitors!.map((x, j) => (j === i ? { ...x, domain: e.target.value } : x)) })} />
                <Button size="sm" variant="ghost" onClick={() => setF({ ...f, competitors: f.competitors!.filter((_, j) => j !== i) })} aria-label="Remove">
                  <X className="size-3.5" />
                </Button>
              </div>
            ))}
            {(f.competitors?.length ?? 0) < 15 && (
              <Button size="sm" variant="ghost" onClick={() => setF({ ...f, competitors: [...(f.competitors ?? []), { name: "", domain: "" }] })}>
                <Plus className="size-3.5" /> Add competitor
              </Button>
            )}
          </div>
        </Field>
        <div className="sm:col-span-2">
          <div className="mb-2 text-[13px] font-medium">Measure on</div>
          <div className="grid gap-2 sm:grid-cols-2">
            {(providers.data ?? []).map((p) =>
              p.connected ? (
                <Checkbox
                  key={p.key}
                  checked={f.providers?.includes(p.key) ?? false}
                  onChange={(v) => setF({ ...f, providers: v ? [...(f.providers ?? []), p.key] : (f.providers ?? []).filter((x) => x !== p.key) })}
                  label={
                    <span className="flex flex-wrap items-center gap-1.5">
                      <ProviderIcon provider={p.key} className="size-4 shrink-0" />
                      {p.label} {p.grounded && <Badge tone="accent">web-grounded</Badge>}
                    </span>
                  }
                  description={p.method}
                />
              ) : (
                <div key={p.key} className="rounded-lg border border-dashed border-border p-3 opacity-80">
                  <div className="flex items-center gap-1.5 text-sm font-medium text-muted">
                    <ProviderIcon provider={p.key} className="size-4 shrink-0 text-subtle" /> {p.label} <Badge>Not connected</Badge>
                  </div>
                  <div className="mt-0.5 text-xs text-subtle">{p.method}</div>
                </div>
              ),
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}

