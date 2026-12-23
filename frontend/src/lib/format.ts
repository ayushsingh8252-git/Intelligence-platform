import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const AGENT_META: Record<string, { name: string; short: string; role: string }> = {
  orchestrator: { name: "Orchestrator", short: "ORC", role: "Plans, delegates, validates and coordinates" },
  crawler: { name: "Site Crawler & Browser", short: "CRW", role: "Crawls pages and drives the real browser" },
  technical: { name: "Technical SEO", short: "TEC", role: "Crawlability, indexability, metadata, performance" },
  content: { name: "On-page & Content", short: "CON", role: "Intent, service pages, content gaps" },
  aeo: { name: "AEO", short: "AEO", role: "Answer coverage, FAQs, question structure" },
  geo: { name: "GEO", short: "GEO", role: "Entity clarity, citations, AI accessibility" },
  local: { name: "Local SEO & Maps", short: "LOC", role: "NAP, location pages, local signals" },
  competitor: { name: "Competitor Intelligence", short: "CMP", role: "Discovers and compares competitors" },
  serp: { name: "SERP Intelligence", short: "SRP", role: "Google results for the site's services, via SerpApi" },
  keywords: { name: "Keyword Research", short: "KWR", role: "Search intent, questions and content opportunities" },
  conversion: { name: "Conversion Audit", short: "CVR", role: "CTAs, forms, trust, enquiry paths" },
  automation: { name: "AI Automation", short: "AUT", role: "Where AI automation creates value" },
  strategist: { name: "Growth Strategist", short: "STR", role: "Synthesis, prioritisation, roadmap" },
};

export const MODULE_LABELS: Record<string, { label: string; hint: string }> = {
  technical_seo: { label: "Technical SEO", hint: "Crawlability, indexability, redirects, metadata, Core Web Vitals" },
  onpage_seo: { label: "On-page SEO", hint: "Titles, headings, intent and service-page coverage" },
  content: { label: "Content", hint: "Thin pages, gaps, internal linking, freshness" },
  aeo: { label: "AEO", hint: "Answer engine readiness: FAQs, question coverage, structure" },
  geo: { label: "GEO", hint: "Generative engine readiness: entities, citations, AI crawler access" },
  ai_visibility: { label: "AI visibility signals", hint: "Grounded third-party mentions (full tracking in AI Visibility)" },
  local_seo: { label: "Local SEO & Maps", hint: "NAP consistency, LocalBusiness markup, location pages, maps" },
  competitors: { label: "Competitors", hint: "Discover and compare real competitors from search evidence" },
  serp: { label: "Google search results", hint: "Where the site ranks for its services, via SerpApi (uses search credits)" },
  keywords: { label: "Keyword research", hint: "Questions, related searches, intent and content opportunities from Google" },
  conversion: { label: "Conversion", hint: "CTAs, forms, trust signals and enquiry paths in a real browser" },
  automation: { label: "AI automation", hint: "Where automation could save time, priced from your catalogue" },
};

export const CATEGORY_LABELS: Record<string, string> = {
  technical_seo: "Technical SEO",
  performance: "Performance",
  security: "Security",
  onpage_seo: "On-page SEO",
  content: "Content",
  aeo: "AEO",
  geo: "GEO",
  local_seo: "Local SEO",
  competitor: "Competitors",
  conversion: "Conversion",
  automation: "Automation",
};

export const AREA_LABELS: Record<string, string> = {
  technical: "Technical",
  onpage_content: "On-page & content",
  aeo: "AEO",
  geo: "GEO",
  local: "Local",
  conversion: "Conversion",
};

export const EVIDENCE_LABELS: Record<string, { label: string; hint: string }> = {
  verified_check: { label: "Verified check", hint: "Deterministic check against fetched or rendered page data" },
  provider_measurement: { label: "Provider measurement", hint: "Measured by a connected data provider" },
  ai_interpretation: { label: "AI interpretation", hint: "Model judgement grounded in crawled evidence; quotes are verified when present" },
  user_supplied: { label: "User supplied", hint: "Information entered by your team" },
  missing_data: { label: "Missing data", hint: "Could not be verified because a data source is not connected" },
};

