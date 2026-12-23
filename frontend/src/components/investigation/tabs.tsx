"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Camera, Check, ExternalLink, Minus, Swords, X } from "lucide-react";
import { api, errorMessage, fileUrl } from "@/lib/api";
import { bytes, cn, date, duration, host, path as urlPath, titleCase } from "@/lib/format";
import type { Artifact, Competitor, RoadmapItem } from "@/lib/types";
import { useWsKey } from "@/lib/session";
import { SerpEvidenceBlock, serpEvidenceOf } from "@/components/serp/competitors";
import {
  Badge,
  Card,
  CardHeader,
  Drawer,
  EmptyState,
  ErrorState,
  KV,
  LoadingBlock,
  Modal,
  Select,
  Table,
  Td,
  Th,
  Unavailable,
} from "@/components/ui";

const PointsMap = dynamic(() => import("@/components/map"), { ssr: false, loading: () => <div className="h-[360px] animate-pulse rounded-lg bg-bg-muted" /> });

/* ================================================================ Pages */
interface PageRow {
  id: string;
  url: string;
  final_url: string | null;
  status_code: number | null;
  depth: number;
  response_ms: number | null;
  bytes: number | null;
  title: string | null;
  meta_description: string | null;
  canonical: string | null;
  h1: string[];
  word_count: number;
  images_total: number;
  images_missing_alt: string[];
  schema_types: string[];
  source: string;
  error: string | null;
  internal_links: number;
  external_links: number;
  signals: Record<string, unknown>;
  rendered: Record<string, unknown>;
}

