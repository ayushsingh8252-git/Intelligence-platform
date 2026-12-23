"use client";

import * as React from "react";
import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  Position,
  MarkerType,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { AlertTriangle, Check, Loader2, Wrench, X } from "lucide-react";
import { AGENT_META, AGENT_STATUS, cn } from "@/lib/format";
import type { AgentLive, EdgeActivity } from "@/lib/studio";

const POS: Record<string, { x: number; y: number }> = {
  orchestrator: { x: 510, y: 0 },
  crawler: { x: 510, y: 140 },
  technical: { x: 127, y: 300 },
  content: { x: 382, y: 300 },
  serp: { x: 637, y: 300 },
  conversion: { x: 892, y: 300 },
  geo: { x: 0, y: 470 },
  aeo: { x: 255, y: 470 },
  competitor: { x: 510, y: 470 },
  local: { x: 765, y: 470 },
  automation: { x: 1020, y: 470 },
  keywords: { x: 637, y: 640 },
  strategist: { x: 510, y: 800 },
};

const DEPS: [string, string][] = [
  ["orchestrator", "crawler"],
  ["crawler", "technical"],
  ["crawler", "content"],
  ["crawler", "serp"],
  ["crawler", "conversion"],
  ["content", "serp"],
  ["technical", "geo"],
  ["content", "aeo"],
  ["serp", "aeo"],
  ["content", "competitor"],
  ["serp", "competitor"],
  ["serp", "local"],
  ["serp", "keywords"],
  ["content", "keywords"],
  ["conversion", "automation"],
  ["content", "automation"],
];

type AgentNodeData = { agent: AgentLive; selected: boolean; live: boolean; onSelect: (k: string) => void };

const ACTIVE = new Set(["working", "planning", "communicating", "validating", "retrying"]);

function AgentNode({ data }: NodeProps<Node<AgentNodeData>>) {
  const { agent, selected, live } = data;
  const meta = AGENT_META[agent.key] ?? { name: agent.key, short: agent.key.slice(0, 3).toUpperCase(), role: "" };
  const st = AGENT_STATUS[agent.status] ?? { label: agent.status, tone: "neutral" };
  const active = live && ACTIVE.has(agent.status);
  const done = agent.status === "completed";
  const failed = agent.status === "failed";
  const waiting = agent.status === "waiting_for_dependency";
  return (
    <button
      type="button"
      onClick={() => data.onSelect(agent.key)}
      className={cn(
        "w-[210px] rounded-xl border bg-surface-raised p-2.5 text-left shadow-card transition",
        selected ? "border-fg ring-2 ring-fg/10" : "border-border hover:border-border-strong",
        active && "pulse-ring border-accent",
        agent.status === "idle" && "opacity-70",
      )}
    >
      <Handle type="target" position={Position.Top} className="!size-1.5 !border-0 !bg-border-strong" />
      <div className="flex items-center gap-2">
        <span
          className={cn(
            "grid size-7 shrink-0 place-items-center rounded-lg font-mono text-[10px] font-bold",
            done ? "bg-ok-bg text-ok" : failed ? "bg-err-bg text-err" : active ? "bg-accent text-accent-fg" : "bg-bg-muted text-muted",
          )}
        >
          {meta.short}
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[12.5px] font-semibold text-fg">{meta.name}</div>
          <div className="flex items-center gap-1 text-[11px] text-muted">
            {active ? (
              <Loader2 className="size-3 animate-spin text-accent" />
            ) : done ? (
              <Check className="size-3 text-ok" />
            ) : failed ? (
              <X className="size-3 text-err" />
            ) : waiting ? (
              <span className="size-1.5 rounded-full bg-warn" />
            ) : (
              <span className="size-1.5 rounded-full bg-border-strong" />
            )}
            {st.label}
            {agent.attempts > 1 && <span className="text-subtle">· attempt {agent.attempts}</span>}
          </div>
        </div>
        {agent.findings > 0 && (
          <span className="tabular rounded-md bg-bg-muted px-1.5 py-0.5 text-[10.5px] font-medium text-muted" title="Findings">
            {agent.findings}
          </span>
        )}
      </div>
      {(agent.tool || agent.task) && !done && (
        <div className="mt-2 line-clamp-2 border-t border-border pt-1.5 text-[11px] leading-snug text-muted">
          {agent.tool ? (
            <span className="inline-flex items-start gap-1">
              <Wrench className="mt-[1px] size-3 shrink-0 text-subtle" />
              <span className="font-mono text-[10.5px]">{agent.tool}</span>
            </span>
          ) : (
            agent.task
          )}
        </div>
      )}
      {done && agent.summary && (
        <div className="mt-2 line-clamp-2 border-t border-border pt-1.5 text-[11px] leading-snug text-muted">{agent.summary}</div>
      )}
      {agent.warnings.length > 0 && (
        <div className="mt-1.5 flex items-center gap-1 text-[10.5px] text-warn" title={agent.warnings.join("\n")}>
          <AlertTriangle className="size-3" /> {agent.warnings.length} data limitation{agent.warnings.length > 1 ? "s" : ""}
        </div>
      )}
      <Handle type="source" position={Position.Bottom} className="!size-1.5 !border-0 !bg-border-strong" />
    </button>
  );
}

