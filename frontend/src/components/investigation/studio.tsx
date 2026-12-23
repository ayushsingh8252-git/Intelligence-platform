"use client";

import * as React from "react";
import { AlertTriangle, Clock, FileSearch, Lightbulb, Radio, Wrench } from "lucide-react";
import { AGENT_META, AGENT_STATUS, cn, duration } from "@/lib/format";
import { deriveStudio, toFeed } from "@/lib/studio";
import { useNow } from "@/lib/hooks";
import type { StreamState } from "@/lib/stream";
import type { Artifact, InvEvent, InvestigationDetail } from "@/lib/types";
import { AgentGraph } from "@/components/studio/agent-graph";
import { CommsFeed } from "@/components/studio/comms-feed";
import { BrowserPanel } from "@/components/studio/browser-panel";
import { Badge, Callout, KV, StatusBadge } from "@/components/ui";

export function StudioTab({
  detail,
  events,
  streamState,
  live,
  artifacts,
  onFinding,
  onArtifact,
}: {
  detail: InvestigationDetail;
  events: InvEvent[];
  streamState: StreamState;
  live: boolean;
  artifacts: Artifact[];
  onFinding: (id: string) => void;
  onArtifact: (id: string) => void;
}) {
  const inv = detail.investigation;
  const planAgents = inv.plan?.agents ?? detail.agents.map((a) => a.agent_key).filter((k) => k !== "orchestrator");
  const studio = React.useMemo(() => deriveStudio(events, detail.agents, planAgents), [events, detail.agents, planAgents]);
  const feed = React.useMemo(() => toFeed(events), [events]);
  const [selected, setSelected] = React.useState<string | null>(null);
  const now = useNow(live);
  const shots = artifacts.filter((a) => a.kind === "screenshot");
  const recording = artifacts.find((a) => a.kind === "recording") ?? detail.recording;
  const sel = selected ? studio.agents[selected] : null;
  const run = selected ? detail.agents.find((a) => a.agent_key === selected) : null;

  const counts = Object.values(studio.agents);
  const done = counts.filter((a) => a.status === "completed").length;
  const working = counts.filter((a) => ["working", "planning", "communicating", "validating", "retrying"].includes(a.status)).length;
  const waiting = counts.filter((a) => a.status === "waiting_for_dependency").length;
  const failed = counts.filter((a) => a.status === "failed").length;

  return (
    <div className="space-y-3">
      {/* status strip */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-border bg-surface px-4 py-2.5 text-[12.5px] shadow-card">
        <span className="flex items-center gap-1.5">
          {live ? (
            <>
              <Radio className={cn("size-3.5", streamState === "live" ? "text-err" : "text-subtle")} />
              <span className="font-medium">{streamState === "live" ? "Live" : streamState === "reconnecting" ? "Reconnecting…" : "Connecting…"}</span>
            </>
          ) : (
            <>
              <Clock className="size-3.5 text-subtle" />
              <span className="font-medium">Replay of recorded run</span>
            </>
          )}
        </span>
        <span className="text-muted">{studio.phase?.detail ?? inv.phase_detail ?? "Queued"}</span>
        <span className="ml-auto flex flex-wrap items-center gap-4 text-muted">
          <span>
            <b className="tabular text-fg">{done}</b>/{counts.length} agents done
          </span>
          {working > 0 && (
            <span>
              <b className="tabular text-fg">{working}</b> working
            </span>
          )}
          {waiting > 0 && (
            <span>
              <b className="tabular text-fg">{waiting}</b> waiting
            </span>
          )}
          {failed > 0 && (
            <span className="text-err">
              <b className="tabular">{failed}</b> failed
            </span>
          )}
          <span className="flex items-center gap-1">
            <FileSearch className="size-3.5" />
            <b className="tabular text-fg">{Math.max(studio.pagesFetched, inv.pages_crawled)}</b> pages
          </span>
          <span className="flex items-center gap-1">
            <Lightbulb className="size-3.5" />
            {/* while running, count findings as agents report them; once finished, the validated total (self-checks may withdraw some) */}
            <b className="tabular text-fg">
              {live ? Math.max(Object.values(studio.findingsBySeverity).reduce((a, b) => a + b, 0), inv.findings_count) : inv.findings_count}
            </b>{" "}
            findings
          </span>
          <span className="tabular text-subtle">{events.length} events</span>
        </span>
      </div>

      <div className="grid gap-3 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        {/* graph */}
        <div className="relative h-[620px] overflow-hidden rounded-xl border border-border bg-surface shadow-card">
          <div className="absolute left-3 top-2.5 z-10 text-[13px] font-semibold">Agent network</div>
          <div className="pointer-events-none absolute bottom-2.5 right-3 z-10 hidden text-[11px] text-subtle sm:block">Click an agent to inspect · edges light up as agents exchange data</div>
          <AgentGraph agents={studio.agents} edgesActivity={studio.edges} selected={selected} onSelect={setSelected} live={live} />
          {sel && (
            <div className="absolute bottom-3 right-3 z-10 w-[330px] rounded-xl border border-border bg-surface-raised p-3.5 shadow-pop">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-sm font-semibold">{AGENT_META[sel.key]?.name ?? sel.key}</div>
                  <div className="text-[11.5px] text-muted">{AGENT_META[sel.key]?.role}</div>
                </div>
                <StatusBadge kind="agent" status={sel.status} />
              </div>
              <div className="mt-2 divide-y divide-border">
                {sel.task && <KV k="Task" v={<span className="text-[12px]">{sel.task}</span>} />}
                {sel.tool && <KV k="Running" v={<span className="font-mono text-[11px]">{sel.tool}</span>} />}
                <KV k="Findings" v={sel.findings} />
                <KV k="Tools completed" v={sel.toolsDone} />
                {run?.attempts ? <KV k="Attempts" v={run.attempts} /> : null}
                {run?.started_at && (
                  <KV
                    k="Duration"
                    v={duration(
                      (run.completed_at ? new Date(run.completed_at).getTime() : now) - new Date(run.started_at).getTime(),
                    )}
                  />
                )}
                {run?.depends_on?.length ? <KV k="Depends on" v={run.depends_on.map((d) => AGENT_META[d]?.short ?? d).join(", ")} /> : null}
                {run?.tools_used?.length ? (
                  <KV k="Tools" v={<span className="font-mono text-[10.5px]">{run.tools_used.join(", ")}</span>} />
                ) : null}
              </div>
              {sel.summary && <p className="mt-2 text-[12px] text-fg">{sel.summary}</p>}
              {sel.warnings.map((w) => (
                <div key={w} className="mt-2 flex gap-1.5 text-[11.5px] text-warn">
                  <AlertTriangle className="mt-0.5 size-3 shrink-0" />
                  {w}
                </div>
              ))}
              {sel.error && (
                <Callout tone="err" className="mt-2">
                  {sel.error}
                </Callout>
              )}
              <div className="mt-2 text-[11px] text-subtle">The communications feed is filtered to this agent.</div>
            </div>
          )}
        </div>

        {/* right column: browser + comms */}
        <div className="grid h-[620px] grid-rows-[minmax(0,1fr)_minmax(0,1.15fr)] gap-3">
          <div className="overflow-hidden rounded-xl border border-border bg-surface shadow-card">
            <BrowserPanel
              investigationId={inv.id}
              live={live}
              recording={recording ?? null}
              lastScreenshot={shots[shots.length - 1] ?? null}
              currentStep={studio.browser.step}
              currentUrl={studio.browser.url}
            />
          </div>
          <div className="overflow-hidden rounded-xl border border-border bg-surface shadow-card">
            <CommsFeed
              items={feed}
              agentFilter={selected}
              onClearAgent={() => setSelected(null)}
              onFinding={onFinding}
              onArtifact={onArtifact}
              live={live}
            />
          </div>
        </div>
      </div>

      {/* agent roster */}
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6">
        {Object.values(studio.agents).map((a) => {
          const st = AGENT_STATUS[a.status];
          return (
            <button
              key={a.key}
              onClick={() => setSelected(a.key)}
              className={cn(
                "rounded-lg border bg-surface px-3 py-2 text-left shadow-card transition hover:border-border-strong",
                selected === a.key ? "border-fg" : "border-border",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-[12px] font-medium">{AGENT_META[a.key]?.name ?? a.key}</span>
                <span className="font-mono text-[10px] text-subtle">{AGENT_META[a.key]?.short}</span>
              </div>
              <div className="mt-1 flex items-center justify-between text-[11px] text-muted">
                <span>{st?.label ?? a.status}</span>
                <span className="flex items-center gap-2">
                  {a.toolsDone > 0 && (
                    <span className="inline-flex items-center gap-0.5">
                      <Wrench className="size-3" />
                      {a.toolsDone}
                    </span>
                  )}
                  {a.findings > 0 && (
                    <span className="inline-flex items-center gap-0.5">
                      <Lightbulb className="size-3" />
                      {a.findings}
                    </span>
                  )}
                  {a.warnings.length > 0 && <AlertTriangle className="size-3 text-warn" />}
                </span>
              </div>
            </button>
          );
        })}
      </div>
      {studio.validation && (
        <div className="flex flex-wrap gap-2 text-xs text-muted">
          <Badge tone="ok">{studio.validation.verified ?? 0} quotes verified</Badge>
          <Badge>{studio.validation.dismissed ?? 0} contradictions dismissed</Badge>
          <Badge>{studio.validation.downgraded ?? 0} downgraded</Badge>
          <Badge>{studio.validation.merged ?? 0} merged duplicates</Badge>
          <Badge>{studio.validation.followups ?? 0} verification fetches</Badge>
        </div>
      )}
    </div>
  );
}