export function PagesTab({ invId }: { invId: string }) {
  const key = useWsKey("inv-pages", invId);
  const q = useQuery({ queryKey: key, queryFn: () => api<PageRow[]>(`/investigations/${invId}/pages`) });
  const [open, setOpen] = React.useState<string | null>(null);
  const [filter, setFilter] = React.useState("");
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const rows = (q.data ?? []).filter((p) =>
    !filter
      ? true
      : filter === "errors"
        ? !p.status_code || p.status_code >= 400 || !!p.error
        : filter === "slow"
          ? (p.response_ms ?? 0) > 2000
          : p.status_code === 200 && p.word_count < 250,
  );
  return (
    <Card>
      <CardHeader
        title={`Crawled pages (${q.data?.length ?? 0})`}
        description="Every URL fetched by the crawler, with what was extracted. Click a row for the full page record."
        action={
          <Select className="h-8 w-40" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter pages">
            <option value="">All pages</option>
            <option value="errors">Errors only</option>
            <option value="slow">Slow (&gt; 2 s)</option>
            <option value="thin">Thin (&lt; 250 words)</option>
          </Select>
        }
      />
      {rows.length === 0 ? (
        <EmptyState title="No pages" description="No pages match this filter." />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>URL</Th>
              <Th>Status</Th>
              <Th>Title</Th>
              <Th className="text-right">Words</Th>
              <Th className="text-right">Response</Th>
              <Th>Schema</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.id} className="cursor-pointer hover:bg-bg-subtle" onClick={() => setOpen(p.id)}>
                <Td className="max-w-[300px]">
                  <div className="truncate font-mono text-[11.5px]">{urlPath(p.url)}</div>
                  <div className="text-[11px] text-subtle">
                    depth {p.depth} · {p.internal_links} internal links
                  </div>
                </Td>
                <Td>
                  <Badge tone={p.status_code === 200 ? "ok" : p.status_code && p.status_code < 400 ? "warn" : "err"}>
                    {p.status_code ?? "error"}
                  </Badge>
                </Td>
                <Td className="max-w-[320px] truncate text-muted">{p.title || <span className="text-err">Missing title</span>}</Td>
                <Td className="tabular text-right">{p.word_count}</Td>
                <Td className="tabular text-right text-muted">{p.response_ms != null ? `${p.response_ms} ms` : "—"}</Td>
                <Td className="max-w-[200px] truncate text-[11.5px] text-muted">{p.schema_types.join(", ") || "—"}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <PageDrawer invId={invId} pageId={open} onClose={() => setOpen(null)} />
    </Card>
  );
}

function PageDrawer({ invId, pageId, onClose }: { invId: string; pageId: string | null; onClose: () => void }) {
  const key = useWsKey("inv-page", pageId);
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<PageRow & { headings: { level: number; text: string }[]; text_excerpt: string; jsonld: unknown[]; open_graph: Record<string, string>; redirect_chain: unknown[]; hreflang: unknown[] }>(`/investigations/${invId}/pages/${pageId}`),
    enabled: !!pageId,
  });
  const p = q.data;
  return (
    <Drawer open={!!pageId} onClose={onClose} title={p ? urlPath(p.url) : "Page"} width={680}>
      {q.isLoading && <LoadingBlock rows={6} />}
      {p && (
        <div className="space-y-5 p-5 text-[13px]">
          <a href={p.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 break-all font-mono text-xs text-accent hover:underline">
            {p.url} <ExternalLink className="size-3" />
          </a>
          <div className="divide-y divide-border rounded-lg border border-border px-3">
            <KV k="Status" v={p.status_code} />
            {p.final_url && p.final_url !== p.url && <KV k="Final URL" v={p.final_url} mono />}
            <KV k="Title" v={p.title} />
            <KV k="Meta description" v={p.meta_description} />
            <KV k="Canonical" v={p.canonical} mono />
            <KV k="H1" v={p.h1.join(" | ") || "None in server HTML"} />
            <KV k="Words" v={p.word_count} />
            <KV k="Images (missing alt)" v={`${p.images_total} (${p.images_missing_alt.length})`} />
            <KV k="Response" v={p.response_ms != null ? `${p.response_ms} ms · ${bytes(p.bytes)}` : "—"} />
            <KV k="Structured data" v={p.schema_types.join(", ") || "None"} />
          </div>
          {p.headings?.length > 0 && (
            <div>
              <h4 className="mb-1.5 text-[12.5px] font-medium text-subtle">Heading outline</h4>
              <ul className="space-y-0.5 rounded-lg border border-border p-3">
                {p.headings.slice(0, 60).map((h, i) => (
                  <li key={i} style={{ paddingLeft: (h.level - 1) * 14 }} className="text-[12.5px]">
                    <span className="mr-1.5 font-mono text-[10px] text-subtle">H{h.level}</span>
                    {h.text}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {p.rendered && Object.keys(p.rendered).length > 0 && (
            <details className="rounded-lg border border-border">
              <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-muted">Rendered in the browser (after JavaScript)</summary>
              <pre className="max-h-72 overflow-auto border-t border-border bg-bg-subtle p-3 font-mono text-[11px]">{JSON.stringify(p.rendered, null, 2)}</pre>
            </details>
          )}
          <details className="rounded-lg border border-border">
            <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-muted">Extracted signals</summary>
            <pre className="max-h-72 overflow-auto border-t border-border bg-bg-subtle p-3 font-mono text-[11px]">{JSON.stringify(p.signals, null, 2)}</pre>
          </details>
          {p.text_excerpt && (
            <details className="rounded-lg border border-border">
              <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-muted">Text excerpt</summary>
              <p className="max-h-72 overflow-auto whitespace-pre-line border-t border-border p-3 text-[12px] text-muted">{p.text_excerpt}</p>
            </details>
          )}
        </div>
      )}
    </Drawer>
  );
}

/* ================================================================ Browser artifacts */
export function BrowserTab({ artifacts, focusId }: { artifacts: Artifact[]; focusId?: string | null }) {
  const shots = artifacts.filter((a) => a.kind === "screenshot");
  const rec = artifacts.find((a) => a.kind === "recording");
  const [open, setOpen] = React.useState<Artifact | null>(null);
  React.useEffect(() => {
    if (focusId) {
      const a = artifacts.find((x) => x.id === focusId && x.kind === "screenshot");
      if (a) setOpen(a);
    }
  }, [focusId, artifacts]);
  if (!artifacts.length)
    return <EmptyState icon={Camera} title="No browser artifacts" description="Screenshots and the session recording appear here once the browser agent has run." />;
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title="Session recording"
          description="The full Chromium session for this investigation, recorded by the browser agent. Replay it any time."
          action={
            rec && (
              <a className="text-xs font-medium text-accent hover:underline" href={fileUrl(`/artifacts/${rec.id}/file`, { download: true })}>
                Download .webm
              </a>
            )
          }
        />
        <div className="p-5">
          {rec ? (
            <>
              <video controls preload="metadata" className="aspect-video w-full rounded-lg bg-black" src={`${fileUrl(`/artifacts/${rec.id}/file`)}#t=4`} />
              <p className="mt-2 text-xs text-subtle">
                {duration(rec.duration_ms)} · {bytes(rec.bytes)} · recorded {date(rec.created_at, true)}
              </p>
            </>
          ) : (
            <Unavailable title="No recording saved" detail="The recording may have exceeded the size limit or the browser session could not start." />
          )}
        </div>
      </Card>
      <Card>
        <CardHeader title={`Screenshots (${shots.length})`} description="Captured after scrolling each page like a visitor, so lazy and animated content has rendered." />
        <div className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
          {shots.map((s) => (
            <button key={s.id} onClick={() => setOpen(s)} className="group overflow-hidden rounded-lg border border-border text-left transition hover:border-border-strong">
              <div className="aspect-[16/10] overflow-hidden bg-bg-muted">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={fileUrl(`/artifacts/${s.id}/file`)} alt={s.step ?? "Screenshot"} loading="lazy" className="h-full w-full object-cover object-top transition group-hover:scale-[1.02]" />
              </div>
              <div className="p-2.5">
                <div className="truncate text-[12.5px] font-medium">{s.step}</div>
                <div className="truncate font-mono text-[11px] text-subtle">{urlPath(s.page_url)}</div>
              </div>
            </button>
          ))}
        </div>
      </Card>
      <Modal open={!!open} onClose={() => setOpen(null)} title={open?.step ?? "Screenshot"} description={open?.page_url ?? undefined} size="xl">
        {open && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={fileUrl(`/artifacts/${open.id}/file`)} alt={open.step ?? ""} className="w-full rounded-lg border border-border" />
        )}
      </Modal>
    </div>
  );
}

/* ================================================================ Competitors */
interface CompetitorsResp {
  competitors: Competitor[];
  target: Record<string, unknown> | null;
  positioning_summary: string | null;
  location: { lat: number; lng: number; display_name?: string } | null;
  business_name: string;
  website: string;
}

const FEATURES: [string, string][] = [
  ["https", "HTTPS"],
  ["has_localbusiness_schema", "LocalBusiness schema"],
  ["has_faq", "FAQ / Q&A content"],
  ["has_blog", "Blog / articles"],
  ["case_studies", "Case studies"],
  ["testimonials", "Testimonials"],
  ["certifications", "Certifications / awards"],
  ["phone_links", "Click-to-call"],
  ["whatsapp", "WhatsApp"],
  ["llms_txt", "llms.txt"],
];

function Cell({ v }: { v: unknown }) {
  if (v === true) return <Check className="mx-auto size-4 text-ok" aria-label="Yes" />;
  if (v === false) return <X className="mx-auto size-4 text-subtle" aria-label="No" />;
  if (Array.isArray(v)) return v.length ? <span className="text-[11.5px]">{v.slice(0, 2).join(", ")}</span> : <X className="mx-auto size-4 text-subtle" aria-label="None" />;
  if (v === null || v === undefined) return <Minus className="mx-auto size-4 text-subtle" aria-label="Unknown" />;
  return <span className="tabular">{String(v)}</span>;
}

export function CompetitorsTab({ invId, availability }: { invId: string; availability?: { status: string; detail: string } }) {
  const key = useWsKey("inv-competitors", invId);
  const q = useQuery({ queryKey: key, queryFn: () => api<CompetitorsResp>(`/investigations/${invId}/competitors`) });
  if (q.isLoading) return <LoadingBlock rows={6} />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const d = q.data!;
  const cols = [{ name: d.business_name, website: d.website, profile: d.target ?? {}, you: true, id: "you" }, ...d.competitors.map((c) => ({ name: c.name, website: c.website, profile: c.profile ?? {}, you: false, id: c.id }))];
  const points = [
    ...(d.location ? [{ id: "you", lat: d.location.lat, lng: d.location.lng, label: d.business_name, detail: d.location.display_name, primary: true }] : []),
    ...d.competitors.filter((c) => c.lat != null && c.lng != null).map((c) => ({ id: c.id, lat: c.lat!, lng: c.lng!, label: c.name, detail: c.address ?? undefined })),
  ];
  return (
    <div className="space-y-5">
      {d.competitors.length === 0 && (
        <Unavailable
          title="No competitors were profiled in this run"
          detail={
            availability?.status === "unavailable"
              ? `Automatic discovery was unavailable: ${availability.detail}. Add known competitors when starting an investigation, or re-run later.`
              : "No competitors were supplied and none were found with sufficient evidence. Add known competitors to the investigation brief."
          }
        />
      )}
      {d.positioning_summary && (
        <Card className="p-5">
          <h3 className="text-sm font-semibold">Positioning</h3>
          <p className="mt-1 text-[13px] text-muted">{d.positioning_summary}</p>
        </Card>
      )}
      <Card>
        <CardHeader title="Comparison matrix" description="Observed on each site's crawled pages. A dash means the site could not be checked." />
        <Table>
          <thead>
            <tr>
              <Th>Signal</Th>
              {cols.map((c) => (
                <Th key={c.id} className="text-center">
                  <div className={cn("font-semibold", c.you ? "text-accent" : "text-fg")}>{c.you ? `${c.name} (you)` : c.name}</div>
                  <div className="font-normal text-subtle">{host(c.website)}</div>
                </Th>
              ))}
            </tr>
          </thead>
          <tbody>
            {FEATURES.map(([k, label]) => (
              <tr key={k}>
                <Td className="text-muted">{label}</Td>
                {cols.map((c) => (
                  <Td key={c.id} className="text-center">
                    <Cell v={(c.profile as Record<string, unknown>)[k]} />
                  </Td>
                ))}
              </tr>
            ))}
            {[
              ["avg_words", "Avg. words per page"],
              ["pages_sampled", "Pages sampled"],
              ["booking", "Booking tools"],
              ["chat_widget", "Chat widgets"],
            ].map(([k, label]) => (
              <tr key={k}>
                <Td className="text-muted">{label}</Td>
                {cols.map((c) => (
                  <Td key={c.id} className="text-center">
                    <Cell v={(c.profile as Record<string, unknown>)[k]} />
                  </Td>
                ))}
              </tr>
            ))}
          </tbody>
        </Table>
      </Card>
      {d.competitors.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          {d.competitors.map((c) => (
            <Card key={c.id} className="min-w-0 p-5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-sm font-semibold">{c.name}</div>
                  {c.website && (
                    <a href={c.website} target="_blank" rel="noopener noreferrer" className="text-xs text-accent hover:underline">
                      {host(c.website)}
                    </a>
                  )}
                </div>
                <div className="flex shrink-0 flex-wrap justify-end gap-1">
                  <Badge title={c.source === "serp" ? "Discovered from Google results collected through SerpApi" : undefined}>{c.source === "serp" ? "Google results" : titleCase(c.source)}</Badge>
                  <Badge tone={c.crawl_status === "profiled" ? "ok" : "warn"}>{titleCase(c.crawl_status)}</Badge>
                </div>
              </div>
              {(() => {
                const ev = serpEvidenceOf(c);
                if (ev) return <SerpEvidenceBlock ev={ev} className="mt-3" />;
                return c.reason ? <p className="mt-2 text-[12.5px] text-muted">{c.reason}</p> : null;
              })()}
              <div className="mt-3 grid gap-3 sm:grid-cols-3">
                {(
                  [
                    ["Strengths", c.strengths],
                    ["Their gaps", c.gaps],
                    ["Your opportunities", c.opportunities],
                  ] as [string, string[]][]
                ).map(([t, xs]) => (
                  <div key={t}>
                    <div className="mb-1 text-[12px] font-medium text-subtle">{t}</div>
                    <ul className="space-y-1 text-[12px]">
                      {xs.length ? xs.slice(0, 5).map((x, i) => <li key={i}>{x}</li>) : <li className="text-subtle">—</li>}
                    </ul>
                  </div>
                ))}
              </div>
            </Card>
          ))}
        </div>
      )}
      <Card>
        <CardHeader title="Map" description="Your geocoded location (OpenStreetMap) and any competitors with a known address" />
        <div className="p-5">
          {points.length ? (
            <PointsMap points={points} />
          ) : (
            <Unavailable title="No mappable locations" detail="The business location could not be geocoded from the brief or site, and no competitor addresses were found." />
          )}
        </div>
      </Card>
    </div>
  );
}

/* ================================================================ Roadmap */
const PHASES: { key: string; label: string; hint: string }[] = [
  { key: "immediate", label: "Week 1", hint: "Immediate fixes" },
  { key: "short", label: "Weeks 2–4", hint: "Short term" },
  { key: "medium", label: "Weeks 5–8", hint: "Medium term" },
  { key: "long", label: "Weeks 9–12", hint: "Long term" },
];

export function RoadmapBoard({ invId, onFinding }: { invId: string; onFinding?: (id: string) => void }) {
  const key = useWsKey("roadmap", invId);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: key, queryFn: () => api<RoadmapItem[]>(`/investigations/${invId}/roadmap`) });
  const m = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => api(`/investigations/${invId}/roadmap/${id}`, { method: "PATCH", body: { status } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (q.isLoading) return <LoadingBlock rows={6} />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const items = q.data ?? [];
  if (!items.length)
    return <EmptyState icon={Swords} title="No roadmap yet" description="The Growth Strategist builds a 12-week roadmap from validated findings when the investigation completes." />;
  return (
    <div className="grid gap-4 lg:grid-cols-4">
      {PHASES.map((ph) => {
        const xs = items.filter((i) => i.phase === ph.key);
        return (
          <div key={ph.key} className="rounded-xl border border-border bg-bg-subtle p-3">
            <div className="mb-3 flex items-baseline justify-between">
              <div>
                <div className="text-[13px] font-semibold">{ph.label}</div>
                <div className="text-[11px] text-subtle">{ph.hint}</div>
              </div>
              <span className="tabular text-xs text-subtle">{xs.length}</span>
            </div>
            <div className="space-y-2">
              {xs.map((it) => (
                <div key={it.id} className="rounded-lg border border-border bg-surface p-3 shadow-card">
                  <div className="text-[13px] font-medium leading-snug">{it.objective}</div>
                  {it.work && <p className="mt-1 text-[12px] text-muted">{it.work}</p>}
                  <div className="mt-2 flex flex-wrap gap-1">
                    <Badge tone={it.priority === "high" ? "err" : it.priority === "medium" ? "warn" : "neutral"}>{titleCase(it.priority)} priority</Badge>
                    <Badge>{titleCase(it.effort)} effort</Badge>
                    {it.owner && <Badge>{it.owner}</Badge>}
                  </div>
                  {it.expected_outcome && <p className="mt-2 text-[11.5px] text-subtle">Outcome: {it.expected_outcome}</p>}
                  {it.findings && it.findings.length > 0 && (
                    <div className="mt-2 space-y-0.5">
                      {it.findings.slice(0, 4).map((f) => (
                        <button key={f.id} onClick={() => onFinding?.(f.id)} className="block w-full truncate text-left text-[11.5px] text-accent hover:underline">
                          ↳ {f.title}
                        </button>
                      ))}
                    </div>
                  )}
                  <Select
                    className="mt-2 h-7 text-xs"
                    value={it.status}
                    onChange={(e) => m.mutate({ id: it.id, status: e.target.value })}
                    aria-label="Roadmap item status"
                  >
                    <option value="not_started">Not started</option>
                    <option value="in_progress">In progress</option>
                    <option value="blocked">Blocked</option>
                    <option value="done">Done</option>
                  </Select>
                </div>
              ))}
              {!xs.length && <div className="py-4 text-center text-[11px] text-subtle">Nothing scheduled</div>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

