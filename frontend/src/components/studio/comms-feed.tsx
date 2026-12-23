"use client";

import * as React from "react";
import {
  AlertTriangle,
  ArrowRight,
  CircleDot,
  Globe,
  Lightbulb,
  MessageSquare,
  ShieldCheck,
  Wrench,
  XCircle,
  Filter,
} from "lucide-react";
import { AGENT_META, cn, time } from "@/lib/format";
import type { FeedItem } from "@/lib/studio";
import { SeverityBadge, Segmented } from "@/components/ui";

const KIND_ICON: Record<FeedItem["kind"], React.ComponentType<{ className?: string }>> = {
  message: MessageSquare,
  tool: Wrench,
  finding: Lightbulb,
  warning: AlertTriangle,
  status: CircleDot,
  browser: Globe,
  crawl: Globe,
  system: ShieldCheck,
  error: XCircle,
};

type FeedFilter = "all" | "messages" | "findings" | "tools" | "browser";

function short(k?: string) {
  if (!k) return "";
  if (k === "all") return "ALL";
  return AGENT_META[k]?.short ?? k.slice(0, 3).toUpperCase();
}

export function CommsFeed({
  items,
  agentFilter,
  onClearAgent,
  onFinding,
  onArtifact,
  live,
}: {
  items: FeedItem[];
  agentFilter: string | null;
  onClearAgent: () => void;
  onFinding?: (id: string) => void;
  onArtifact?: (id: string) => void;
  live: boolean;
}) {
  const [filter, setFilter] = React.useState<FeedFilter>("all");
  const [follow, setFollow] = React.useState(true);
  const ref = React.useRef<HTMLDivElement>(null);

  const shown = React.useMemo(() => {
    let xs = items;
    if (agentFilter) xs = xs.filter((i) => i.agent === agentFilter || i.to === agentFilter);
    if (filter === "messages") xs = xs.filter((i) => i.kind === "message" || i.kind === "system");
    if (filter === "findings") xs = xs.filter((i) => i.kind === "finding" || i.kind === "warning" || i.kind === "error");
    if (filter === "tools") xs = xs.filter((i) => i.kind === "tool");
    if (filter === "browser") xs = xs.filter((i) => i.kind === "browser");
    return xs.slice(-600);
  }, [items, agentFilter, filter]);

  React.useEffect(() => {
    if (follow && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [shown.length, follow]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2">
        <div className="flex items-center gap-2 text-[13px] font-semibold">
          Agent communications
          <span className="tabular text-xs font-normal text-subtle">{shown.length}</span>
          {agentFilter && (
            <button
              onClick={onClearAgent}
              className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-accent-soft-fg"
            >
              <Filter className="size-3" /> {AGENT_META[agentFilter]?.name ?? agentFilter} ×
            </button>
          )}
        </div>
        <Segmented<FeedFilter>
          size="xs"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: "All" },
            { value: "messages", label: "Messages" },
            { value: "findings", label: "Findings" },
            { value: "tools", label: "Tools" },
            { value: "browser", label: "Browser" },
          ]}
        />
      </div>
      <div
        ref={ref}
        onScroll={(e) => {
          const el = e.currentTarget;
          setFollow(el.scrollHeight - el.scrollTop - el.clientHeight < 40);
        }}
        className="min-h-0 flex-1 overflow-y-auto px-3 py-2"
        aria-live={live ? "polite" : undefined}
      >
        {shown.length === 0 && (
          <div className="py-10 text-center text-xs text-subtle">{live ? "Waiting for agent activity…" : "No activity recorded."}</div>
        )}
        <ol className="space-y-1">
          {shown.map((it) => {
            const Icon = KIND_ICON[it.kind];
            return (
              <li key={`${it.seq}-${it.kind}`} className="group flex gap-2 rounded-lg px-1.5 py-1.5 hover:bg-bg-subtle">
                <Icon
                  className={cn(
                    "mt-0.5 size-3.5 shrink-0",
                    it.kind === "error"
                      ? "text-err"
                      : it.kind === "warning"
                        ? "text-warn"
                        : it.kind === "finding"
                          ? "text-accent"
                          : it.kind === "message"
                            ? "text-[var(--c1)]"
                            : "text-subtle",
                  )}
                />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1 text-[11px] text-subtle">
                    <span className="rounded bg-bg-muted px-1 font-mono font-semibold text-muted">{short(it.agent)}</span>
                    {it.to && (
                      <>
                        <ArrowRight className="size-3" />
                        <span className="rounded bg-bg-muted px-1 font-mono font-semibold text-muted">{short(it.to)}</span>
                      </>
                    )}
                    {it.kind === "message" && it.detail && <span className="italic">{it.detail}</span>}
                    {it.kind === "tool" && (
                      <span className={it.ok ? "text-ok" : "text-err"}>{it.ok ? "ok" : "failed"}</span>
                    )}
                    <span className="ml-auto tabular">{time(it.at)}</span>
                  </div>
                  <div className="mt-0.5 text-[12.5px] leading-snug text-fg">
                    {it.kind === "finding" && it.severity && <SeverityBadge severity={it.severity} className="mr-1.5 align-middle" />}
                    {it.kind === "finding" && it.refs?.[0] && onFinding ? (
                      <button className="text-left hover:underline" onClick={() => onFinding(it.refs![0])}>
                        {it.title}
                      </button>
                    ) : it.kind === "browser" && it.refs?.[0] && onArtifact ? (
                      <button className="text-left hover:underline" onClick={() => onArtifact(it.refs![0])}>
                        {it.title}
                      </button>
                    ) : (
                      <span className={cn(it.kind === "tool" && "font-mono text-[11.5px] text-muted")}>{it.title}</span>
                    )}
                    {it.kind === "tool" && it.detail && <span className="ml-1 text-[11px] text-subtle">({it.detail})</span>}
                  </div>
                  {it.kind === "message" && it.refs && it.refs.length > 0 && (
                    <div className="mt-0.5 text-[11px] text-subtle">references {it.refs.length} finding{it.refs.length > 1 ? "s" : ""}</div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      </div>
      {!follow && (
        <button
          onClick={() => {
            setFollow(true);
            if (ref.current) ref.current.scrollTop = ref.current.scrollHeight;
          }}
          className="border-t border-border py-1.5 text-center text-[11px] font-medium text-accent hover:bg-bg-subtle"
        >
          Jump to latest
        </button>
      )}
    </div>
  );
}
