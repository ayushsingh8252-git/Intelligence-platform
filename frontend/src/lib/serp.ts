"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { useWsKey } from "@/lib/session";
import type {
  InvestigationSerp,
  RankCheck,
  RankCheckResponse,
  RankKeyword,
  RankKeywordCreate,
  RankKeywordPatch,
  SerpUsage,
} from "@/lib/serp-types";

/** Don't hammer endpoints that answered 4xx (404 = not deployed / not found; 403 = no access). */
function retry(count: number, e: unknown) {
  if (e instanceof ApiError && e.status >= 400 && e.status < 500) return false;
  return count < 2;
}

export function isNotFound(e: unknown): boolean {
  return e instanceof ApiError && e.status === 404;
}

/** Lists may arrive bare or wrapped ({items|keywords|checks: [...]}); accept both. */
function listOf<T>(data: unknown, ...keys: string[]): T[] {
  if (Array.isArray(data)) return data as T[];
  if (data && typeof data === "object") {
    for (const k of [...keys, "items", "results", "data"]) {
      const v = (data as Record<string, unknown>)[k];
      if (Array.isArray(v)) return v as T[];
    }
  }
  return [];
}

/* ------------------------------------------------------------------ investigation SERP */
export function useInvestigationSerp(invId: string | null | undefined, opts: { live?: boolean } = {}) {
  return useQuery({
    queryKey: useWsKey("inv-serp", invId),
    queryFn: () => api<InvestigationSerp>(`/investigations/${invId}/serp`),
    enabled: !!invId,
    retry,
    staleTime: 30_000,
    refetchInterval: opts.live ? 8000 : false,
  });
}

/* ------------------------------------------------------------------ usage */
export function useSerpUsage() {
  return useQuery({
    queryKey: useWsKey("serp-usage"),
    queryFn: () => api<SerpUsage>("/serp/usage"),
    retry,
    staleTime: 30_000,
  });
}

/* ------------------------------------------------------------------ rank tracker */
export function useRankKeywords(filters: { client_id?: string; domain?: string } = {}) {
  const p = new URLSearchParams();
  if (filters.client_id) p.set("client_id", filters.client_id);
  if (filters.domain) p.set("domain", filters.domain);
  const qs = p.toString();
  return useQuery({
    queryKey: useWsKey("rank-keywords", qs),
    queryFn: async () => listOf<RankKeyword>(await api<unknown>(`/rank-tracker/keywords${qs ? `?${qs}` : ""}`), "keywords"),
    retry,
  });
}

export function useRankHistory(id: string | null) {
  return useQuery({
    queryKey: useWsKey("rank-history", id),
    queryFn: async () => listOf<RankCheck>(await api<unknown>(`/rank-tracker/keywords/${id}/history`), "checks", "history"),
    enabled: !!id,
    retry,
  });
}

function useInvalidateRank() {
  const qc = useQueryClient();
  const base = useWsKey();
  return () =>
    qc.invalidateQueries({
      predicate: (q) => q.queryKey[0] === base[0] && (q.queryKey[1] === "rank-keywords" || q.queryKey[1] === "rank-history" || q.queryKey[1] === "serp-usage"),
    });
}

export function useAddRankKeyword() {
  const inv = useInvalidateRank();
  return useMutation({
    mutationFn: (body: RankKeywordCreate) => api<RankKeyword>("/rank-tracker/keywords", { method: "POST", body }),
    onSuccess: inv,
  });
}

export function useUpdateRankKeyword() {
  const inv = useInvalidateRank();
  return useMutation({
    mutationFn: ({ id, ...body }: RankKeywordPatch & { id: string }) => api<RankKeyword>(`/rank-tracker/keywords/${id}`, { method: "PATCH", body }),
    onSuccess: inv,
  });
}

export function useDeleteRankKeyword() {
  const inv = useInvalidateRank();
  return useMutation({
    mutationFn: (id: string) => api(`/rank-tracker/keywords/${id}`, { method: "DELETE" }),
    onSuccess: inv,
  });
}

/** Normalizes the check response: a bare RankCheck, {check}, or {status, reason} when nothing could run. */
export function normalizeCheck(r: unknown): RankCheckResponse {
  if (r && typeof r === "object") {
    const o = r as Record<string, unknown>;
    if ("checked_at" in o && "keyword_id" in o) return { check: o as unknown as RankCheck };
    return o as RankCheckResponse;
  }
  return {};
}

export function useCheckRankKeyword() {
  const inv = useInvalidateRank();
  return useMutation({
    mutationFn: async (id: string) => normalizeCheck(await api<unknown>(`/rank-tracker/keywords/${id}/check`, { method: "POST" })),
    onSettled: inv,
  });
}
