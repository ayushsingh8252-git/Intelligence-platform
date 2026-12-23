"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, ArrowRight, Check, Globe, Radar } from "lucide-react";
import { api, ApiError, errorMessage } from "@/lib/api";
import { AGENT_META, MODULE_LABELS, cn } from "@/lib/format";
import { useQueryParams } from "@/lib/hooks";
import { useSession, useWsKey } from "@/lib/session";
import type { Client, Investigation } from "@/lib/types";
import { Button, Callout, Card, Checkbox, EmptyState, Field, Input, Select, TagInput, Textarea } from "@/components/ui";

interface Options {
  modules: string[];
  depths: Record<string, { label: string; pages: number; browser_pages: number; description: string }>;
  agents: Record<string, { name: string; role: string }>;
}

const STEPS = ["Website", "Business", "Goals", "Scope"] as const;

const MODULE_AGENT: Record<string, string> = {
  technical_seo: "technical",
  onpage_seo: "content",
  content: "content",
  aeo: "aeo",
  geo: "geo",
  local_seo: "local",
  competitors: "competitor",
  conversion: "conversion",
  automation: "automation",
  ai_visibility: "geo",
};

export default function NewInvestigationPage() {
  const router = useRouter();
  const params = useQueryParams();
  const { canRun } = useSession();
  const opts = useQuery({ queryKey: useWsKey("inv-options"), queryFn: () => api<Options>("/investigations/options") });
  const clients = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients") });
  const [step, setStep] = React.useState(0);
  const [f, setF] = React.useState({
    url: "",
    business_name: "",
    client_id: "",
    industry: "",
    business_type: "",
    country: "India",
    city: "",
    service_areas: [] as string[],
    language: "English",
    services: [] as string[],
    products: [] as string[],
    target_audience: "",
    competitors: [] as string[],
    objective: "",
    conversion_goal: "",
    modules: [] as string[],
    depth: "standard",
  });
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((s) => ({ ...s, [k]: v }));

  React.useEffect(() => {
    if (opts.data && !f.modules.length) set("modules", opts.data.modules);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opts.data]);

  // Prefill from an existing client (?client=)
  React.useEffect(() => {
    const cid = params?.get("client");
    if (!cid || !clients.data) return;
    const c = clients.data.find((x) => x.id === cid);
    if (c)
      setF((s) => ({
        ...s,
        client_id: c.id,
        url: c.website ?? s.url,
        business_name: c.name,
        industry: c.industry ?? "",
        business_type: c.business_type ?? "",
        country: c.country ?? s.country,
        city: c.city ?? "",
        service_areas: c.service_areas ?? [],
      }));
  }, [params, clients.data]);

  const create = useMutation({
    mutationFn: () =>
      api<Investigation>("/investigations", {
        method: "POST",
        body: {
          ...f,
          url: f.url.trim(),
          client_id: f.client_id || null,
          create_client: !f.client_id,
          industry: f.industry || null,
          business_type: f.business_type || null,
          city: f.city || null,
          country: f.country || null,
          target_audience: f.target_audience || null,
          objective: f.objective || null,
          conversion_goal: f.conversion_goal || null,
        },
      }),
    onSuccess: (inv) => router.push(`/investigations/${inv.id}?tab=studio`),
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) {
        try {
          const d = JSON.parse((e.data as { detail: string }).detail);
          toast.error(d.message, { action: { label: "Open it", onClick: () => router.push(`/investigations/${d.id}`) } });
          return;
        } catch {
          /* fallthrough */
        }
      }
      toast.error(errorMessage(e));
    },
  });

  function validate(s: number): boolean {
    const e: Record<string, string> = {};
    if (s === 0) {
      const u = f.url.trim();
      if (!u) e.url = "Enter the website to investigate";
      else if (!/^(https?:\/\/)?[a-z0-9.-]+\.[a-z]{2,}(\/.*)?$/i.test(u)) e.url = "Enter a valid public website address";
      if (!f.business_name.trim()) e.business_name = "Business name is required";
    }
    if (s === 3 && !f.modules.length) e.modules = "Select at least one module";
    setErrors(e);
    return !Object.keys(e).length;
  }

  if (!canRun)
    return (
      <EmptyState
        icon={Radar}
        title="You can't start investigations"
        description="Ask a workspace owner to grant you permission to run investigations."
      />
    );

  const agents = [...new Set(f.modules.map((m) => MODULE_AGENT[m]))];

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-6">
        <h1 className="font-display text-[28px] leading-tight">New investigation</h1>
        <p className="mt-1 text-sm text-muted">
          A brief helps the agents interpret the site. Only the website and business name are required; everything else sharpens the analysis.
        </p>
      </div>
      <ol className="mb-6 flex items-center gap-2">
        {STEPS.map((s, i) => (
          <li key={s} className="flex flex-1 items-center gap-2">
            <button
              type="button"
              onClick={() => i < step && setStep(i)}
              className={cn(
                "flex items-center gap-2 text-[13px] font-medium",
                i === step ? "text-fg" : i < step ? "text-muted hover:text-fg" : "text-subtle",
              )}
            >
              <span
                className={cn(
                  "grid size-6 place-items-center rounded-full border text-[11px]",
                  i < step ? "border-accent bg-accent text-accent-fg" : i === step ? "border-fg text-fg" : "border-border text-subtle",
                )}
              >
                {i < step ? <Check className="size-3" /> : i + 1}
              </span>
              {s}
            </button>
            {i < STEPS.length - 1 && <span className="h-px flex-1 bg-border" />}
          </li>
        ))}
      </ol>

      <Card className="p-6">
        {step === 0 && (
          <div className="space-y-5">
            <Field label="Website URL" htmlFor="url" error={errors.url} hint="Public websites only. Private, local and internal network addresses are blocked.">
              <div className="relative">
                <Globe className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-subtle" />
                <Input id="url" className="pl-9" placeholder="https://www.example.com" value={f.url} onChange={(e) => set("url", e.target.value)} autoFocus />
              </div>
            </Field>
            <Field label="Business name" htmlFor="bn" error={errors.business_name}>
              <Input id="bn" value={f.business_name} onChange={(e) => set("business_name", e.target.value)} />
            </Field>
            <Field label="Client" hint="Link to an existing client. Otherwise we match one by website, or create a new client record.">
              <Select value={f.client_id} onChange={(e) => set("client_id", e.target.value)}>
                <option value="">Create a new client from this brief</option>
                {(clients.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        )}
        {step === 1 && (
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Industry" optional>
              <Input value={f.industry} onChange={(e) => set("industry", e.target.value)} placeholder="e.g. Dental clinic" />
            </Field>
            <Field label="Business type" optional>
              <Select value={f.business_type} onChange={(e) => set("business_type", e.target.value)}>
                <option value="">Not specified</option>
                {["Local service business", "Agency", "E-commerce", "SaaS", "Professional services", "Healthcare", "Hospitality", "Education", "Manufacturing", "Other"].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </Select>
            </Field>
            <Field label="Country" optional>
              <Input value={f.country} onChange={(e) => set("country", e.target.value)} />
            </Field>
            <Field label="City" optional hint="Used for local SEO checks and the map.">
              <Input value={f.city} onChange={(e) => set("city", e.target.value)} />
            </Field>
            <Field label="Service areas" optional className="sm:col-span-2" hint="Press Enter or comma after each area.">
              <TagInput value={f.service_areas} onChange={(v) => set("service_areas", v)} placeholder="e.g. Ahmedabad, Surat" />
            </Field>
            <Field label="Main services" optional className="sm:col-span-2">
              <TagInput value={f.services} onChange={(v) => set("services", v)} placeholder="e.g. Teeth whitening" />
            </Field>
            <Field label="Products" optional className="sm:col-span-2">
              <TagInput value={f.products} onChange={(v) => set("products", v)} />
            </Field>
            <Field label="Website language" optional>
              <Input value={f.language} onChange={(e) => set("language", e.target.value)} />
            </Field>
          </div>
        )}
        {step === 2 && (
          <div className="space-y-5">
            <Field label="Target audience" optional>
              <Textarea value={f.target_audience} onChange={(e) => set("target_audience", e.target.value)} placeholder="Who buys, and what do they need?" />
            </Field>
            <Field label="Business objective" optional>
              <Textarea value={f.objective} onChange={(e) => set("objective", e.target.value)} placeholder="e.g. More qualified enquiries from Ahmedabad" />
            </Field>
            <Field label="Primary conversion goal" optional>
              <Select value={f.conversion_goal} onChange={(e) => set("conversion_goal", e.target.value)}>
                <option value="">Not specified</option>
                {["Contact form enquiries", "Phone calls", "WhatsApp messages", "Appointment bookings", "Online purchases", "Quote requests", "Sign-ups"].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </Select>
            </Field>
            <Field label="Known competitors" optional hint="Domains or names. Each is crawled and compared. Automatic discovery adds more when grounded search is available.">
              <TagInput value={f.competitors} onChange={(v) => set("competitors", v)} placeholder="competitor.com" />
            </Field>
          </div>
        )}
        {step === 3 && (
          <div className="space-y-6">
            <div>
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-sm font-semibold">Modules</h3>
                <button
                  type="button"
                  className="text-xs text-accent hover:underline"
                  onClick={() => set("modules", f.modules.length === opts.data?.modules.length ? [] : opts.data?.modules ?? [])}
                >
                  {f.modules.length === opts.data?.modules.length ? "Clear all" : "Select all"}
                </button>
              </div>
              {errors.modules && <p className="mb-2 text-xs text-err">{errors.modules}</p>}
              <div className="grid gap-2 sm:grid-cols-2">
                {(opts.data?.modules ?? []).map((m) => (
                  <Checkbox
                    key={m}
                    checked={f.modules.includes(m)}
                    onChange={(v) => set("modules", v ? [...f.modules, m] : f.modules.filter((x) => x !== m))}
                    label={MODULE_LABELS[m]?.label ?? m}
                    description={MODULE_LABELS[m]?.hint}
                  />
                ))}
              </div>
            </div>
            <div>
              <h3 className="mb-2 text-sm font-semibold">Depth</h3>
              <div className="grid gap-2 sm:grid-cols-3">
                {Object.entries(opts.data?.depths ?? {}).map(([k, d]) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => set("depth", k)}
                    className={cn(
                      "rounded-lg border p-3 text-left transition",
                      f.depth === k ? "border-accent bg-accent-soft/50" : "border-border hover:bg-bg-subtle",
                    )}
                  >
                    <div className="text-[13px] font-semibold">{d.label}</div>
                    <div className="mt-0.5 text-[11.5px] text-muted">
                      Up to {d.pages} pages · {d.browser_pages} browser views
                    </div>
                    <div className="mt-1 text-[11.5px] text-subtle">{d.description}</div>
                  </button>
                ))}
              </div>
            </div>
            <Callout tone="info" title="Agents that will run">
              Orchestrator → Site Crawler & Browser → {agents.map((a) => AGENT_META[a]?.name).join(", ")} → Growth Strategist. You can watch
              them live, including the browser session.
            </Callout>
          </div>
        )}
        <div className="mt-8 flex items-center justify-between border-t border-border pt-5">
          <Button variant="ghost" onClick={() => (step === 0 ? router.back() : setStep(step - 1))}>
            <ArrowLeft className="size-4" /> {step === 0 ? "Cancel" : "Back"}
          </Button>
          {step < STEPS.length - 1 ? (
            <Button variant="primary" onClick={() => validate(step) && setStep(step + 1)}>
              Continue <ArrowRight className="size-4" />
            </Button>
          ) : (
            <Button variant="accent" loading={create.isPending} onClick={() => {
                if (!validate(0)) return setStep(0);
                if (validate(3)) create.mutate();
              }}>
              <Radar className="size-4" /> Start investigation
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}
