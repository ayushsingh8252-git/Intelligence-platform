import type { AgentRunRow, InvEvent } from "@/lib/types";

export interface AgentLive {
  key: string;
  status: string;
  task: string | null;
  tool: string | null;
  toolsDone: number;
  findings: number;
  warnings: string[];
  lastAt: string | null;
  summary: string | null;
  error: string | null;
  attempts: number;
}

export interface EdgeActivity {
  from: string;
  to: string;
  kind: string;
  seq: number;
  at: number; // ms epoch
}

export const FLOW_ORDER = [
  "orchestrator",
  "crawler",
  "technical",
  "content",
  "serp",
  "local",
  "conversion",
  "geo",
  "aeo",
  "competitor",
  "keywords",
  "automation",
  "strategist",
];

const blank = (key: string): AgentLive => ({
  key,
  status: "idle",
  task: null,
  tool: null,
  toolsDone: 0,
  findings: 0,
  warnings: [],
  lastAt: null,
  summary: null,
  error: null,
  attempts: 0,
});

export interface StudioState {
  agents: Record<string, AgentLive>;
  edges: EdgeActivity[];
  phase: { status: string; detail: string } | null;
  pagesFetched: number;
  findingsBySeverity: Record<string, number>;
  browser: { url: string | null; title: string | null; step: string | null; screenshots: number };
  validation: Record<string, number> | null;
}

export function deriveStudio(events: InvEvent[], runs: AgentRunRow[], planAgents: string[]): StudioState {
  const agents: Record<string, AgentLive> = {};
  const keys = ["orchestrator", ...planAgents.filter((a) => a !== "orchestrator")];
  for (const k of keys) agents[k] = blank(k);
  // seed from durable agent_runs (covers runs whose events were trimmed or produced before this page opened)
  for (const r of runs) {
    const a = (agents[r.agent_key] ??= blank(r.agent_key));
    a.status = r.status;
    a.task = r.current_task;
    a.findings = r.findings_count;
    a.warnings = r.warnings ?? [];
    a.summary = r.summary ?? null;
    a.error = r.error;
    a.attempts = r.attempts;
  }
  const edges: EdgeActivity[] = [];
  let phase: StudioState["phase"] = null;
  let pagesFetched = 0;
  const sev: Record<string, number> = {};
  const browser: StudioState["browser"] = { url: null, title: null, step: null, screenshots: 0 };
  let validation: StudioState["validation"] = null;
  const hasRuns = runs.length > 0;

  for (const e of events) {
    const k = e.agent ?? "orchestrator";
    const a = (agents[k] ??= blank(k));
    const p = e.payload || {};
    a.lastAt = e.created_at;
    switch (e.type) {
      case "agent.status_changed":
        if (!hasRuns || !["completed", "failed"].includes(a.status) || p.status === "retrying") {
          a.status = p.status;
        }
        if (p.task) a.task = p.task;
        break;
      case "agent.assigned":
        if (!hasRuns) a.status = "assigned";
        a.task = p.task ?? a.task;
        edges.push({ from: p.by ?? "orchestrator", to: k, kind: "delegation", seq: e.seq, at: ts(e) });
        break;
      case "agent.tool_started":
        a.tool = p.tool + (p.detail ? ` · ${p.detail}` : "");
        break;
      case "agent.tool_completed":
        a.tool = null;
        a.toolsDone += 1;
        break;
      case "agent.finding_created":
        if (!hasRuns) a.findings += 1;
        sev[p.severity] = (sev[p.severity] ?? 0) + 1;
        break;
      case "agent.warning":
        if (!a.warnings.includes(p.text)) a.warnings = [...a.warnings, p.text];
        break;
      case "agent.completed":
        a.status = "completed";
        a.summary = p.summary ?? a.summary;
        a.tool = null;
        break;
      case "agent.failed":
        a.status = "failed";
        a.error = p.error ?? a.error;
        a.tool = null;
        break;
      case "agent.retrying":
        a.status = "retrying";
        break;
      case "agent.restored":
        a.status = "completed";
        break;
      case "agent.message_sent": {
        const to = p.to as string;
        if (to && to !== "all") edges.push({ from: k, to, kind: p.kind ?? "update", seq: e.seq, at: ts(e) });
        if (to === "all") for (const t of keys) if (t !== k) edges.push({ from: k, to: t, kind: p.kind ?? "broadcast", seq: e.seq, at: ts(e) });
        break;
      }
      case "agent.validation_completed":
        validation = p as Record<string, number>;
        break;
      case "investigation.status_changed":
        phase = { status: p.status, detail: p.detail };
        break;
      case "crawler.page_fetched":
        pagesFetched += 1;
        break;
      case "browser.navigation_started":
        browser.url = p.url;
        browser.step = p.step;
        break;
      case "browser.navigation_completed":
        browser.url = p.url;
        browser.title = p.title;
        break;
      case "browser.screenshot_created":
        browser.screenshots += 1;
        break;
    }
  }
  return { agents, edges, phase, pagesFetched, findingsBySeverity: sev, browser, validation };
}

