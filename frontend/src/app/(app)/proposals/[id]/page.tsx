"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, Check, Download, Pencil, Plus, Share2, Trash2, X } from "lucide-react";
import { api, downloadFile, errorMessage } from "@/lib/api";
import { PRICING_MODEL, date, money } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Proposal, ProposalItem, Service, ShareLinkRow, Totals } from "@/lib/types";
import {
  Badge,
  Button,
  Callout,
  Card,
  CardHeader,
  ConfirmButton,
  ErrorState,
  Field,
  Input,
  KV,
  LoadingBlock,
  Modal,
  Select,
  StatusBadge,
  Table,
  Td,
  Textarea,
  Th,
} from "@/components/ui";
import { ShareModal } from "@/components/share";

interface Detail {
  proposal: Proposal;
  items: ProposalItem[];
  totals: Totals;
  shares: ShareLinkRow[];
}

function ListEditor({ value, onChange, placeholder }: { value: string[]; onChange: (v: string[]) => void; placeholder: string }) {
  return (
    <div className="space-y-2">
      {value.map((v, i) => (
        <div key={i} className="flex gap-2">
          <Input value={v} onChange={(e) => onChange(value.map((x, j) => (j === i ? e.target.value : x)))} />
          <Button size="sm" variant="ghost" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="Remove">
            <X className="size-3.5" />
          </Button>
        </div>
      ))}
      <Button size="sm" variant="ghost" onClick={() => onChange([...value, ""])}>
        <Plus className="size-3.5" /> {placeholder}
      </Button>
    </div>
  );
}

