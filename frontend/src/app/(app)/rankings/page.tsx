"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { History, LineChart, Pause, Play, Plus, RefreshCw, Trash2 } from "lucide-react";
import { api, ApiError, errorMessage } from "@/lib/api";
import { ago, date } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useSession, useWsKey } from "@/lib/session";
import { useCheckRankKeyword, useDeleteRankKeyword, useRankKeywords, useSerpUsage, useUpdateRankKeyword } from "@/lib/serp";
import type { RankKeyword } from "@/lib/serp-types";
import type { Client } from "@/lib/types";
import { Badge, Button, Callout, Card, EmptyState, Input, LoadingBlock, Modal, PageHeader, Select, Table, Td, Th } from "@/components/ui";
import { ChangeIndicator, ExtLink, PositionPill, SerpLoadError, SourceChip, lastChecked } from "@/components/serp/common";
import { AddKeywordModal, INTERVALS, RankHistoryDrawer } from "@/components/serp/rank-tracker";

function intervalLabel(d: number) {
  return INTERVALS.find((i) => i.value === d)?.label ?? `Every ${d} days`;
}

export default function RankingsPage() {
  const { canRun } = useSession();
  const [domain, setDomain] = React.useState("");
  const [clientId, setClientId] = React.useState("");
  const dom = useDebounced(domain.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, ""), 200);
  const q = useRankKeywords({ client_id: clientId || undefined });
  const clientsQ = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients"), retry: false });
  const usageQ = useSerpUsage();
  const [adding, setAdding] = React.useState(false);
  const [historyFor, setHistoryFor] = React.useState<RankKeyword | null>(null);
  const [checkErr, setCheckErr] = React.useState<{ id: string; msg: string } | null>(null);
  const [checking, setChecking] = React.useState<string | null>(null);
  const [deleting, setDeleting] = React.useState<RankKeyword | null>(null);
  const check = useCheckRankKeyword();
  const update = useUpdateRankKeyword();
  const del = useDeleteRankKeyword();

  const runCheck = (k: RankKeyword) => {
    setCheckErr(null);
    setChecking(k.id);
    check.mutate(k.id, {
      onSuccess: (r) => {
        if (r.check?.error) {
          setCheckErr({ id: k.id, msg: r.check.error });
        } else if (r.cached && r.note) {
          toast.message(`“${k.keyword}”: ${r.note}`);
        } else if (r.check) {
          const depth = r.keyword?.checked_depth ?? k.checked_depth;
          toast.success(
            r.check.position != null
              ? `“${k.keyword}”: position #${r.check.position}`
              : `“${k.keyword}”: ${k.domain} is not in the top ${depth ?? "results"}`,
          );
        } else {
          setCheckErr({ id: k.id, msg: r.note || r.reason || "The check did not run." });
        }
      },
      onError: (e) => {
        const msg = errorMessage(e);
        const budget = e instanceof ApiError && e.status === 429;
        setCheckErr({ id: k.id, msg: budget ? `Search budget reached. ${msg}` : msg });
      },
      onSettled: () => setChecking(null),
    });
  };

  const rows = (q.data ?? []).filter((r) => !dom || r.domain.includes(dom) || r.keyword.includes(dom));
  const clients = clientsQ.data ?? [];
  const usage = usageQ.data;
  const serpOff = usage && (!usage.enabled || !usage.configured);
  const errRow = checkErr ? rows.find((r) => r.id === checkErr.id) : null;

  const renderActions = (k: RankKeyword) => (
    <>
      {canRun && (
        <Button size="xs" variant="secondary" loading={checking === k.id} disabled={!!checking || !!serpOff} onClick={() => runCheck(k)} title="Uses one search credit unless a result from the last 24 hours is cached">
          {checking !== k.id && <RefreshCw className="size-3.5" />} Check now
        </Button>
      )}
      <Button size="xs" variant="ghost" onClick={() => setHistoryFor(k)} aria-label={`History for ${k.keyword}`}>
        <History className="size-3.5" />
      </Button>
      {canRun && (
        <Button
          size="xs"
          variant="ghost"
          aria-label={k.active ? `Pause ${k.keyword}` : `Resume ${k.keyword}`}
          title={k.active ? "Pause scheduled checks" : "Resume scheduled checks"}
          onClick={() =>
            update.mutate(
              { id: k.id, active: !k.active },
              { onSuccess: () => toast.success(k.active ? "Scheduled checks paused" : "Scheduled checks resumed"), onError: (e) => toast.error(errorMessage(e)) },
            )
          }
        >
          {k.active ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
        </Button>
      )}
      {canRun && (
        <Button size="xs" variant="ghost" aria-label={`Delete ${k.keyword}`} title="Stop tracking" onClick={() => setDeleting(k)}>
          <Trash2 className="size-3.5" />
        </Button>
      )}
    </>
  );

  return (
    <div>
      <PageHeader
        title="Rank tracker"
        description="Google positions for the keywords you choose, checked on a schedule through SerpApi. Positions are snapshots from each check, not live."
        actions={
          canRun && (
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus className="size-3.5" /> Track keyword
            </Button>
          )
        }
      />

      {serpOff && (
        <Callout tone="warn" title="Google checks are switched off" className="mb-4">
          {!usage.configured ? "No SerpApi key is configured on the server, so scheduled and manual checks cannot run." : "SerpApi is disabled for this environment."} Existing history stays visible.
        </Callout>
      )}
      {usage && !serpOff && usage.today.budget > 0 && usage.today.used >= usage.today.budget && (
        <Callout tone="warn" title="Today's search budget is used up" className="mb-4">
          {usage.today.used} of {usage.today.budget} searches used today. Checks resume tomorrow; cached results are still free.
        </Callout>
      )}
      {checkErr && (
        <Callout tone="err" title={`Couldn't check “${errRow?.keyword ?? "keyword"}”`} className="mb-4">
          {checkErr.msg}
        </Callout>
      )}

      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          <Input placeholder="Filter by domain or keyword" value={domain} onChange={(e) => setDomain(e.target.value)} className="h-8 w-full sm:w-60" aria-label="Filter by domain or keyword" />
          {clients.length > 0 && (
            <Select className="h-8 w-full sm:w-52" value={clientId} onChange={(e) => setClientId(e.target.value)} aria-label="Filter by client">
              <option value="">All clients</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          )}
          {usage && (
            <span className="text-[12px] text-subtle sm:ml-auto">
              Today: {usage.today.used} / {usage.today.budget} searches
            </span>
          )}
        </div>
        {q.isLoading ? (
          <LoadingBlock rows={5} />
        ) : q.error ? (
          <div className="p-5">
            <SerpLoadError error={q.error} what="The rank tracker" retry={() => q.refetch()} />
          </div>
        ) : !rows.length ? (
          <EmptyState
            icon={LineChart}
            title={dom || clientId ? "No tracked keywords match" : "No keywords tracked yet"}
            description={
              dom || clientId
                ? "Try a different domain or client."
                : "Add a keyword and domain to follow its Google position over time. You can also track keywords straight from an investigation's keyword opportunities."
            }
            action={
              canRun && !dom && !clientId ? (
                <Button variant="primary" size="sm" onClick={() => setAdding(true)}>
                  <Plus className="size-3.5" /> Track keyword
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <ul className="divide-y divide-border md:hidden">
              {rows.map((k) => (
                <li key={`m-${k.id}`} className="space-y-2 px-4 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <button className="text-left text-[13.5px] font-medium hover:underline" onClick={() => setHistoryFor(k)}>
                        {k.keyword}
                      </button>
                      <div className="truncate text-[11.5px] text-subtle">
                        {k.domain}
                        {k.location ? ` · ${k.location}` : ` · ${k.gl?.toUpperCase() ?? ""}`}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {k.last_checked_at ? <PositionPill position={k.last_position} own depth={k.checked_depth} /> : null}
                      {k.last_checked_at && <ChangeIndicator current={k.last_position} previous={k.previous_position} />}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[12px] text-muted">
                    <span>{lastChecked(k.last_checked_at)}</span>
                    {k.previous_position != null && <span>Previous #{k.previous_position}</span>}
                    <span>{intervalLabel(k.interval_days)}</span>
                    {!k.active && <Badge>Paused</Badge>}
                  </div>
                  {k.last_url && <ExtLink href={k.last_url} className="max-w-full text-[12px]">{k.last_url.replace(/^https?:\/\/(www\.)?/, "")}</ExtLink>}
                  <div className="flex flex-wrap items-center gap-0.5">{renderActions(k)}</div>
                </li>
              ))}
            </ul>
            <Table className="hidden md:block">
              <thead>
                <tr>
                  <Th>Keyword</Th>
                  <Th>Position</Th>
                  <Th>Previous</Th>
                  <Th className="px-2">Change</Th>
                  <Th className="px-2">Ranking URL</Th>
                  <Th className="px-2">Checks</Th>
                  <Th className="px-2 text-right">Actions</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((k) => (
                  <tr key={k.id} className="align-top hover:bg-bg-subtle">
                    <Td className="min-w-[180px] max-w-[250px] pr-2">
                      <button className="text-left font-medium hover:underline" onClick={() => setHistoryFor(k)}>
                        {k.keyword}
                      </button>
                      <div className="mt-0.5 truncate text-[11.5px] text-subtle">
                        {k.domain}
                        {k.location ? ` · ${k.location}` : ` · ${k.gl?.toUpperCase() ?? ""}`}
                      </div>
                      {!k.active && (
                        <Badge className="mt-1" tone="neutral">
                          Paused
                        </Badge>
                      )}
                    </Td>
                    <Td>
                      {k.last_checked_at ? <PositionPill position={k.last_position} own depth={k.checked_depth} /> : <span className="text-[12px] text-subtle">—</span>}
                    </Td>
                    <Td>{k.previous_position != null ? <PositionPill position={k.previous_position} /> : <span className="text-[12px] text-subtle">—</span>}</Td>
                    <Td className="px-2">{k.last_checked_at ? <ChangeIndicator current={k.last_position} previous={k.previous_position} /> : <span className="text-[12px] text-subtle">—</span>}</Td>
                    <Td className="max-w-[190px] px-2 text-[12px]">
                      {k.last_url ? <ExtLink href={k.last_url}>{k.last_url.replace(/^https?:\/\/(www\.)?/, "")}</ExtLink> : <span className="text-subtle">—</span>}
                      {k.target_url && k.last_url && k.target_url !== k.last_url && (
                        <div className="mt-0.5 text-[11px] text-warn" title={`Target: ${k.target_url}`}>
                          Not the target page
                        </div>
                      )}
                    </Td>
                    <Td className="whitespace-nowrap px-2 text-[12px]">
                      <div className="text-fg" title={k.last_checked_at ? date(k.last_checked_at, true) : undefined}>
                        {lastChecked(k.last_checked_at)}
                      </div>
                      <div className="text-subtle">
                        {intervalLabel(k.interval_days)}
                        {k.active && k.next_check_at ? ` · next ${new Date(k.next_check_at) > new Date() ? new Date(k.next_check_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "due"}` : ""}
                      </div>
                    </Td>
                    <Td className="px-2 text-right">
                      <div className="flex justify-end gap-0.5">
                        {renderActions(k)}
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </>
        )}
        {rows.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5">
            <SourceChip />
            <span className="text-[11.5px] text-subtle">
              {rows.length} keyword{rows.length === 1 ? "" : "s"} · {(() => {
                const latest = rows.map((r) => r.last_checked_at).filter(Boolean).sort().pop();
                return latest ? `most recent check ${ago(latest)}` : "no checks yet";
              })()}
            </span>
          </div>
        )}
      </Card>

      <Modal
        open={!!deleting}
        onClose={() => setDeleting(null)}
        size="sm"
        title="Stop tracking this keyword?"
        description={deleting ? `“${deleting.keyword}” for ${deleting.domain} and its check history will be deleted.` : undefined}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleting(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={del.isPending}
              onClick={() =>
                deleting &&
                del.mutate(deleting.id, {
                  onSuccess: () => {
                    toast.success("Keyword removed");
                    setDeleting(null);
                  },
                  onError: (e) => toast.error(errorMessage(e)),
                })
              }
            >
              Delete
            </Button>
          </>
        }
      />
      <AddKeywordModal open={adding} onClose={() => setAdding(false)} clients={clients} />
      <RankHistoryDrawer keyword={historyFor ? (rows.find((r) => r.id === historyFor.id) ?? historyFor) : null} onClose={() => setHistoryFor(null)} />
    </div>
  );
}