function ts(e: InvEvent) {
  return e.created_at ? new Date(e.created_at).getTime() : Date.now();
}

export interface FeedItem {
  seq: number;
  at: string | null;
  agent: string;
  to?: string;
  kind: "message" | "tool" | "finding" | "warning" | "status" | "browser" | "crawl" | "system" | "error";
  title: string;
  detail?: string;
  severity?: string;
  ok?: boolean;
  refs?: string[];
  data?: Record<string, unknown>;
}

export function toFeed(events: InvEvent[]): FeedItem[] {
  const out: FeedItem[] = [];
  for (const e of events) {
    const p = e.payload || {};
    const agent = e.agent ?? "orchestrator";
    const base = { seq: e.seq, at: e.created_at, agent };
    switch (e.type) {
      case "agent.message_sent":
        out.push({ ...base, kind: "message", to: p.to, title: p.text ?? "", detail: p.kind, refs: p.refs, data: p.data });
        break;
      case "agent.status_changed":
        if (p.task) out.push({ ...base, kind: "status", title: p.task, detail: p.status });
        break;
      case "agent.assigned":
        out.push({ ...base, kind: "status", title: p.task, detail: "assigned" });
        break;
      case "agent.tool_completed":
        out.push({
          ...base,
          kind: "tool",
          title: `${p.tool}${p.summary ? ` — ${p.summary}` : ""}`,
          ok: p.ok !== false,
          detail: p.elapsed_ms != null ? `${(p.elapsed_ms / 1000).toFixed(1)}s` : undefined,
        });
        break;
      case "agent.finding_created":
        out.push({ ...base, kind: "finding", title: p.title, severity: p.severity, detail: p.evidence_type, refs: [p.finding_id] });
        break;
      case "agent.warning":
        out.push({ ...base, kind: "warning", title: p.text });
        break;
      case "agent.failed":
        out.push({ ...base, kind: "error", title: p.error ?? "Agent failed" });
        break;
      case "agent.retrying":
        out.push({ ...base, kind: "warning", title: `Retrying (attempt ${p.attempt ?? "?"})${p.reason ? `: ${p.reason}` : ""}` });
        break;
      case "agent.completed":
        out.push({ ...base, kind: "status", title: p.summary ?? "Completed", detail: "completed" });
        break;
      case "agent.validation_completed":
        out.push({
          ...base,
          kind: "system",
          title: `Validation: ${p.verified ?? 0} quotes verified, ${p.dismissed ?? 0} dismissed, ${p.downgraded ?? 0} downgraded, ${p.merged ?? 0} merged`,
        });
        break;
      case "browser.navigation_completed":
        out.push({ ...base, kind: "browser", title: `Opened ${p.title || p.url}`, detail: p.url });
        break;
      case "browser.screenshot_created":
        out.push({ ...base, kind: "browser", title: `Screenshot: ${p.step}`, detail: p.url, refs: [p.artifact_id] });
        break;
      case "browser.inspecting":
        out.push({ ...base, kind: "browser", title: `Highlighting ${p.elements} ${p.target}`, detail: p.url });
        break;
      case "browser.navigation_failed":
        out.push({ ...base, kind: "error", title: `Navigation failed: ${p.error ?? p.url}` });
        break;
      case "browser.recording_saved":
        out.push({ ...base, kind: "browser", title: "Session recording saved", refs: [p.artifact_id] });
        break;
      case "crawler.fetch_failed":
        out.push({ ...base, kind: "error", title: `Fetch failed: ${p.url}`, detail: p.error });
        break;
      case "investigation.status_changed":
        out.push({ ...base, kind: "system", title: p.detail ?? p.status });
        break;
      case "investigation.completed":
      case "investigation.failed":
      case "investigation.cancelled":
        out.push({ ...base, kind: e.type === "investigation.failed" ? "error" : "system", title: `Investigation ${p.status ?? e.type.split(".")[1]}` });
        break;
      case "report.completed":
        out.push({ ...base, kind: "system", title: `White-label report generated (${p.pages} pages)` });
        break;
    }
  }
  return out;
}
