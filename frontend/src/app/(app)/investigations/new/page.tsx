"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Bot, FileText, MonitorPlay, Radar, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { useQueryParams } from "@/lib/hooks";
import { useSession, useWsKey } from "@/lib/session";
import type { Client } from "@/lib/types";
import { EmptyState, stagger } from "@/components/ui";
import { QuickStart, type QuickStartOptions } from "@/components/quick-start";

const WHAT_HAPPENS = [
  { icon: MonitorPlay, t: "Crawl and a recorded browser", d: "Pages, sitemap, robots and a live Chromium session you can watch." },
  { icon: Bot, t: "Specialist agents", d: "Technical, content, answer engines, AI search, local, competitors and conversion." },
  { icon: ShieldCheck, t: "Checked evidence", d: "Every finding is labelled as a verified check, provider data or AI interpretation." },
  { icon: FileText, t: "Ready to deliver", d: "Roadmap, white-label report and a proposal built from the findings." },
];

export default function NewInvestigationPage() {
  const params = useQueryParams();
  const { canRun } = useSession();
  const clientId = params?.get("client") ?? "";
  const clients = useQuery({
    queryKey: useWsKey("clients", ""),
    queryFn: () => api<Client[]>("/clients"),
    enabled: !!clientId,
  });
  const client = clientId ? clients.data?.find((c) => c.id === clientId) : undefined;
  const initialUrl = params?.get("url") ?? client?.website ?? "";
  const initialOptions = React.useMemo<Partial<QuickStartOptions> | undefined>(
    () => (client ? { client_id: client.id, city: client.city ?? "", country: client.country ?? "" } : undefined),
    [client],
  );

  if (!canRun)
    return (
      <EmptyState
        icon={Radar}
        title="You can't start investigations"
        description="Ask a workspace owner to grant you permission to run investigations."
      />
    );

  // Wait for the query string before mounting, so a deep link (?url=…&go=1) starts exactly once with the right URL.
  if (params === null || (clientId && clients.isLoading)) return <div className="min-h-[60vh]" />;

  return (
    <div className="mx-auto flex min-h-[calc(100dvh-10rem)] max-w-2xl flex-col justify-center pb-10 pt-4 sm:pt-10">
      <div className="text-center">
        <div className="enter mx-auto mb-5 grid size-11 place-items-center rounded-2xl border border-border bg-surface shadow-card">
          <Radar className="size-5 text-fg" />
        </div>
        <h1 className="enter font-display text-[32px] leading-[1.05] sm:text-[44px]" style={stagger(1)}>
          What should we investigate?
        </h1>
        <p className="enter mx-auto mt-3 max-w-md text-[15px] text-muted" style={stagger(2)}>
          {client ? (
            <>
              New investigation for <span className="font-medium text-fg">{client.name}</span>.
            </>
          ) : (
            "Paste a website. The agents take it from there."
          )}
        </p>
      </div>
      <div className="enter mt-8 sm:mt-10" style={stagger(3)}>
        <QuickStart autoFocus initialUrl={initialUrl} initialOptions={initialOptions} autoStart={params.get("go") === "1" && !!params.get("url")} />
      </div>
      <ul className="mt-12 grid gap-px overflow-hidden rounded-xl border border-border bg-border sm:grid-cols-2">
        {WHAT_HAPPENS.map((w, i) => (
          <li key={w.t} className="enter flex gap-3 bg-surface p-4" style={stagger(i + 4)}>
            <w.icon className="mt-0.5 size-4 shrink-0 text-subtle" />
            <div className="min-w-0">
              <div className="text-[13px] font-medium text-fg">{w.t}</div>
              <div className="mt-0.5 text-[12.5px] leading-snug text-muted">{w.d}</div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
