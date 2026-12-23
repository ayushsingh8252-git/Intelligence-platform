"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { AlertTriangle, ArrowUpRight, Bug, Globe, MessageSquare, Radio, Sparkles, Wrench } from "lucide-react";
import { api } from "@/lib/api";
import { AGENT_META, AGENT_STATUS, INV_STATUS, cn, isTerminal } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import { useInvestigationEvents, type StreamState } from "@/lib/stream";
import { toFeed, type FeedItem } from "@/lib/studio";
import type { InvEvent, InvestigationDetail } from "@/lib/types";

const KIND_ICON: Record<FeedItem["kind"], React.ComponentType<{ className?: string }>> = {
  message: MessageSquare,
  tool: Wrench,
  finding: Bug,
  warning: AlertTriangle,
  status: Sparkles,
  browser: Globe,
  crawl: Globe,
  system: Radio,
  error: AlertTriangle,
};

const TONE_DOT: Record<string, string> = {
  accent: "bg-accent",
  ok: "bg-ok",
  warn: "bg-warn",
  err: "bg-err",
  neutral: "bg-border-strong",
  info: "bg-border-strong",
};

const INV_STATUS_EVENTS = ["investigation.status_changed", "investigation.completed", "investigation.failed", "investigation.cancelled"];

/** Latest status per agent from the event stream (fresher than the polled detail). */
function liveAgentStatus(events: InvEvent[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const e of events) {
    if (!e.agent) continue;
    if (e.type === "agent.status_changed" && e.payload?.status) out[e.agent] = String(e.payload.status);
    else if (e.type === "agent.completed") out[e.agent] = "completed";
    else if (e.type === "agent.failed") out[e.agent] = "failed";
    else if (e.type === "agent.retrying") out[e.agent] = "retrying";
  }
  return out;
}

function StreamDot({ state }: { state: StreamState }) {
  const label = { connecting: "Connecting", live: "Live", reconnecting: "Reconnecting", closed: "Replay", error: "Offline" }[state];
  return (
    <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-muted">
      <span className="relative flex size-2">
        {state === "live" && <span className="absolute inline-flex size-full animate-ping rounded-full bg-ok opacity-60" />}
        <span
          className={cn(
            "relative inline-flex size-2 rounded-full",
            state === "live" ? "bg-ok" : state === "error" ? "bg-err" : state === "closed" ? "bg-border-strong" : "bg-warn",
          )}
        />
      </span>
      {label}
    </span>
  );
}

