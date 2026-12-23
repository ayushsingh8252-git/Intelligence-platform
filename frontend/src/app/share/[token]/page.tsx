"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { CheckCircle2, Download, Lock, XCircle } from "lucide-react";
import { AREA_LABELS, CATEGORY_LABELS, EVIDENCE_LABELS, PRICING_MODEL, date, host, money } from "@/lib/format";
import type { Proposal, ProposalItem, Totals } from "@/lib/types";
import { Badge, Button, Callout, Card, CardHeader, Field, Input, ScoreRing, SeverityBadge, Spinner, Textarea } from "@/components/ui";
import { HBarList } from "@/components/charts";

interface Brand {
  name: string;
  color: string | null;
  website: string | null;
  email: string | null;
  phone: string | null;
  has_logo: boolean;
}
type Share =
  | {
      type: "report";
      brand: Brand;
      expires_at: string;
      title: string;
      number: string;
      generated_at: string;
      business_name: string;
      url: string;
      summary: string | null;
      scores: { overall?: number | null; areas?: Record<string, number> } | null;
      findings: { title: string; severity: string; category: string; kind: string; evidence_type: string; recommended_action: string | null; affected_url: string | null }[];
      allow_download: boolean;
    }
  | {
      type: "proposal";
      brand: Brand;
      expires_at: string;
      proposal: Proposal;
      items: ProposalItem[];
      totals: Totals;
      allow_download: boolean;
      allow_decision: boolean;
    };

async function fetchShare(token: string, passcode: string | null) {
  const res = await fetch(`/api/public/shares/${encodeURIComponent(token)}`, {
    headers: passcode ? { "X-Share-Passcode": passcode } : {},
    cache: "no-store",
  });
  if (res.status === 401) return { needPasscode: true as const };
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `This link could not be opened (HTTP ${res.status})`);
  return { data: body as Share };
}

export default function SharePage() {
  const { token } = useParams<{ token: string }>();
  const [passcode, setPasscode] = React.useState<string | null>(null);
  const [draft, setDraft] = React.useState("");
  const [state, setState] = React.useState<{ loading: boolean; need?: boolean; error?: string; data?: Share; wrong?: boolean }>({ loading: true });

  const load = React.useCallback(
    async (pc: string | null) => {
      setState((s) => ({ ...s, loading: true }));
      try {
        const r = await fetchShare(token, pc);
        if ("needPasscode" in r) setState({ loading: false, need: true, wrong: !!pc });
        else setState({ loading: false, data: r.data });
      } catch (e) {
        setState({ loading: false, error: (e as Error).message });
      }
    },
    [token],
  );
  React.useEffect(() => {
    load(null);
  }, [load]);

  if (state.loading && !state.data)
    return (
      <div className="grid min-h-dvh place-items-center">
        <Spinner />
      </div>
    );
  if (state.error)
    return (
      <div className="grid min-h-dvh place-items-center p-6">
        <Card className="max-w-md p-8 text-center">
          <XCircle className="mx-auto size-8 text-subtle" />
          <h1 className="mt-3 font-display text-[22px]">Link unavailable</h1>
          <p className="mt-1 text-sm text-muted">{state.error}</p>
        </Card>
      </div>
    );
  if (state.need)
    return (
      <div className="grid min-h-dvh place-items-center bg-bg-subtle p-6">
        <Card className="w-full max-w-sm p-7">
          <Lock className="size-6 text-subtle" />
          <h1 className="mt-3 font-display text-[22px]">Passcode required</h1>
          <p className="mt-1 text-sm text-muted">The sender protected this document with a passcode.</p>
          <form
            className="mt-5 space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              setPasscode(draft);
              load(draft);
            }}
          >
            <Input type="password" autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Passcode" aria-label="Passcode" />
            {state.wrong && <p className="text-xs text-err">That passcode didn’t work.</p>}
            <Button type="submit" variant="primary" className="w-full" disabled={draft.length < 4} loading={state.loading}>
              Open
            </Button>
          </form>
        </Card>
      </div>
    );
  const d = state.data!;
  const pdfHref = `/api/public/shares/${encodeURIComponent(token)}/pdf${passcode ? `?passcode=${encodeURIComponent(passcode)}` : ""}`;
  const accent = d.brand.color || undefined;
  return (
    <div className="min-h-dvh bg-bg-subtle">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-4xl items-center gap-3 px-6 py-4">
          {d.brand.has_logo ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={`/api/public/shares/${encodeURIComponent(token)}/logo`} alt={d.brand.name} className="h-8 max-w-[160px] object-contain" />
          ) : (
            <span className="text-[15px] font-semibold" style={{ color: accent }}>
              {d.brand.name}
            </span>
          )}
          <div className="ml-auto flex items-center gap-2">
            {d.allow_download && (
              <Button size="sm" variant="secondary" href={pdfHref}>
                <Download className="size-3.5" /> Download PDF
              </Button>
            )}
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-4xl space-y-5 px-6 py-8">
        {d.type === "report" ? <ReportView d={d} /> : <ProposalView d={d} token={token} passcode={passcode} onDecided={() => load(passcode)} />}
        <footer className="pt-4 text-center text-xs text-subtle">
          Shared by {d.brand.name}
          {d.brand.website ? ` · ${host(d.brand.website)}` : ""}
          {d.brand.email ? ` · ${d.brand.email}` : ""}
          {d.brand.phone ? ` · ${d.brand.phone}` : ""} · link expires {date(d.expires_at)}
        </footer>
      </main>
    </div>
  );
}

