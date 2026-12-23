/**
 * Types mirroring the SERP / keyword / rank-tracker API contract.
 * Everything here is observed search-result data (SerpApi, Google engine). Nothing is estimated:
 * search volume is always null and comes with a note explaining why.
 */

export const SERP_SOURCE = "SerpApi · Google";

/* ------------------------------------------------------------------ SerpResult (normalized snapshot) */
export interface SerpOrganic {
  position: number;
  title: string;
  link: string;
  domain: string;
  displayed_link: string | null;
  snippet: string | null;
}

export interface SerpLocalPackItem {
  position: number;
  title: string;
  address: string | null;
  rating: number | null;
  reviews: number | null;
  type: string | null;
  website: string | null;
  phone: string | null;
}

export interface SerpFeaturedSnippet {
  type: string;
  title: string | null;
  link: string | null;
  domain: string | null;
  snippet: string | null;
}

export interface SerpPeopleAlsoAsk {
  question: string;
  snippet: string | null;
  link: string | null;
  domain: string | null;
}

export interface SerpResult {
  query: string;
  engine: "google";
  gl: string;
  hl: string;
  location: string | null;
  fetched_at: string;
  cached: boolean;
  source: string;
  snapshot_id: string | null;
  organic: SerpOrganic[];
  local_pack: SerpLocalPackItem[];
  featured_snippet: SerpFeaturedSnippet | null;
  people_also_ask: SerpPeopleAlsoAsk[];
  related_searches: string[];
  features: string[];
  total_results: number | null;
}

/* ------------------------------------------------------------------ audit-side outputs */
export type DataStatus = "available" | "unavailable";
export interface NotRun {
  status: "not_run";
  reason?: string | null;
}

export type QueryKind = "service" | "brand" | "local" | "question";

export interface SerpQuerySummary {
  query: string;
  kind: QueryKind;
  location: string | null;
  fetched_at: string;
  cached: boolean;
  snapshot_id: string | null;
  own_position: number | null;
  own_url: string | null;
  organic_count: number;
  features: string[];
  /** the site service this query was planned from, when there is one */
  service?: string | null;
}

export interface SerpData {
  status: DataStatus;
  reason: string | null;
  source: string;
  collected_at: string | null;
  credits_used: number;
  cache_hits: number;
  gl: string;
  hl: string;
  location: string | null;
  queries: SerpQuerySummary[];
  local: { queries: string[]; pack_present: boolean; own_in_pack: boolean | null };
  note?: string | null;
  /** searches that could not run (budget, timeout…), with a user-safe reason */
  failed_queries?: { query: string; reason: string }[];
}

export type Intent = "commercial" | "informational" | "navigational" | "transactional" | "local";
export type KeywordSource = "people_also_ask" | "related_search" | "serp_title" | "site_service";
export type Opportunity = "high" | "medium" | "low";

export interface KeywordRow {
  keyword: string;
  intent: Intent;
  source: KeywordSource;
  query: string;
  long_tail: boolean;
  observed: {
    ranking_domains: string[];
    directories: number;
    own_position: number | null;
    features: string[];
  };
  opportunity: Opportunity;
  opportunity_reason: string;
  volume: null;
  volume_note: string;
}

export type EvidenceType = "people_also_ask" | "related_search" | "featured_snippet" | "competitor_title";

export interface ContentOpportunity {
  title: string;
  rationale: string;
  format: "faq" | "guide" | "service_page" | "comparison" | "location_page";
  evidence: { type: EvidenceType; text: string; query: string; url: string | null }[];
}

export interface KeywordsData {
  status: DataStatus;
  reason: string | null;
  keywords: KeywordRow[];
  content_opportunities: ContentOpportunity[];
  source?: string;
  collected_at?: string | null;
  note?: string | null;
}

export interface SharedQuery {
  query: string;
  position: number | null;
  url: string | null;
}

