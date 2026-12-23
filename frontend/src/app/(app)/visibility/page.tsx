"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Plus, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import { Button, Callout, Card, EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/ui";
import { ProjectForm, type VisProject } from "@/components/visibility";
import { ProviderIcon } from "@/components/brand-icons";

export default function VisibilityPage() {
  const router = useRouter();
  const q = useQuery({ queryKey: useWsKey("vis-projects"), queryFn: () => api<VisProject[]>("/visibility/projects") });
  const [open, setOpen] = React.useState(false);
  const rows = q.data ?? [];
  return (
    <div>
      <PageHeader
        title="AI Visibility"
        description="Ask AI assistants the questions your clients' customers ask, and measure whether the brand is mentioned, where it is placed, and who gets cited instead."
        actions={
          <Button variant="primary" onClick={() => setOpen(true)}>
            <Plus className="size-4" /> Track a brand
          </Button>
        }
      />
      <Callout tone="info" className="mb-5" title="What is measured">
        Results come from real API calls to connected models: Gemini with Google Search grounding, Gemini without web access, and GPT-OSS via
        Groq. Consumer ChatGPT and Perplexity have no authorised measurement integration here and show as not connected. They are never
        simulated.
      </Callout>
      {q.isLoading ? (
        <LoadingBlock rows={4} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !rows.length ? (
        <Card>
          <EmptyState icon={Sparkles} title="No brands tracked yet" description="Create a project, approve prompts, and run a measurement." action={<Button onClick={() => setOpen(true)}>Track a brand</Button>} />
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {rows.map((p) => {
            const s = p.last_run?.summary;
            const rate = s?.responses ? Math.round(((s.brand_mentions ?? 0) / s.responses) * 100) : null;
            return (
              <Link key={p.id} href={`/visibility/${p.id}`} className="rounded-xl border border-border bg-surface p-4 shadow-card transition hover:border-border-strong">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="text-[15px] font-semibold">{p.brand_name}</div>
                    <div className="text-xs text-subtle">{[p.brand_domain, p.city].filter(Boolean).join(" · ")}</div>
                  </div>
                  <div className="text-right">
                    <div className="tabular font-display text-[28px]">{rate === null ? "—" : `${rate}%`}</div>
                    <div className="text-[11px] text-subtle">mention rate</div>
                  </div>
                </div>
                <div className="mt-4 flex items-center justify-between gap-3 text-[12px] text-muted">
                  <span className="flex min-w-0 items-center gap-2">
                    <span className="flex shrink-0 -space-x-1" aria-label="Measured on">
                      {p.providers.map((k) => (
                        <span key={k} className="grid size-5 place-items-center rounded-full border border-border bg-surface" title={k}>
                          <ProviderIcon provider={k} className="size-3" />
                        </span>
                      ))}
                    </span>
                    <span className="truncate">
                      {p.approved_prompts} approved prompts · {p.competitors.length} competitors
                    </span>
                  </span>
                  <span>{p.last_run ? `last run ${ago(p.last_run.created_at)}` : "never run"}</span>
                </div>
              </Link>
            );
          })}
        </div>
      )}
      <ProjectForm open={open} onClose={() => setOpen(false)} onSaved={(p) => router.push(`/visibility/${p.id}`)} />
    </div>
  );
}