function ReportView({ d }: { d: Extract<Share, { type: "report" }> }) {
  const areas = d.scores?.areas ?? {};
  return (
    <>
      <div>
        <div className="text-xs text-subtle">
          {d.number} · generated {date(d.generated_at)}
        </div>
        <h1 className="mt-1 font-display text-[28px] leading-tight">{d.title}</h1>
        <p className="text-sm text-muted">
          {d.business_name} · {host(d.url)}
        </p>
      </div>
      <Card>
        <div className="grid gap-6 p-6 sm:grid-cols-[auto_1fr]">
          <ScoreRing value={d.scores?.overall} size={92} label="Overall" />
          <HBarList rows={Object.entries(areas).map(([k, v]) => ({ key: k, label: AREA_LABELS[k] ?? k, value: v }))} max={100} />
        </div>
        {d.summary && <p className="border-t border-border px-6 py-5 text-[14px] leading-relaxed text-fg">{d.summary}</p>}
      </Card>
      <Card>
        <CardHeader title="Findings" description={`${d.findings.length} items your agency has reviewed and shared`} />
        <ul className="divide-y divide-border">
          {d.findings.map((f, i) => (
            <li key={i} className="px-5 py-3.5">
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge severity={f.severity} />
                <span className="text-[13.5px] font-medium">{f.title}</span>
              </div>
              <div className="mt-1 flex flex-wrap gap-2 text-xs text-subtle">
                <span>{CATEGORY_LABELS[f.category] ?? f.category}</span>
                <span>· {EVIDENCE_LABELS[f.evidence_type]?.label ?? f.evidence_type}</span>
                {f.affected_url && <span className="truncate">· {f.affected_url}</span>}
              </div>
              {f.recommended_action && <p className="mt-1.5 text-[13px] text-muted">{f.recommended_action}</p>}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function ProposalView({
  d,
  token,
  passcode,
  onDecided,
}: {
  d: Extract<Share, { type: "proposal" }>;
  token: string;
  passcode: string | null;
  onDecided: () => void;
}) {
  const p = d.proposal;
  const [decision, setDecision] = React.useState<"accept" | "reject" | null>(null);
  const [name, setName] = React.useState("");
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const submit = async () => {
    setBusy(true);
    setErr(null);
    const res = await fetch(`/api/public/shares/${encodeURIComponent(token)}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(passcode ? { "X-Share-Passcode": passcode } : {}) },
      body: JSON.stringify({ decision, name, note: note || null }),
    });
    setBusy(false);
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      setErr(b?.detail || `HTTP ${res.status}`);
      return;
    }
    setDecision(null);
    onDecided();
  };
  return (
    <>
      <div>
        <div className="text-xs text-subtle">
          {p.number}
          {p.valid_until && ` · valid until ${date(p.valid_until)}`}
        </div>
        <h1 className="mt-1 font-display text-[28px] leading-tight">{p.title}</h1>
        {p.client_info?.name && <p className="text-sm text-muted">Prepared for {p.client_info.name}</p>}
      </div>
      {p.status === "accepted" && (
        <Callout tone="ok" title="Accepted">
          Accepted on {date(p.decided_at)}. Your agency has been notified.
        </Callout>
      )}
      {p.status === "rejected" && <Callout tone="warn" title="Declined">Declined on {date(p.decided_at)}.</Callout>}
      {p.status === "expired" && <Callout tone="warn" title="Expired">This proposal has passed its validity date. Contact the agency for an updated version.</Callout>}
      {p.overview && (
        <Card className="p-6">
          <h2 className="text-sm font-semibold">Overview</h2>
          <p className="mt-2 whitespace-pre-line text-[14px] leading-relaxed text-muted">{p.overview}</p>
        </Card>
      )}
      {(p.problems.length > 0 || p.opportunities.length > 0) && (
        <div className="grid gap-4 sm:grid-cols-2">
          {p.problems.length > 0 && (
            <Card className="p-6">
              <h2 className="text-sm font-semibold">What we found</h2>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-[13.5px] text-muted">
                {p.problems.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </Card>
          )}
          {p.opportunities.length > 0 && (
            <Card className="p-6">
              <h2 className="text-sm font-semibold">Opportunities</h2>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-[13.5px] text-muted">
                {p.opportunities.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      )}
      <Card>
        <CardHeader title="Scope & investment" />
        <ul className="divide-y divide-border">
          {d.items.map((it) => (
            <li key={it.id} className="flex gap-4 px-5 py-3.5">
              <div className="min-w-0 flex-1">
                <div className="text-[13.5px] font-medium">{it.name}</div>
                {it.description && <p className="mt-0.5 text-[13px] text-muted">{it.description}</p>}
                {it.deliverables?.length > 0 && <p className="mt-1 text-xs text-subtle">Deliverables: {it.deliverables.join(" · ")}</p>}
              </div>
              <div className="text-right">
                <div className="tabular text-[13.5px] font-medium">{money(it.quantity * it.unit_price, p.currency)}</div>
                <div className="text-xs text-subtle">
                  {it.quantity} × {money(it.unit_price, p.currency)} · {PRICING_MODEL[it.pricing_model] ?? it.pricing_model}
                </div>
              </div>
            </li>
          ))}
        </ul>
        <div className="space-y-1 border-t border-border px-5 py-4 text-[13px]">
          <Row k="Subtotal" v={money(d.totals.subtotal, p.currency)} />
          {d.totals.discount > 0 && <Row k={`Discount (${p.discount_pct}%)`} v={`− ${money(d.totals.discount, p.currency)}`} />}
          {d.totals.tax > 0 && <Row k={`${p.tax_label} (${p.tax_rate}%)`} v={money(d.totals.tax, p.currency)} />}
          <Row k={<span className="font-semibold">Total</span>} v={<span className="font-semibold">{money(d.totals.total, p.currency)}</span>} />
          {d.totals.monthly > 0 && <p className="pt-1 text-xs text-subtle">Includes recurring fees of {money(d.totals.monthly_after_discount, p.currency)} per month.</p>}
        </div>
      </Card>
      {p.timeline.length > 0 && (
        <Card>
          <CardHeader title="Timeline" />
          <ol className="divide-y divide-border">
            {p.timeline.map((t, i) => (
              <li key={i} className="flex gap-4 px-5 py-3 text-[13px]">
                <span className="w-40 shrink-0 font-medium">
                  {t.phase}
                  {t.duration && <span className="block text-xs font-normal text-subtle">{t.duration}</span>}
                </span>
                <span className="text-muted">{t.activities}</span>
              </li>
            ))}
          </ol>
        </Card>
      )}
      {p.milestones.length > 0 && (
        <Card>
          <CardHeader title="Payment milestones" />
          <ul className="divide-y divide-border">
            {p.milestones.map((m, i) => (
              <li key={i} className="flex justify-between px-5 py-2.5 text-[13px]">
                <span>{m.name}</span>
                <span className="tabular text-muted">
                  {m.percent}% · {money((d.totals.total * m.percent) / 100, p.currency)}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {p.terms && (
        <Card className="p-6">
          <h2 className="text-sm font-semibold">Terms</h2>
          <p className="mt-2 whitespace-pre-line text-[13px] leading-relaxed text-muted">{p.terms}</p>
        </Card>
      )}
      {d.allow_decision && (
        <Card className="p-6">
          {decision ? (
            <div className="space-y-3">
              <h2 className="text-sm font-semibold">{decision === "accept" ? "Accept this proposal" : "Decline this proposal"}</h2>
              <Field label="Your full name">
                <Input value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field label="Note" optional>
                <Textarea value={note} onChange={(e) => setNote(e.target.value)} />
              </Field>
              {err && <p className="text-xs text-err">{err}</p>}
              <div className="flex gap-2">
                <Button variant={decision === "accept" ? "primary" : "danger"} disabled={!name.trim()} loading={busy} onClick={submit}>
                  Confirm {decision === "accept" ? "acceptance" : "decline"}
                </Button>
                <Button variant="ghost" onClick={() => setDecision(null)}>
                  Back
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <p className="mr-auto text-[13.5px]">Ready to go ahead?</p>
              <Button variant="secondary" onClick={() => setDecision("reject")}>
                <XCircle className="size-4" /> Decline
              </Button>
              <Button variant="primary" onClick={() => setDecision("accept")}>
                <CheckCircle2 className="size-4" /> Accept proposal
              </Button>
            </div>
          )}
        </Card>
      )}
      {!d.allow_decision && ["sent", "viewed"].includes(p.status) && <Badge>Contact {d.brand.name} to accept this proposal.</Badge>}
    </>
  );
}

function Row({ k, v }: { k: React.ReactNode; v: React.ReactNode }) {
  return (
    <div className="flex justify-between">
      <span className="text-muted">{k}</span>
      <span className="tabular">{v}</span>
    </div>
  );
}