const nodeTypes = { agent: AgentNode };

export function AgentGraph({
  agents,
  edgesActivity,
  selected,
  onSelect,
  live,
}: {
  agents: Record<string, AgentLive>;
  edgesActivity: EdgeActivity[];
  selected: string | null;
  onSelect: (k: string | null) => void;
  live: boolean;
}) {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    if (!live) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);

  const keys = Object.keys(agents).filter((k) => POS[k]);
  const keyStr = keys.join(",");

  const nodes: Node<AgentNodeData>[] = keys.map((k) => ({
    id: k,
    type: "agent",
    position: POS[k],
    data: { agent: agents[k], selected: selected === k, live, onSelect: (x) => onSelect(selected === x ? null : x) },
    draggable: false,
  }));

  const edges: Edge[] = React.useMemo(() => {
    const has = (k: string) => keys.includes(k);
    const recent = new Map<string, EdgeActivity>();
    for (const e of edgesActivity) {
      if (!live || now - e.at > 7000) continue;
      recent.set(`${e.from}->${e.to}`, e);
      recent.set(`${e.to}->${e.from}`, e);
    }
    const list: Edge[] = [];
    const add = (from: string, to: string, dashed = false) => {
      if (!has(from) || !has(to)) return;
      const act = recent.get(`${from}->${to}`);
      const toDone = agents[to]?.status === "completed";
      list.push({
        id: `${from}-${to}`,
        source: from,
        target: to,
        className: act ? "edge-active" : undefined,
        label: act ? act.kind : undefined,
        labelStyle: { fontSize: 10, fill: "var(--fg-muted)" },
        labelBgStyle: { fill: "var(--surface)" },
        style: {
          stroke: act ? "var(--accent)" : toDone ? "var(--fg-subtle)" : "var(--border-strong)",
          strokeWidth: act ? 2 : 1.25,
          strokeDasharray: dashed && !act ? "4 4" : undefined,
        },
        markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14, color: act ? "var(--accent)" : "var(--border-strong)" },
      });
    };
    for (const [a, b] of DEPS) add(a, b);
    for (const k of keys) if (!["orchestrator", "crawler", "strategist"].includes(k)) add(k, "strategist", true);
    if (!keys.some((k) => !["orchestrator", "crawler", "strategist"].includes(k))) add("crawler", "strategist", true);
    return list;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [edgesActivity, now, live, keyStr, agents]);

  return (
    <div className="h-full w-full">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.12 }}
        minZoom={0.3}
        maxZoom={1.6}
        proOptions={{ hideAttribution: true }}
        nodesConnectable={false}
        nodesDraggable={false}
        onPaneClick={() => onSelect(null)}
      >
        <Background gap={18} size={1} color="var(--border)" />
        <Controls showInteractive={false} position="bottom-left" />
      </ReactFlow>
    </div>
  );
}