export const INV_STATUS: Record<string, { label: string; tone: Tone }> = {
  queued: { label: "Queued", tone: "neutral" },
  validating: { label: "Validating", tone: "accent" },
  planning: { label: "Planning", tone: "accent" },
  crawling: { label: "Crawling", tone: "accent" },
  investigating: { label: "Investigating", tone: "accent" },
  synthesising: { label: "Synthesising", tone: "accent" },
  generating_report: { label: "Generating report", tone: "accent" },
  completed: { label: "Completed", tone: "ok" },
  partially_completed: { label: "Partially completed", tone: "warn" },
  failed: { label: "Failed", tone: "err" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const AGENT_STATUS: Record<string, { label: string; tone: Tone }> = {
  idle: { label: "Idle", tone: "neutral" },
  assigned: { label: "Assigned", tone: "neutral" },
  planning: { label: "Planning", tone: "accent" },
  working: { label: "Working", tone: "accent" },
  communicating: { label: "Communicating", tone: "accent" },
  waiting_for_dependency: { label: "Waiting", tone: "warn" },
  validating: { label: "Validating", tone: "accent" },
  completed: { label: "Completed", tone: "ok" },
  failed: { label: "Failed", tone: "err" },
  retrying: { label: "Retrying", tone: "warn" },
  skipped: { label: "Skipped", tone: "neutral" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const TERMINAL = ["completed", "partially_completed", "failed", "cancelled"];
export const isTerminal = (s?: string | null) => !!s && TERMINAL.includes(s);

export type Tone = "neutral" | "accent" | "ok" | "warn" | "err" | "info";

export const SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"] as const;
export const SEVERITY_LABEL: Record<string, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
  info: "Info",
};

export const PROPOSAL_STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  sent: { label: "Sent", tone: "accent" },
  viewed: { label: "Viewed", tone: "info" },
  accepted: { label: "Accepted", tone: "ok" },
  rejected: { label: "Rejected", tone: "err" },
  expired: { label: "Expired", tone: "warn" },
};

export const PRICING_MODEL: Record<string, string> = {
  one_time: "One-time",
  monthly: "Monthly",
  hourly: "Hourly",
  project: "Project",
};

export function money(v: number | null | undefined, currency = "INR"): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  try {
    return new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", {
      style: "currency",
      currency,
      maximumFractionDigits: v % 1 === 0 ? 0 : 2,
    }).format(v);
  } catch {
    return `${currency} ${v.toLocaleString()}`;
  }
}

export function num(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return new Intl.NumberFormat("en-IN").format(v);
}

export function bytes(n: number | null | undefined): string {
  if (!n) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function duration(ms: number | null | undefined): string {
  if (!ms && ms !== 0) return "—";
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${s % 60}s`;
}

export function date(v: string | null | undefined, withTime = false): string {
  if (!v) return "—";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}),
  });
}

export function time(v: string | null | undefined): string {
  if (!v) return "";
  const d = new Date(v);
  return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function ago(v: string | null | undefined): string {
  if (!v) return "—";
  const diff = (Date.now() - new Date(v).getTime()) / 1000;
  if (diff < 45) return "just now";
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)}h ago`;
  if (diff < 86400 * 30) return `${Math.round(diff / 86400)}d ago`;
  return date(v);
}

export function host(url: string | null | undefined): string {
  if (!url) return "";
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

export function path(url: string | null | undefined): string {
  if (!url) return "";
  try {
    const u = new URL(url);
    return u.pathname + (u.search || "") || "/";
  } catch {
    return url;
  }
}

export function titleCase(s: string): string {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function initials(name: string | null | undefined): string {
  if (!name) return "?";
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}