export interface SerpCompetitor {
  id: string;
  name: string;
  domain: string;
  website: string | null;
  source: string;
  relevance: number | null;
  confidence: number | null;
  classification: "direct" | "indirect" | null;
  reason: string | null;
  shared_queries: SharedQuery[];
  collected_at: string | null;
}

/** `Competitor.evidence` when `Competitor.source === "serp"`. */
export interface CompetitorSerpEvidence {
  type: "serp";
  relevance: number;
  confidence: number;
  classification: "direct" | "indirect";
  reason: string;
  shared_queries: SharedQuery[];
  source: string;
  collected_at: string;
}

export interface SerpSnapshotRow {
  id: string;
  query: string;
  location: string | null;
  fetched_at: string;
  cached: boolean;
  result: SerpResult;
}

export interface InvestigationSerp {
  serp: SerpData | NotRun;
  keywords: KeywordsData | NotRun;
  competitors: SerpCompetitor[];
  snapshots: SerpSnapshotRow[];
}

/* ------------------------------------------------------------------ usage */
export interface SerpAccount {
  plan_name?: string | null;
  searches_per_month?: number | null;
  total_searches_left?: number | null;
  this_month_usage?: number | null;
  account_rate_limit_per_hour?: number | null;
  /** when account.json was last read (it is cached for a few minutes) */
  checked_at?: string | null;
}

export interface SerpUsage {
  enabled: boolean;
  configured: boolean;
  account: SerpAccount | null;
  /** user-safe reason when account.json could not be read */
  account_error?: string | null;
  today: { used: number; budget: number };
  month: { live_calls: number; cache_hits: number; errors: number; budget_blocked?: number };
  per_audit_cap: { quick: number; standard: number; deep: number };
  monthly_reserve?: number | null;
  cache_ttl_hours?: number | null;
  recent: {
    created_at: string;
    purpose: string | null;
    status: string;
    investigation_id: string | null;
    agent_key: string | null;
    error?: string | null;
    latency_ms?: number | null;
  }[];
}

/* ------------------------------------------------------------------ rank tracker */
export interface RankKeyword {
  id: string;
  workspace_id?: string;
  client_id: string | null;
  domain: string;
  keyword: string;
  target_url: string | null;
  location: string | null;
  gl: string;
  hl: string;
  active: boolean;
  interval_days: number;
  next_check_at: string | null;
  last_checked_at: string | null;
  last_position: number | null;
  previous_position: number | null;
  last_url: string | null;
  change?: number | null;
  /** "not_checked" | "not_in_top_100" | "ranked" */
  state?: string | null;
  /** how many results each check reads (a position beyond this is "not in top N") */
  checked_depth?: number | null;
  created_by?: string | null;
  created_at: string;
}

export interface RankCheck {
  id: string;
  keyword_id: string;
  workspace_id?: string;
  /** null = the domain was not found in the results checked */
  position: number | null;
  url: string | null;
  checked_at: string;
  location: string | null;
  gl: string;
  hl: string;
  snapshot_id: string | null;
  error: string | null;
  /** "error" | "ranked" | "not_in_top_100" */
  state?: string | null;
}

export interface RankKeywordCreate {
  domain: string;
  keyword: string;
  target_url?: string | null;
  location?: string | null;
  gl?: string | null;
  hl?: string | null;
  client_id?: string | null;
  interval_days?: number;
}

export interface RankKeywordPatch {
  active?: boolean;
  interval_days?: number;
  target_url?: string | null;
}

/** POST /rank-tracker/keywords/{id}/check returns the new check, or a reason when no check could run. */
export interface RankCheckResponse {
  check?: RankCheck | null;
  keyword?: RankKeyword | null;
  /** true when Google results came from the 24 h cache (no search credit used) */
  cached?: boolean;
  /** user-safe explanation, e.g. why no new data point was recorded */
  note?: string | null;
  status?: string | null;
  reason?: string | null;
}

export function isNotRun(x: { status: string } | null | undefined): x is NotRun {
  return !x || x.status === "not_run";
}
