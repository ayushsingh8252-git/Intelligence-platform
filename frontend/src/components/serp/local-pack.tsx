"use client";

import * as React from "react";
import Link from "next/link";
import { Skeleton } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useInvestigationSerp } from "@/lib/serp";
import { isNotRun, type SerpData } from "@/lib/serp-types";
import { SourceChip } from "./common";
import { LocalPackList } from "./serp-overview";

function Note({ children }: { children: React.ReactNode }) {
  return <p className="text-[12px] text-subtle">{children}</p>;
}

/** Google local-pack results collected during an investigation (for the Local & Maps page). */
export function LocalPackEvidence({ invId, ownName }: { invId: string; ownName?: string | null }) {
  const q = useInvestigationSerp(invId);
  if (q.isLoading) return <Skeleton className="h-16 w-full" />;
  if (q.error)
    return (
      <Note>
        Google local pack:{" "}
        {q.error instanceof ApiError && q.error.status === 404 ? "search-result data is not available on this server yet." : "could not be loaded."}
      </Note>
    );
  const d = q.data!;
  if (isNotRun(d.serp)) return <Note>Google local pack: not collected for this investigation (it ran before search-result collection).</Note>;
  const serp = d.serp as SerpData;
  if (serp.status === "unavailable") return <Note>Google local pack: unavailable. {serp.reason ?? ""}</Note>;
  const snap = (d.snapshots ?? []).find((s) => s.result?.local_pack?.length);
  if (!serp.local?.pack_present || !snap)
    return (
      <Note>
        Google showed no local pack for {serp.local?.queries?.length ? `“${serp.local.queries.slice(0, 2).join("”, “")}”` : "the local searches checked"}.
      </Note>
    );
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="text-[12.5px] font-medium">Google local pack for “{snap.result.query}”</div>
        <span className="text-[12px] text-muted">
          {serp.local.own_in_pack ? "You appear in it" : serp.local.own_in_pack === false ? "You are not in it" : ""}
        </span>
      </div>
      <LocalPackList items={snap.result.local_pack.slice(0, 5)} ownName={ownName} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SourceChip at={snap.result.fetched_at} cached={snap.result.cached} label="Fetched" />
        <Link href={`/investigations/${invId}?tab=search`} className="text-[12px] text-accent hover:underline">
          All search results →
        </Link>
      </div>
    </div>
  );
}
