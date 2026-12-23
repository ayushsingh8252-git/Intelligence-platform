"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import type { Client } from "@/lib/types";
import { Button, Field, Input, Modal, Select, TagInput, Textarea } from "@/components/ui";

type Draft = Omit<Partial<Client>, "service_areas"> & { service_areas?: string[] };

export function ClientFormModal({
  open,
  onClose,
  client,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  client?: Client | null;
  onSaved?: (c: Client) => void;
}) {
  const qc = useQueryClient();
  const [f, setF] = React.useState<Draft>({});
  React.useEffect(() => {
    if (open) setF(client ? { ...client } : { status: "prospect", service_areas: [] });
  }, [open, client]);
  const set = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setF({ ...f, [k]: e.target.value });
  const m = useMutation({
    mutationFn: () => {
      const body = {
        name: f.name,
        website: f.website || null,
        industry: f.industry || null,
        business_type: f.business_type || null,
        country: f.country || null,
        city: f.city || null,
        service_areas: f.service_areas ?? [],
        contact_name: f.contact_name || null,
        contact_email: f.contact_email || null,
        contact_phone: f.contact_phone || null,
        notes: f.notes || null,
        status: f.status ?? "prospect",
        assigned_member_ids: [],
      };
      return client ? api<Client>(`/clients/${client.id}`, { method: "PATCH", body }) : api<Client>(`/clients`, { method: "POST", body });
    },
    onSuccess: (c) => {
      qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("clients") || x.queryKey.includes("client") });
      toast.success(client ? "Client updated" : "Client added");
      onSaved?.(c);
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={client ? "Edit client" : "Add client"}
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!f.name?.trim()} loading={m.isPending} onClick={() => m.mutate()}>
            {client ? "Save changes" : "Add client"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Business name">
          <Input value={f.name ?? ""} onChange={set("name")} autoFocus />
        </Field>
        <Field label="Website" optional>
          <Input value={f.website ?? ""} onChange={set("website")} placeholder="https://" />
        </Field>
        <Field label="Industry" optional>
          <Input value={f.industry ?? ""} onChange={set("industry")} />
        </Field>
        <Field label="Status">
          <Select value={f.status ?? "prospect"} onChange={set("status")}>
            <option value="prospect">Prospect</option>
            <option value="active">Active</option>
            <option value="archived">Archived</option>
          </Select>
        </Field>
        <Field label="City" optional>
          <Input value={f.city ?? ""} onChange={set("city")} />
        </Field>
        <Field label="Country" optional>
          <Input value={f.country ?? ""} onChange={set("country")} />
        </Field>
        <Field label="Service areas" optional className="sm:col-span-2">
          <TagInput value={f.service_areas ?? []} onChange={(v) => setF({ ...f, service_areas: v })} />
        </Field>
        <Field label="Contact name" optional>
          <Input value={f.contact_name ?? ""} onChange={set("contact_name")} />
        </Field>
        <Field label="Contact email" optional>
          <Input type="email" value={f.contact_email ?? ""} onChange={set("contact_email")} />
        </Field>
        <Field label="Contact phone" optional>
          <Input value={f.contact_phone ?? ""} onChange={set("contact_phone")} />
        </Field>
        <Field label="Notes" optional className="sm:col-span-2">
          <Textarea value={f.notes ?? ""} onChange={set("notes")} />
        </Field>
      </div>
    </Modal>
  );
}
