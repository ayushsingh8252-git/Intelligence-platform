"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Check, MapPin, X } from "lucide-react";
import { api } from "@/lib/api";
import { date } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import { LocalPackEvidence } from "@/components/serp/local-pack";
import { Card, CardHeader, EmptyState, ErrorState, KV, LoadingBlock, PageHeader, Unavailable } from "@/components/ui";

const PointsMap = dynamic(() => import("@/components/map"), { ssr: false, loading: () => <div className="h-[380px] animate-pulse rounded-lg bg-bg-muted" /> });

interface LocalRow {
  investigation_id: string;
  business_name: string;
  url: string;
  city: string | null;
  created_at: string;
  location: { lat: number; lng: number; display_name?: string; precision?: string; source?: string } | null;
  phones: Record<string, string[]> | null;
  schema_addresses: unknown[] | null;
  local_business_markup: boolean | null;
  maps_embed: boolean;
  places: { name: string; rating?: number; review_count?: number; address?: string }[] | null;
  unavailable: Record<string, { reason?: string; detail?: string } | string> | null;
  local_findings: number;
}

export default function LocalPage() {
  const q = useQuery({ queryKey: useWsKey("local"), queryFn: () => api<LocalRow[]>("/local") });
  // newest investigation per business
  const rows = React.useMemo(() => {
    const seen = new Set<string>();
    return (q.data ?? []).filter((r) => (seen.has(r.business_name) ? false : (seen.add(r.business_name), true)));
  }, [q.data]);
  const points = rows.filter((r) => r.location).map((r) => ({ id: r.investigation_id, lat: r.location!.lat, lng: r.location!.lng, label: r.business_name, detail: r.location!.display_name, primary: true }));
  return (
    <div>
      <PageHeader
        title="Local & Maps"
        description="NAP consistency, LocalBusiness markup, map embeds and location coverage from each client's latest investigation."
      />
      {q.isLoading ? (
        <LoadingBlock rows={6} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !rows.length ? (
        <Card>
          <EmptyState icon={MapPin} title="No local data yet" description="Run an investigation with the Local SEO & Maps module." />
        </Card>
      ) : (
        <div className="space-y-5">
          <Card>
            <CardHeader title="Client locations" description="Geocoded with OpenStreetMap Nominatim from the brief and on-site address" />
            <div className="p-5">
              {points.length ? <PointsMap points={points} height={380} /> : <Unavailable title="No locations could be geocoded" />}
            </div>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            {rows.map((r) => {
              const phones = Object.keys(r.phones ?? {});
              const placesUnavailable = r.unavailable?.google_places;
              const gbpUnavailable = r.unavailable?.google_business_profile;
              return (
                <Card key={r.investigation_id}>
                  <CardHeader
                    title={r.business_name}
                    description={`${r.city ?? ""} · investigated ${date(r.created_at)}`}
                    action={
                      <Link href={`/investigations/${r.investigation_id}?tab=findings`} className="text-xs text-accent hover:underline">
                        {r.local_findings} local findings →
                      </Link>
                    }
                  />
                  <div className="divide-y divide-border px-5 py-2">
                    <KV
                      k="LocalBusiness markup"
                      v={r.local_business_markup ? <Check className="ml-auto size-4 text-ok" /> : <span className="inline-flex items-center gap-1 text-err"><X className="size-4" /> missing</span>}
                    />
                    <KV k="Map embed on site" v={r.maps_embed ? "Yes" : "No"} />
                    <KV k="Phone numbers published" v={phones.length ? `${phones.length} distinct` : "None found"} />
                    <KV k="Addresses in schema" v={r.schema_addresses?.length ?? 0} />
                    <KV k="Geocode" v={r.location ? `${r.location.precision ?? ""} via ${r.location.source ?? "OSM"}` : "Not found"} />
                  </div>
                  <div className="border-t border-border p-4">
                    <LocalPackEvidence invId={r.investigation_id} ownName={r.business_name} />
                  </div>
                  <div className="space-y-2 border-t border-border p-4">
                    {r.places?.length ? (
                      <div className="text-[12.5px]">
                        <div className="mb-1 font-medium">Google Places matches</div>
                        {r.places.slice(0, 5).map((p) => (
                          <div key={p.name} className="flex justify-between text-muted">
                            <span>{p.name}</span>
                            <span>{p.rating ? `${p.rating}★ (${p.review_count ?? 0} reviews)` : "—"}</span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      placesUnavailable && (
                        <Unavailable
                          title="Ratings, reviews and nearby competitors: not connected"
                          detail="Add a Google Places API key in Settings → Integrations to measure these. Nothing is estimated."
                        />
                      )
                    )}
                    {gbpUnavailable && (
                      <p className="text-[12px] text-subtle">Google Business Profile completeness requires owner authorisation.</p>
                    )}
                  </div>
                </Card>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