function Events({ id, detail, onStream }: { id: string; detail: InvestigationDetail; onStream?: (s: StreamState) => void }) {
  const active = !isTerminal(detail.investigation.status);
  const { events, state } = useInvestigationEvents(id, active);
  const reduce = useReducedMotion();
  React.useEffect(() => onStream?.(state), [state, onStream]);

  const feed = React.useMemo(() => toFeed(events).slice(-7), [events]);
  const live = React.useMemo(() => liveAgentStatus(events), [events]);
  const findings = React.useMemo(() => events.filter((e) => e.type === "agent.finding_created").length, [events]);
  const tools = React.useMemo(() => events.filter((e) => e.type === "agent.tool_completed").length, [events]);
  const statusEvent = React.useMemo(
    () => [...events].reverse().find((e) => INV_STATUS_EVENTS.includes(e.type)),
    [events],
  );
  // terminal states from the polled record win; otherwise the newest streamed status is fresher
  const streamed = statusEvent
    ? String(statusEvent.payload?.status ?? (statusEvent.type === "investigation.status_changed" ? "" : statusEvent.type.split(".")[1]))
    : "";
  const terminal = isTerminal(detail.investigation.status);
  const invStatus = terminal || !streamed ? detail.investigation.status : streamed;
  const phase = terminal
    ? null
    : ((statusEvent?.payload?.detail as string | undefined) ?? detail.investigation.phase_detail);
  const agents = detail.agents.map((a) => ({ key: a.agent_key, status: live[a.agent_key] ?? a.status }));
  const running = agents.filter((a) => (AGENT_STATUS[a.status]?.tone ?? "neutral") === "accent").length;
  const done = agents.filter((a) => a.status === "completed").length;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-[13px] font-semibold text-fg">{detail.investigation.business_name}</div>
          <div className="truncate text-[11.5px] text-muted">
            {INV_STATUS[invStatus]?.label ?? invStatus}
            {phase ? ` · ${phase}` : ""}
          </div>
        </div>
        <StreamDot state={state} />
      </div>

      {agents.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center justify-between text-[11px] text-subtle">
            <span>
              Agents · {running} working · {done}/{agents.length} done
            </span>
            <span>
              {tools} tool calls · {findings} findings
            </span>
          </div>
          <div className="flex flex-wrap gap-1">
            {agents.map((a) => {
              const tone = AGENT_STATUS[a.status]?.tone ?? "neutral";
              return (
                <span
                  key={a.key}
                  title={`${AGENT_META[a.key]?.name ?? a.key}: ${AGENT_STATUS[a.status]?.label ?? a.status}`}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10.5px]",
                    tone === "accent" ? "border-accent/40 bg-accent-soft text-accent-soft-fg" : "border-border bg-surface text-muted",
                  )}
                >
                  <span className={cn("size-1.5 rounded-full", TONE_DOT[tone], tone === "accent" && "animate-pulse")} />
                  {AGENT_META[a.key]?.short ?? a.key.slice(0, 3).toUpperCase()}
                </span>
              );
            })}
          </div>
        </div>
      )}

      <ol className="space-y-1" aria-label="Latest agent activity">
        {feed.length === 0 && (
          <li className="rounded-md border border-dashed border-border px-2.5 py-2 text-[12px] text-subtle">
            {state === "error" ? "Could not load events." : "Waiting for the first agent event…"}
          </li>
        )}
        <AnimatePresence initial={false}>
          {feed.map((f) => {
            const Icon = KIND_ICON[f.kind] ?? Sparkles;
            return (
              <motion.li
                key={f.seq}
                layout={!reduce}
                initial={reduce ? false : { opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={reduce ? undefined : { opacity: 0 }}
                transition={{ duration: 0.22 }}
                className="flex items-start gap-2 rounded-md px-1.5 py-1 text-[12px] hover:bg-bg-subtle"
              >
                <Icon
                  className={cn(
                    "mt-0.5 size-3.5 shrink-0",
                    f.kind === "error" ? "text-err" : f.kind === "warning" ? "text-warn" : f.kind === "finding" ? "text-accent" : "text-subtle",
                  )}
                />
                <span className="w-8 shrink-0 font-mono text-[10.5px] leading-[18px] text-subtle">
                  {AGENT_META[f.agent]?.short ?? f.agent.slice(0, 3).toUpperCase()}
                </span>
                <span className="min-w-0 flex-1 truncate text-fg/90" title={f.title}>
                  {f.title}
                </span>
              </motion.li>
            );
          })}
        </AnimatePresence>
      </ol>
    </div>
  );
}

/** Compact real-time view of one investigation: status, every agent's state, and the newest events. */
export function LiveFeed({ id, onStream }: { id: string; onStream?: (s: StreamState) => void }) {
  const key = useWsKey("assistant-investigation", id);
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<InvestigationDetail>(`/investigations/${id}`),
    refetchInterval: (query) => (isTerminal(query.state.data?.investigation.status) ? false : 5000),
  });
  return (
    <section className="rounded-xl border border-border bg-surface p-3 shadow-card" aria-label="Live investigation">
      {q.isLoading ? (
        <div className="space-y-2">
          <div className="h-4 w-1/2 animate-pulse rounded bg-bg-muted" />
          <div className="h-3 w-3/4 animate-pulse rounded bg-bg-muted" />
        </div>
      ) : q.error || !q.data ? (
        <p className="text-[12px] text-muted">This investigation could not be loaded.</p>
      ) : (
        <Events id={id} detail={q.data} onStream={onStream} />
      )}
      <Link
        href={`/investigations/${id}?tab=studio`}
        className="mt-3 inline-flex items-center gap-1 text-[12px] font-medium text-accent hover:underline"
      >
        Open live studio <ArrowUpRight className="size-3.5" />
      </Link>
    </section>
  );
}
