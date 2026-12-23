"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Upload } from "lucide-react";
import { api, errorMessage, fileUrl } from "@/lib/api";
import { useSession, useWsKey } from "@/lib/session";
import { Button, Callout, Card, CardHeader, ErrorState, Field, Input, LoadingBlock, Textarea } from "@/components/ui";

interface Ws {
  id: string;
  name: string;
  brand_name: string | null;
  brand_color: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  website: string | null;
  address: string | null;
  report_footer: string | null;
  proposal_footer: string | null;
  currency: string;
  language: string | null;
  default_tax_rate: number | null;
  default_terms: string | null;
  has_logo: boolean;
  plan: string;
  monthly_investigation_limit: number;
}

const FIELDS: (keyof Ws)[] = [
  "name",
  "brand_name",
  "brand_color",
  "contact_email",
  "contact_phone",
  "website",
  "address",
  "report_footer",
  "proposal_footer",
  "currency",
  "language",
  "default_tax_rate",
  "default_terms",
];

export default function WorkspaceSettings() {
  const { isOwner, refresh } = useSession();
  const qc = useQueryClient();
  const key = useWsKey("workspace");
  const q = useQuery({ queryKey: key, queryFn: () => api<Ws>("/workspaces/current") });
  const [f, setF] = React.useState<Partial<Ws>>({});
  const [logoV, setLogoV] = React.useState(0);
  React.useEffect(() => {
    if (q.data) setF(q.data);
  }, [q.data]);
  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {};
      for (const k of FIELDS) {
        const v = f[k];
        body[k] = v === "" ? null : k === "default_tax_rate" && v != null ? Number(v) : v;
      }
      if (!body.name) delete body.name;
      if (!body.currency) delete body.currency;
      return api<Ws>("/workspaces/current", { method: "PATCH", body });
    },
    onSuccess: (d) => {
      qc.setQueryData(key, d);
      refresh();
      toast.success("Workspace saved. Regenerate existing reports to apply new branding.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return api("/workspaces/current/logo", { method: "POST", body: fd });
    },
    onSuccess: () => {
      setLogoV((v) => v + 1);
      qc.invalidateQueries({ queryKey: key });
      refresh();
      toast.success("Logo uploaded");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const removeLogo = useMutation({
    mutationFn: () => api("/workspaces/current/logo", { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: key });
      refresh();
    },
  });
  if (q.isLoading) return <LoadingBlock rows={6} />;
  if (q.error) return <ErrorState error={q.error} />;
  const set = (k: keyof Ws) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const ro = !isOwner;
  return (
    <div className="space-y-5">
      {ro && <Callout tone="info">Only workspace owners can change branding.</Callout>}
      <Card>
        <CardHeader title="White-label branding" description="Used on reports, proposals, share pages and client-facing views" />
        <div className="grid gap-4 p-5 sm:grid-cols-2">
          <Field label="Workspace name">
            <Input value={f.name ?? ""} onChange={set("name")} disabled={ro} />
          </Field>
          <Field label="Brand name on documents">
            <Input value={f.brand_name ?? ""} onChange={set("brand_name")} disabled={ro} />
          </Field>
          <Field label="Brand colour" hint="Hex, e.g. #0F766E">
            <div className="flex gap-2">
              <input
                type="color"
                value={f.brand_color || "#0f766e"}
                onChange={(e) => setF({ ...f, brand_color: e.target.value })}
                disabled={ro}
                className="h-9 w-12 cursor-pointer rounded-lg border border-border bg-surface p-1"
                aria-label="Pick brand colour"
              />
              <Input value={f.brand_color ?? ""} onChange={set("brand_color")} disabled={ro} placeholder="#0F766E" />
            </div>
          </Field>
          <Field label="Logo" hint="PNG, JPEG or WebP, up to 1 MB">
            <div className="flex items-center gap-3">
              {q.data!.has_logo ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={`${fileUrl("/workspaces/current/logo")}&v=${logoV}`} alt="Workspace logo" className="h-10 max-w-[140px] rounded border border-border bg-white object-contain p-1" />
              ) : (
                <span className="text-xs text-subtle">No logo</span>
              )}
              {!ro && (
                <>
                  <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-border bg-surface px-3 text-[13px] font-medium shadow-card hover:bg-bg-subtle">
                    <Upload className="size-3.5" /> Upload
                    <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
                  </label>
                  {q.data!.has_logo && (
                    <Button size="sm" variant="ghost" onClick={() => removeLogo.mutate()}>
                      Remove
                    </Button>
                  )}
                </>
              )}
            </div>
          </Field>
          <Field label="Contact email" optional>
            <Input value={f.contact_email ?? ""} onChange={set("contact_email")} disabled={ro} />
          </Field>
          <Field label="Contact phone" optional>
            <Input value={f.contact_phone ?? ""} onChange={set("contact_phone")} disabled={ro} />
          </Field>
          <Field label="Website" optional>
            <Input value={f.website ?? ""} onChange={set("website")} disabled={ro} />
          </Field>
          <Field label="Address" optional>
            <Input value={f.address ?? ""} onChange={set("address")} disabled={ro} />
          </Field>
          <Field label="Report footer" optional className="sm:col-span-2">
            <Input value={f.report_footer ?? ""} onChange={set("report_footer")} disabled={ro} />
          </Field>
          <Field label="Proposal footer" optional className="sm:col-span-2">
            <Input value={f.proposal_footer ?? ""} onChange={set("proposal_footer")} disabled={ro} />
          </Field>
        </div>
      </Card>
      <Card>
        <CardHeader title="Commercial defaults" description="Applied to new proposals" />
        <div className="grid gap-4 p-5 sm:grid-cols-3">
          <Field label="Currency" hint="ISO code, e.g. INR, USD">
            <Input value={f.currency ?? ""} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} maxLength={3} disabled={ro} />
          </Field>
          <Field label="Default tax %">
            <Input type="number" value={f.default_tax_rate ?? ""} onChange={set("default_tax_rate")} disabled={ro} />
          </Field>
          <Field label="Language">
            <Input value={f.language ?? ""} onChange={set("language")} disabled={ro} />
          </Field>
          <Field label="Default terms" className="sm:col-span-3">
            <Textarea value={f.default_terms ?? ""} onChange={set("default_terms")} disabled={ro} className="min-h-[140px]" />
          </Field>
        </div>
      </Card>
      {!ro && (
        <div className="flex items-center justify-between">
          <p className="text-xs text-subtle">
            Plan: {q.data!.plan} · {q.data!.monthly_investigation_limit} investigations per month
          </p>
          <Button variant="primary" loading={save.isPending} onClick={() => save.mutate()}>
            Save workspace
          </Button>
        </div>
      )}
    </div>
  );
}
