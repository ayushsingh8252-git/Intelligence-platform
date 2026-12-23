"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Pencil, Plus, Tag, Trash2 } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { CATEGORY_LABELS, PRICING_MODEL, money } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Service } from "@/lib/types";
import {
  Badge,
  Button,
  Callout,
  Card,
  ConfirmButton,
  EmptyState,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Modal,
  PageHeader,
  Select,
  Switch,
  TagInput,
  Textarea,
} from "@/components/ui";

interface Ws {
  currency: string;
}

export default function ServicesPage() {
  const qc = useQueryClient();
  const key = useWsKey("services");
  const q = useQuery({ queryKey: key, queryFn: () => api<Service[]>("/services") });
  const ws = useQuery({ queryKey: useWsKey("workspace"), queryFn: () => api<Ws>("/workspaces/current") });
  const cur = ws.data?.currency ?? "INR";
  const [edit, setEdit] = React.useState<Partial<Service> | null>(null);
  const save = useMutation({
    mutationFn: (s: Partial<Service>) => {
      const body = {
        name: s.name,
        description: s.description || null,
        categories: s.categories ?? [],
        base_price: Number(s.base_price ?? 0),
        pricing_model: s.pricing_model ?? "one_time",
        delivery_time: s.delivery_time || null,
        scope: s.scope || null,
        deliverables: s.deliverables ?? [],
        maintenance_fee: s.maintenance_fee != null && String(s.maintenance_fee) !== "" ? Number(s.maintenance_fee) : null,
        is_active: s.is_active ?? true,
      };
      return s.id ? api(`/services/${s.id}`, { method: "PATCH", body }) : api(`/services`, { method: "POST", body });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: key });
      setEdit(null);
      toast.success("Service saved");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/services/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const rows = q.data ?? [];
  const samples = rows.filter((s) => s.is_sample).length;
  return (
    <div>
      <PageHeader
        title="Services & pricing"
        description="Your catalogue. Proposals and automation recommendations are priced only from these services. Prices are never invented."
        actions={
          <Button variant="primary" onClick={() => setEdit({ pricing_model: "one_time", is_active: true, categories: [], deliverables: [] })}>
            <Plus className="size-4" /> Add service
          </Button>
        }
      />
      {samples > 0 && (
        <Callout tone="warn" title={`${samples} service${samples > 1 ? "s use" : " uses"} sample pricing`} className="mb-4">
          These were added to get you started. Review and edit each price to match your agency. Editing a service removes its sample label.
        </Callout>
      )}
      {q.isLoading ? (
        <LoadingBlock rows={6} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !rows.length ? (
        <Card>
          <EmptyState icon={Tag} title="No services" description="Add the services you sell so proposals can be priced." action={<Button onClick={() => setEdit({ pricing_model: "one_time", is_active: true })}>Add service</Button>} />
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {rows.map((s) => (
            <Card key={s.id} className="flex flex-col p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[14px] font-semibold">{s.name}</div>
                  <div className="mt-0.5 flex flex-wrap gap-1">
                    {s.is_sample && <Badge tone="warn">Sample price</Badge>}
                    {!s.is_active && <Badge>Inactive</Badge>}
                    <Badge>{PRICING_MODEL[s.pricing_model]}</Badge>
                  </div>
                </div>
                <div className="text-right">
                  <div className="tabular text-[17px] font-semibold">{money(s.base_price, cur)}</div>
                  <div className="text-[11px] text-subtle">{s.pricing_model === "monthly" ? "per month" : s.pricing_model === "hourly" ? "per hour" : "one-time"}</div>
                </div>
              </div>
              {s.description && <p className="mt-2 line-clamp-3 text-[12.5px] text-muted">{s.description}</p>}
              <div className="mt-2 flex flex-wrap gap-1">
                {s.categories.map((c) => (
                  <span key={c} className="rounded bg-bg-muted px-1.5 py-0.5 text-[10.5px] text-muted">
                    {CATEGORY_LABELS[c] ?? c}
                  </span>
                ))}
              </div>
              <div className="mt-auto flex items-center justify-between pt-3 text-[11.5px] text-subtle">
                <span>
                  {s.delivery_time ?? "—"}
                  {s.maintenance_fee ? ` · ${money(s.maintenance_fee, cur)}/mo maintenance` : ""}
                </span>
                <span className="flex gap-1">
                  <Button size="xs" variant="ghost" onClick={() => setEdit(s)} aria-label="Edit">
                    <Pencil className="size-3.5" />
                  </Button>
                  <ConfirmButton title={`Delete ${s.name}?`} description="Existing proposals keep their line items." onConfirm={() => del.mutateAsync(s.id)} size="xs">
                    <Trash2 className="size-3.5" />
                  </ConfirmButton>
                </span>
              </div>
            </Card>
          ))}
        </div>
      )}
      <Modal
        open={!!edit}
        onClose={() => setEdit(null)}
        title={edit?.id ? "Edit service" : "Add service"}
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setEdit(null)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!edit?.name?.trim()} loading={save.isPending} onClick={() => edit && save.mutate(edit)}>
              Save
            </Button>
          </>
        }
      >
        {edit && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name" className="sm:col-span-2">
              <Input value={edit.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
            </Field>
            <Field label={`Base price (${cur})`}>
              <Input type="number" min={0} value={edit.base_price ?? ""} onChange={(e) => setEdit({ ...edit, base_price: e.target.value as unknown as number })} />
            </Field>
            <Field label="Pricing model">
              <Select value={edit.pricing_model} onChange={(e) => setEdit({ ...edit, pricing_model: e.target.value as Service["pricing_model"] })}>
                {Object.entries(PRICING_MODEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Delivery time" optional>
              <Input value={edit.delivery_time ?? ""} onChange={(e) => setEdit({ ...edit, delivery_time: e.target.value })} placeholder="e.g. 2–3 weeks" />
            </Field>
            <Field label={`Monthly maintenance (${cur})`} optional>
              <Input
                type="number"
                min={0}
                value={edit.maintenance_fee ?? ""}
                onChange={(e) => setEdit({ ...edit, maintenance_fee: e.target.value === "" ? null : (e.target.value as unknown as number) })}
              />
            </Field>
            <Field label="Covers finding categories" className="sm:col-span-2" hint="Used to match services to findings when drafting proposals.">
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(CATEGORY_LABELS).map(([k, v]) => {
                  const on = edit.categories?.includes(k);
                  return (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setEdit({ ...edit, categories: on ? edit.categories!.filter((x) => x !== k) : [...(edit.categories ?? []), k] })}
                      className={`rounded-md border px-2 py-1 text-xs ${on ? "border-accent bg-accent-soft text-accent-soft-fg" : "border-border text-muted hover:bg-bg-subtle"}`}
                    >
                      {v}
                    </button>
                  );
                })}
              </div>
            </Field>
            <Field label="Description" optional className="sm:col-span-2">
              <Textarea value={edit.description ?? ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
            </Field>
            <Field label="Scope" optional className="sm:col-span-2">
              <Textarea value={edit.scope ?? ""} onChange={(e) => setEdit({ ...edit, scope: e.target.value })} />
            </Field>
            <Field label="Deliverables" optional className="sm:col-span-2">
              <TagInput value={edit.deliverables ?? []} onChange={(v) => setEdit({ ...edit, deliverables: v })} />
            </Field>
            <Switch checked={edit.is_active ?? true} onChange={(v) => setEdit({ ...edit, is_active: v })} label="Active (available for proposals)" />
          </div>
        )}
      </Modal>
    </div>
  );
}
