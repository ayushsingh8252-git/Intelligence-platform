"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQueryParams } from "@/lib/hooks";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  CalendarClock,
  Download,
  ExternalLink,
  FileText,
  GitCompare,
  MoreHorizontal,
  RefreshCw,
  Square,
  Trash2,
  Wallet,
} from "lucide-react";
import { api, downloadFile, errorMessage } from "@/lib/api";
import { ago, date, host, isTerminal } from "@/lib/format";
import { useSession, useWsKey } from "@/lib/session";
import { useInvestigationEvents } from "@/lib/stream";
import type { Artifact, InvestigationDetail } from "@/lib/types";
import {
  Badge,
  Button,
  Callout,
  Card,
  ErrorState,
  Field,
  LoadingBlock,
  Menu,
  MenuItem,
  Modal,
  Select,
  StatusBadge,
  Tabs,
  Input,
} from "@/components/ui";
import { StudioTab } from "@/components/investigation/studio";
import { OverviewTab } from "@/components/investigation/overview";
import { BrowserTab, CompetitorsTab, PagesTab, RoadmapBoard } from "@/components/investigation/tabs";
import { SearchIntelligenceTab } from "@/components/serp/search-intel-tab";
import { FindingDrawer, FindingFiltersBar, FindingsTable, emptyFilters, filtersToQuery, useFindings, type FindingFilters } from "@/components/findings";

type Tab = "studio" | "overview" | "findings" | "search" | "pages" | "browser" | "competitors" | "roadmap";