export default function ProposalBuilder() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const key = useWsKey("proposal", id);
  const q = useQuery({ queryKey: key, queryFn: () => api<Detail>(`/proposals/${id}`) });
  const services = useQuery({ queryKey: useWsKey("services"), queryFn: () => api<Service[]>("/services") });
  const [draft, setDraft] = React.useState<Partial<Proposal> | null>(null);
  const [item, setItem] = React.useState<Partial<ProposalItem> | null>(null);
  const [share, setShare] = React.useState(false);
  const [decide, setDecide] = React.useState<null | "accepted" | "rejected">(null);
  const [note, setNote] = React.useState("");

  React.useEffect(() => {
    if (q.data && !draft) setDraft(q.data.proposal);
  }, [q.data, draft]);

  const onOk = (d: Detail) => {
    qc.setQueryData(key, d);
    qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("proposals") });
  };
  const save = useMutation({
    mutationFn: () => {
      const p = draft!;
      return api<Detail>(`/proposals/${id}`, {
        method: "PATCH",
        body: {
          title: p.title,
          discount_pct: Number(p.discount_pct ?? 0),
          tax_rate: Number(p.tax_rate ?? 0),
          tax_label: p.tax_label,
          validity_days: Number(p.validity_days ?? 30),
          overview: p.overview,
          investigation_summary: p.investigation_summary,
          problems: (p.problems ?? []).filter((x) => x.trim()),
          opportunities: (p.opportunities ?? []).filter((x) => x.trim()),
          timeline: p.timeline,
          milestones: (p.milestones ?? []).map((m) => ({ ...m, percent: Number(m.percent) })),
          terms: p.terms,
          next_steps: p.next_steps,
          client_info: p.client_info,
        },
      });
    },
    onSuccess: (d) => {
      onOk(d);
      setDraft(d.proposal);
      toast.success("Proposal saved");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const saveItem = useMutation({
    mutationFn: (it: Partial<ProposalItem>) => {
      const body = {
        service_id: it.service_id || null,
        name: it.name,
        description: it.description || null,
        scope: it.scope || null,
        deliverables: it.deliverables ?? [],
        quantity: Number(it.quantity ?? 1),
        unit_price: Number(it.unit_price ?? 0),
        pricing_model: it.pricing_model ?? "one_time",
        delivery_time: it.delivery_time || null,
        maintenance_fee: it.maintenance_fee ? Number(it.maintenance_fee) : null,
        rationale: it.rationale || null,
      };
      return it.id
        ? api<Detail>(`/proposals/${id}/items/${it.id}`, { method: "PATCH", body })
        : api<Detail>(`/proposals/${id}/items`, { method: "POST", body });
    },
    onSuccess: (d) => {
      onOk(d);
      setItem(null);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const delItem = useMutation({
    mutationFn: (iid: string) => api<Detail>(`/proposals/${id}/items/${iid}`, { method: "DELETE" }),
    onSuccess: onOk,
    onError: (e) => toast.error(errorMessage(e)),
  });
  const setStatus = useMutation({
    mutationFn: (s: { status: string; note?: string }) => api<Detail>(`/proposals/${id}/status`, { method: "POST", body: s }),
    onSuccess: (d) => {
      onOk(d);
      setDraft(d.proposal);
      setDecide(null);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const del = useMutation({
    mutationFn: () => api(`/proposals/${id}`, { method: "DELETE" }),
    onSuccess: () => router.replace("/proposals"),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const [pdfBusy, setPdfBusy] = React.useState(false);

  if (q.isLoading || !draft) return q.error ? <ErrorState error={q.error} /> : <LoadingBlock rows={8} />;
  const d = q.data!;
  const p = d.proposal;
  const locked = ["accepted", "rejected"].includes(p.status);
  const dirty = JSON.stringify(draft) !== JSON.stringify(p);
  const msTotal = (draft.milestones ?? []).reduce((s, m) => s + Number(m.percent || 0), 0);
  const set = (k: keyof Proposal, v: unknown) => setDraft({ ...draft, [k]: v });
  const cur = p.currency;

  return (
    <div>
      <Link href="/proposals" className="mb-1.5 inline-flex items-center gap-1 text-xs text-subtle hover:text-fg">
        <ArrowLeft className="size-3" /> Proposals
      </Link>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            <h1 className="text-[22px] font-semibold tracking-tight">{p.title}</h1>
            <StatusBadge kind="proposal" status={p.status} />
          </div>
          <p className="mt-1 text-[13px] text-muted">
            {p.number} · for {p.client_info?.name} · created {date(p.created_at)}
            {p.sent_at && ` · sent ${date(p.sent_at)}`}
            {p.viewed_at && ` · first viewed ${date(p.viewed_at, true)}`}
            {p.decided_at && ` · decided ${date(p.decided_at, true)}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {!locked && dirty && (
            <Button variant="primary" loading={save.isPending} disabled={!!draft.milestones?.length && Math.abs(msTotal - 100) > 0.01} onClick={() => save.mutate()}>
              Save changes
            </Button>
          )}
          <Button
            variant="secondary"
            loading={pdfBusy}
            onClick={async () => {
              setPdfBusy(true);
              try {
                await downloadFile(`/proposals/${id}/pdf`, `${p.number}.pdf`);
              } catch (e) {
                toast.error(errorMessage(e));
              } finally {
                setPdfBusy(false);
              }
            }}
          >
            <Download className="size-3.5" /> PDF
          </Button>
          <Button variant="secondary" onClick={() => setShare(true)} disabled={dirty}>
            <Share2 className="size-3.5" /> Share
          </Button>
          {p.status === "draft" && (
            <Button variant="secondary" onClick={() => setStatus.mutate({ status: "sent" })}>
              Mark as sent
            </Button>
          )}
          {["sent", "viewed"].includes(p.status) && (
            <>
              <Button variant="secondary" onClick={() => setDecide("accepted")}>
                <Check className="size-3.5" /> Accepted
              </Button>
              <Button variant="secondary" onClick={() => setDecide("rejected")}>
                <X className="size-3.5" /> Rejected
              </Button>
            </>
          )}
          <ConfirmButton title="Delete this proposal?" onConfirm={() => del.mutateAsync()} size="md">
            <Trash2 className="size-4" />
          </ConfirmButton>
        </div>
      </div>
      {dirty && <Callout tone="info" className="mb-4">You have unsaved changes. Save before sharing or downloading so the PDF reflects them.</Callout>}
      {p.decision_note && (
        <Callout tone={p.status === "accepted" ? "ok" : "warn"} title={`Proposal ${p.status}`} className="mb-4">
          {p.decision_note}
        </Callout>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
        <div className="space-y-5">
          <Card className="space-y-4 p-5">
            <Field label="Title">
              <Input value={draft.title ?? ""} onChange={(e) => set("title", e.target.value)} disabled={locked} />
            </Field>
            <Field label="Client overview">
              <Textarea value={draft.overview ?? ""} onChange={(e) => set("overview", e.target.value)} disabled={locked} />
            </Field>
            <Field label="Investigation summary" hint="Keep it evidence-based. Never promise rankings, traffic or revenue.">
              <Textarea value={draft.investigation_summary ?? ""} onChange={(e) => set("investigation_summary", e.target.value)} disabled={locked} className="min-h-[110px]" />
            </Field>
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Problems found">
                <ListEditor value={draft.problems ?? []} onChange={(v) => set("problems", v)} placeholder="Add problem" />
              </Field>
              <Field label="Opportunities">
                <ListEditor value={draft.opportunities ?? []} onChange={(v) => set("opportunities", v)} placeholder="Add opportunity" />
              </Field>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Services & pricing"
              description="Matched from your catalogue to the investigation's findings"
              action={
                !locked && (
                  <Button size="sm" variant="secondary" onClick={() => setItem({ quantity: 1, pricing_model: "one_time" })}>
                    <Plus className="size-3.5" /> Add line item
                  </Button>
                )
              }
            />
            <Table>
              <thead>
                <tr>
                  <Th>Service</Th>
                  <Th>Model</Th>
                  <Th className="text-right">Qty</Th>
                  <Th className="text-right">Unit price</Th>
                  <Th className="text-right">Amount</Th>
                  <Th />
                </tr>
              </thead>
              <tbody>
                {d.items.map((it) => (
                  <tr key={it.id}>
                    <Td className="max-w-[360px]">
                      <div className="font-medium">{it.name}</div>
                      {it.rationale && <div className="mt-0.5 line-clamp-2 text-[11.5px] text-muted">{it.rationale}</div>}
                      {it.related_finding_ids.length > 0 && <div className="text-[11px] text-subtle">Addresses {it.related_finding_ids.length} finding(s)</div>}
                    </Td>
                    <Td className="text-muted">{PRICING_MODEL[it.pricing_model] ?? it.pricing_model}</Td>
                    <Td className="tabular text-right">{it.quantity}</Td>
                    <Td className="tabular text-right">{money(it.unit_price, cur)}</Td>
                    <Td className="tabular text-right font-medium">{money(it.unit_price * it.quantity, cur)}</Td>
                    <Td className="text-right">
                      {!locked && (
                        <span className="flex justify-end gap-1">
                          <Button size="xs" variant="ghost" onClick={() => setItem(it)} aria-label="Edit">
                            <Pencil className="size-3.5" />
                          </Button>
                          <Button size="xs" variant="ghost" onClick={() => delItem.mutate(it.id)} aria-label="Remove">
                            <Trash2 className="size-3.5" />
                          </Button>
                        </span>
                      )}
                    </Td>
                  </tr>
                ))}
                {!d.items.length && (
                  <tr>
                    <Td colSpan={6} className="py-8 text-center text-xs text-subtle">
                      No services matched. Add line items from your catalogue.
                    </Td>
                  </tr>
                )}
              </tbody>
            </Table>
          </Card>

          <Card className="space-y-5 p-5">
            <div>
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-sm font-semibold">Payment milestones</h3>
                <Badge tone={Math.abs(msTotal - 100) < 0.01 ? "ok" : "err"}>{msTotal}% of 100%</Badge>
              </div>
              <div className="space-y-2">
                {(draft.milestones ?? []).map((m, i) => (
                  <div key={i} className="grid grid-cols-[1fr_90px_1fr_auto] gap-2">
                    <Input value={m.name} disabled={locked} onChange={(e) => set("milestones", draft.milestones!.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
                    <Input
                      type="number"
                      value={m.percent}
                      disabled={locked}
                      onChange={(e) => set("milestones", draft.milestones!.map((x, j) => (j === i ? { ...x, percent: Number(e.target.value) } : x)))}
                    />
                    <Input value={m.due ?? ""} placeholder="When" disabled={locked} onChange={(e) => set("milestones", draft.milestones!.map((x, j) => (j === i ? { ...x, due: e.target.value } : x)))} />
                    <Button size="sm" variant="ghost" disabled={locked} onClick={() => set("milestones", draft.milestones!.filter((_, j) => j !== i))} aria-label="Remove">
                      <X className="size-3.5" />
                    </Button>
                  </div>
                ))}
                {!locked && (
                  <Button size="sm" variant="ghost" onClick={() => set("milestones", [...(draft.milestones ?? []), { name: "", percent: 0, due: "" }])}>
                    <Plus className="size-3.5" /> Add milestone
                  </Button>
                )}
              </div>
            </div>
            <div>
              <h3 className="mb-2 text-sm font-semibold">Timeline</h3>
              <div className="space-y-2">
                {(draft.timeline ?? []).map((t, i) => (
                  <div key={i} className="grid grid-cols-[140px_1fr_auto] gap-2">
                    <Input value={t.phase} disabled={locked} onChange={(e) => set("timeline", draft.timeline!.map((x, j) => (j === i ? { ...x, phase: e.target.value } : x)))} />
                    <Input value={t.activities} disabled={locked} onChange={(e) => set("timeline", draft.timeline!.map((x, j) => (j === i ? { ...x, activities: e.target.value } : x)))} />
                    <Button size="sm" variant="ghost" disabled={locked} onClick={() => set("timeline", draft.timeline!.filter((_, j) => j !== i))} aria-label="Remove">
                      <X className="size-3.5" />
                    </Button>
                  </div>
                ))}
                {!locked && (
                  <Button size="sm" variant="ghost" onClick={() => set("timeline", [...(draft.timeline ?? []), { phase: "", activities: "" }])}>
                    <Plus className="size-3.5" /> Add phase
                  </Button>
                )}
              </div>
            </div>
            <Field label="Terms">
              <Textarea value={draft.terms ?? ""} onChange={(e) => set("terms", e.target.value)} disabled={locked} className="min-h-[120px]" />
            </Field>
            <Field label="Next steps">
              <Textarea value={draft.next_steps ?? ""} onChange={(e) => set("next_steps", e.target.value)} disabled={locked} />
            </Field>
          </Card>
        </div>

        <div className="space-y-4 xl:sticky xl:top-4 xl:self-start">
          <Card className="p-5">
            <h3 className="mb-3 text-sm font-semibold">Totals</h3>
            <div className="divide-y divide-border">
              <KV k="One-time" v={money(d.totals.one_time, cur)} />
              <KV k="Monthly" v={money(d.totals.monthly, cur)} />
              <KV k="Subtotal" v={money(d.totals.subtotal, cur)} />
              <KV k={`Discount (${p.discount_pct}%)`} v={`− ${money(d.totals.discount, cur)}`} />
              <KV k={`${p.tax_label || "Tax"} (${p.tax_rate}%)`} v={money(d.totals.tax, cur)} />
              <div className="flex items-center justify-between py-2 text-sm font-semibold">
                <span>Total</span>
                <span className="tabular">{money(d.totals.total, cur)}</span>
              </div>
              {d.totals.maintenance > 0 && <KV k="Maintenance (monthly, separate)" v={money(d.totals.maintenance, cur)} />}
            </div>
            <div className="mt-4 grid grid-cols-2 gap-3">
              <Field label="Discount %">
                <Input type="number" min={0} max={100} value={draft.discount_pct ?? 0} disabled={locked} onChange={(e) => set("discount_pct", e.target.value)} />
              </Field>
              <Field label="Tax %">
                <Input type="number" min={0} max={100} value={draft.tax_rate ?? 0} disabled={locked} onChange={(e) => set("tax_rate", e.target.value)} />
              </Field>
              <Field label="Tax label">
                <Input value={draft.tax_label ?? ""} disabled={locked} onChange={(e) => set("tax_label", e.target.value)} />
              </Field>
              <Field label="Valid (days)">
                <Input type="number" min={1} max={365} value={draft.validity_days ?? 30} disabled={locked} onChange={(e) => set("validity_days", e.target.value)} />
              </Field>
            </div>
            <p className="mt-2 text-[11px] text-subtle">Totals update after you save. Valid until {date(p.valid_until)}.</p>
          </Card>
          <Card className="p-5">
            <h3 className="mb-2 text-sm font-semibold">Share links</h3>
            {d.shares.length ? (
              <ul className="space-y-1.5 text-[12px]">
                {d.shares.map((s) => (
                  <li key={s.id} className="flex items-center justify-between">
                    <span className="font-mono">…{s.token_hint}</span>
                    <span className="text-subtle">
                      {s.revoked_at ? "revoked" : `${s.view_count} views`} · exp. {date(s.expires_at)}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-subtle">Not shared yet.</p>
            )}
            {p.investigation_id && (
              <Link href={`/investigations/${p.investigation_id}`} className="mt-3 block text-xs text-accent hover:underline">
                View source investigation →
              </Link>
            )}
          </Card>
        </div>
      </div>

      <ShareModal open={share} onClose={() => setShare(false)} resourceType="proposal" resourceId={id} title={p.title} />

      <Modal
        open={!!decide}
        onClose={() => setDecide(null)}
        title={`Record proposal as ${decide}`}
        description="Use this when the client told you directly. Decisions made through a share link are recorded automatically."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDecide(null)}>
              Cancel
            </Button>
            <Button variant="primary" loading={setStatus.isPending} onClick={() => setStatus.mutate({ status: decide!, note })}>
              Record
            </Button>
          </>
        }
      >
        <Field label="Note" optional>
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </Modal>

      <Modal
        open={!!item}
        onClose={() => setItem(null)}
        title={item?.id ? "Edit line item" : "Add line item"}
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setItem(null)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!item?.name?.trim()} loading={saveItem.isPending} onClick={() => item && saveItem.mutate(item)}>
              Save
            </Button>
          </>
        }
      >
        {item && (
          <div className="grid gap-4 sm:grid-cols-2">
            {!item.id && (
              <Field label="From catalogue" className="sm:col-span-2" hint="Fills the line from your service catalogue.">
                <Select
                  value={item.service_id ?? ""}
                  onChange={(e) => {
                    const s = services.data?.find((x) => x.id === e.target.value);
                    if (!s) return setItem({ ...item, service_id: null });
                    setItem({
                      ...item,
                      service_id: s.id,
                      name: s.name,
                      description: s.description,
                      scope: s.scope,
                      deliverables: s.deliverables,
                      unit_price: s.base_price,
                      pricing_model: s.pricing_model,
                      delivery_time: s.delivery_time,
                      maintenance_fee: s.maintenance_fee,
                    });
                  }}
                >
                  <option value="">Custom line item</option>
                  {(services.data ?? [])
                    .filter((s) => s.is_active)
                    .map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} — {money(s.base_price, cur)}
                        {s.is_sample ? " (sample price)" : ""}
                      </option>
                    ))}
                </Select>
              </Field>
            )}
            <Field label="Name" className="sm:col-span-2">
              <Input value={item.name ?? ""} onChange={(e) => setItem({ ...item, name: e.target.value })} />
            </Field>
            <Field label="Quantity">
              <Input type="number" min={0.01} step="any" value={item.quantity ?? 1} onChange={(e) => setItem({ ...item, quantity: e.target.value as unknown as number })} />
            </Field>
            <Field label={`Unit price (${cur})`}>
              <Input type="number" min={0} value={item.unit_price ?? ""} onChange={(e) => setItem({ ...item, unit_price: e.target.value as unknown as number })} />
            </Field>
            <Field label="Pricing model">
              <Select value={item.pricing_model ?? "one_time"} onChange={(e) => setItem({ ...item, pricing_model: e.target.value })}>
                {Object.entries(PRICING_MODEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Delivery time" optional>
              <Input value={item.delivery_time ?? ""} onChange={(e) => setItem({ ...item, delivery_time: e.target.value })} />
            </Field>
            <Field label="Why this service" optional className="sm:col-span-2">
              <Textarea value={item.rationale ?? ""} onChange={(e) => setItem({ ...item, rationale: e.target.value })} />
            </Field>
            <Field label="Scope" optional className="sm:col-span-2">
              <Textarea value={item.scope ?? ""} onChange={(e) => setItem({ ...item, scope: e.target.value })} />
            </Field>
          </div>
        )}
      </Modal>
    </div>
  );
}