export default function InvestigationPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const search = useQueryParams();
  const qc = useQueryClient();
  const { isOwner, canRun } = useSession();
  const key = useWsKey("investigation", id);

  const detailQ = useQuery({
    queryKey: key,
    queryFn: () => api<InvestigationDetail>(`/investigations/${id}`),
    refetchInterval: (q) => (q.state.data && isTerminal(q.state.data.investigation.status) && q.state.data.report?.status !== "pending" ? false : 4000),
  });
  const inv = detailQ.data?.investigation;
  const live = !!inv && !isTerminal(inv.status);
  const { events, state } = useInvestigationEvents(id, live || !detailQ.data);

  const artifactsQ = useQuery({
    queryKey: useWsKey("artifacts", id),
    queryFn: () => api<Artifact[]>(`/investigations/${id}/artifacts`),
    refetchInterval: live ? 6000 : false,
    enabled: !!inv,
  });

  const [tab, setTab] = React.useState<Tab>("studio");
  const decided = React.useRef(false);
  React.useEffect(() => {
    if (!inv || !search || decided.current) return;
    decided.current = true;
    const t = search.get("tab") as Tab | null;
    setTab(t || (isTerminal(inv.status) ? "overview" : "studio"));
  }, [inv, search]);
  const wasLive = React.useRef(false);
  React.useEffect(() => {
    if (live) wasLive.current = true;
    if (inv && isTerminal(inv.status) && wasLive.current) {
      wasLive.current = false;
      qc.invalidateQueries({ predicate: (x) => x.queryKey.includes(id) || x.queryKey.includes("findings") });
      toast.success(`Investigation ${inv.status === "completed" ? "completed" : inv.status.replace("_", " ")}`);
    }
  }, [live, inv, id, qc]);

  const [findingId, setFindingId] = React.useState<string | null>(null);
  const [artifactFocus, setArtifactFocus] = React.useState<string | null>(null);
  const [filters, setFilters] = React.useState<FindingFilters>(emptyFilters);
  const fq = filtersToQuery(filters, { investigation_id: id });
  const findingsQ = useFindings(fq);
  const [scheduleOpen, setScheduleOpen] = React.useState(false);

  const refresh = () => qc.invalidateQueries({ queryKey: key });
  const cancel = useMutation({
    mutationFn: () => api(`/investigations/${id}/cancel`, { method: "POST" }),
    onSuccess: () => {
      toast.message("Cancellation requested. Agents stop at their next checkpoint.");
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const rerun = useMutation({
    mutationFn: () => api<{ id: string }>(`/investigations/${id}/rerun`, { method: "POST" }),
    onSuccess: (r) => router.push(`/investigations/${r.id}?tab=studio`),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const genReport = useMutation({
    mutationFn: () => api<{ id: string }>(`/reports`, { method: "POST", body: { investigation_id: id } }),
    onSuccess: () => {
      toast.success("Generating the PDF report…");
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const proposal = useMutation({
    mutationFn: () => api<{ proposal: { id: string } }>(`/proposals`, { method: "POST", body: { investigation_id: id } }),
    onSuccess: (r) => router.push(`/proposals/${r.proposal.id}`),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const del = useMutation({
    mutationFn: () => api(`/investigations/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Investigation deleted");
      router.replace("/investigations");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (detailQ.isLoading) return <LoadingBlock rows={8} />;
  if (detailQ.error) return <ErrorState error={detailQ.error} retry={() => detailQ.refetch()} />;
  const d = detailQ.data!;
  const i = d.investigation;
  const done = isTerminal(i.status);
  const report = d.report;

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <Link href="/investigations" className="mb-1.5 inline-flex items-center gap-1 text-xs text-subtle hover:text-fg">
            <ArrowLeft className="size-3" /> Investigations
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display text-[28px] leading-tight">{i.business_name}</h1>
            <StatusBadge status={i.status} />
            <Badge>{i.depth}</Badge>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
            <a href={i.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-fg">
              {host(i.url)} <ExternalLink className="size-3" />
            </a>
            {i.city && <span>{[i.city, i.country].filter(Boolean).join(", ")}</span>}
            <span>Started {i.started_at ? ago(i.started_at) : "—"}</span>
            {i.completed_at && <span>Finished {date(i.completed_at, true)}</span>}
            {i.client_id && (
              <Link href={`/clients/${i.client_id}`} className="hover:text-fg">
                View client →
              </Link>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!done && (
            <Button variant="secondary" onClick={() => cancel.mutate()} loading={cancel.isPending} disabled={i.cancel_requested}>
              <Square className="size-3.5" /> {i.cancel_requested ? "Cancelling…" : "Cancel"}
            </Button>
          )}
          {done && i.status !== "failed" && i.status !== "cancelled" && (
            <>
              {report?.status === "ready" ? (
                <Button variant="secondary" onClick={() => downloadFile(`/reports/${report.id}/pdf`, `${report.number}.pdf`).catch((e) => toast.error(errorMessage(e)))}>
                  <Download className="size-3.5" /> Report PDF
                </Button>
              ) : report?.status === "pending" ? (
                <Button variant="secondary" loading>
                  Building report…
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => genReport.mutate()} loading={genReport.isPending}>
                  <FileText className="size-3.5" /> Generate report
                </Button>
              )}
              <Button variant="primary" onClick={() => proposal.mutate()} loading={proposal.isPending}>
                <Wallet className="size-3.5" /> Create proposal
              </Button>
            </>
          )}
          <Menu
            trigger={({ toggle }) => (
              <Button variant="secondary" onClick={toggle} aria-label="More actions">
                <MoreHorizontal className="size-4" />
              </Button>
            )}
          >
            {(close) => (
              <>
                {canRun && (
                  <MenuItem icon={RefreshCw} onClick={() => (close(), rerun.mutate())}>
                    Re-run investigation
                  </MenuItem>
                )}
                {canRun && done && (
                  <MenuItem icon={CalendarClock} onClick={() => (close(), setScheduleOpen(true))}>
                    Schedule monitoring
                  </MenuItem>
                )}
                {i.previous_investigation_id && done && (
                  <MenuItem icon={GitCompare} href={`/monitoring/compare?a=${i.previous_investigation_id}&b=${i.id}`} onClick={close}>
                    Compare with previous run
                  </MenuItem>
                )}
                {report && (
                  <MenuItem icon={FileText} href="/reports" onClick={close}>
                    Manage reports & sharing
                  </MenuItem>
                )}
                {isOwner && done && (
                  <MenuItem
                    icon={Trash2}
                    danger
                    onClick={() => {
                      close();
                      if (confirm("Delete this investigation, its findings, screenshots and recording? This cannot be undone.")) del.mutate();
                    }}
                  >
                    Delete investigation
                  </MenuItem>
                )}
              </>
            )}
          </Menu>
        </div>
      </div>

      {i.status === "failed" && i.error && (
        <Callout tone="err" title="Investigation failed" className="mb-4">
          {i.error}
        </Callout>
      )}
      {report?.status === "failed" && (
        <Callout tone="err" title="Report generation failed" className="mb-4">
          {report.error ?? "Unknown error"} —{" "}
          <button className="underline" onClick={() => genReport.mutate()}>
            try again
          </button>
        </Callout>
      )}

      <Tabs<Tab>
        value={tab}
        onChange={setTab}
        className="mb-4"
        tabs={[
          { value: "studio", label: live ? "Live studio" : "Agent studio" },
          { value: "overview", label: "Overview" },
          { value: "findings", label: "Findings", count: i.findings_count || null },
          { value: "search", label: "Search intelligence" },
          { value: "pages", label: "Crawl data", count: i.pages_crawled || null },
          { value: "browser", label: "Screenshots & recording", count: artifactsQ.data?.length ?? null },
          { value: "competitors", label: "Competitors" },
          { value: "roadmap", label: "Roadmap" },
        ]}
      />

      {tab === "studio" && (
        <StudioTab
          detail={d}
          events={events}
          streamState={state}
          live={live}
          artifacts={artifactsQ.data ?? []}
          onFinding={setFindingId}
          onArtifact={(aid) => {
            setArtifactFocus(aid);
            setTab("browser");
          }}
        />
      )}
      {tab === "overview" && (
        <OverviewTab
          detail={d}
          onFinding={setFindingId}
          onCategory={(c) => {
            setFilters({ ...emptyFilters, category: c });
            setTab("findings");
          }}
        />
      )}
      {tab === "findings" && (
        <Card>
          <div className="border-b border-border p-3">
            <FindingFiltersBar value={filters} onChange={setFilters} exportQuery={fq} />
          </div>
          {findingsQ.isLoading ? (
            <LoadingBlock rows={6} />
          ) : findingsQ.error ? (
            <ErrorState error={findingsQ.error} />
          ) : (
            <FindingsTable findings={findingsQ.data ?? []} onOpen={setFindingId} />
          )}
        </Card>
      )}
      {tab === "search" && <SearchIntelligenceTab invId={id} ownDomain={host(i.url)} ownName={i.business_name} live={live} clientId={i.client_id} />}
      {tab === "pages" && <PagesTab invId={id} />}
      {tab === "browser" && <BrowserTab artifacts={artifactsQ.data ?? []} focusId={artifactFocus} />}
      {tab === "competitors" && <CompetitorsTab invId={id} availability={i.data_availability?.competitor_discovery} />}
      {tab === "roadmap" && <RoadmapBoard invId={id} onFinding={setFindingId} />}

      <FindingDrawer id={findingId} onClose={() => setFindingId(null)} />
      <ScheduleModal open={scheduleOpen} onClose={() => setScheduleOpen(false)} invId={id} />
    </div>
  );
}

function ScheduleModal({ open, onClose, invId }: { open: boolean; onClose: () => void; invId: string }) {
  const [interval, setInterval_] = React.useState("monthly");
  const [days, setDays] = React.useState(14);
  const m = useMutation({
    mutationFn: () =>
      api(`/schedules`, {
        method: "POST",
        body: { template_investigation_id: invId, interval, interval_days: interval === "custom" ? days : null },
      }),
    onSuccess: () => {
      toast.success("Monitoring scheduled");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Schedule monitoring"
      description="Re-run this investigation with the same brief automatically and compare each run with the previous one."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={m.isPending} onClick={() => m.mutate()}>
            Schedule
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="Frequency">
          <Select value={interval} onChange={(e) => setInterval_(e.target.value)}>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly (every 30 days)</option>
            <option value="custom">Custom interval</option>
          </Select>
        </Field>
        {interval === "custom" && (
          <Field label="Every N days">
            <Input type="number" min={1} max={365} value={days} onChange={(e) => setDays(Number(e.target.value))} />
          </Field>
        )}
      </div>
    </Modal>
  );
}
