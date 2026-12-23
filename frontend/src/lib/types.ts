export type Role = "owner" | "member" | "client_viewer";

export interface Me {
  user: { id: string; email: string; name: string; is_platform_admin: boolean };
  workspaces: {
    id: string;
    name: string;
    slug: string;
    role: Role;
    brand_name: string | null;
    brand_color: string | null;
    has_logo: boolean;
    client_id: string | null;
    can_run_investigations: boolean;
  }[];
}

export type InvStatus =
  | "queued"
  | "validating"
  | "planning"
  | "crawling"
  | "analysing"
  | "validating_findings"
  | "synthesising"
  | "reporting"
  | "completed"
  | "partially_completed"
  | "failed"
  | "cancelled"
  | string;

export interface Investigation {
  id: string;
  workspace_id: string;
  client_id: string | null;
  previous_investigation_id: string | null;
  schedule_id: string | null;
  url: string;
  business_name: string;
  industry: string | null;
  business_type: string | null;
  country: string | null;
  city: string | null;
  service_areas: string[];
  language: string | null;
  services: string[];
  products: string[];
  target_audience: string | null;
  competitors: string[];
  objective: string | null;
  conversion_goal: string | null;
  modules: string[];
  depth: string;
  status: InvStatus;
  phase_detail: string | null;
  error: string | null;
  cancel_requested: boolean;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  plan?: { depth: string; agents: string[]; dependencies: Record<string, string[]> };
  business_context?: {
    model?: string;
    summary?: string;
    audience?: string;
    offerings?: string[];
    discrepancies?: string[];
    locations_mentioned?: string[];
  };
  summary?: {
    themes?: { title: string; summary?: string; finding_ids?: string[] }[];
    methodology?: string;
    top_findings?: string[];
    severity_counts?: Record<string, number>;
    synthesis_model?: string | null;
    executive_summary?: string;
    overall_assessment?: string;
    commercial_opportunities?: { title: string; detail?: string; service?: string }[] | string[];
  };
  scores?: { overall?: number | null; areas?: Record<string, number>; partial_areas?: string[] };
  data_availability?: Record<string, { status: string; detail: string }>;
  cost?: {
    models?: string[];
    llm_calls?: number;
    est_cost_usd?: number;
    prompt_tokens?: number;
    llm_failed_calls?: number;
    completion_tokens?: number;
  };
  pages_crawled: number;
  findings_count: number;
}

export interface AgentRunRow {
  id: string;
  agent_key: string;
  name: string | null;
  status: string;
  current_task: string | null;
  waiting_on: string[];
  depends_on: string[];
  attempts: number;
  started_at: string | null;
  completed_at: string | null;
  error: string | null;
  warnings: string[];
  tools_used: string[];
  findings_count: number;
  pages_checked: number;
  summary?: string | null;
  partial?: boolean | null;
}

export interface Artifact {
  id: string;
  investigation_id: string;
  kind: "screenshot" | "recording" | string;
  page_url: string | null;
  title: string | null;
  step: string | null;
  bytes: number;
  duration_ms: number | null;
  created_at: string;
}

export interface InvestigationDetail {
  investigation: Investigation;
  agents: AgentRunRow[];
  agent_outputs: Record<string, Record<string, any>>; // eslint-disable-line @typescript-eslint/no-explicit-any
  crawl: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  severity_counts: Record<string, number>;
  category_counts: Record<string, number>;
  evidence_counts: Record<string, number>;
  report: Report | null;
  recording: Artifact | null;
  screenshots: number;
  job: { id: string; status: string; attempts: number; error: string | null } | null;
}

export interface InvEvent {
  id?: number;
  seq: number;
  type: string;
  agent: string | null;
  payload: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  created_at: string | null;
}

export type Severity = "critical" | "high" | "medium" | "low" | "info";

export interface Finding {
  id: string;
  investigation_id: string;
  client_id: string | null;
  agent_key: string;
  category: string;
  check_id: string;
  kind: "issue" | "opportunity" | string;
  title: string;
  description: string | null;
  severity: Severity;
  confidence: number;
  affected_url: string | null;
  affected_urls: string[];
  evidence_type: string;
  evidence: {
    type?: string;
    description?: string;
    data?: unknown;
    source_url?: string;
    snippet?: string | null;
    model?: string;
    verified?: boolean;
    [k: string]: unknown;
  };
  business_impact: string | null;
  recommended_action: string | null;
  effort: string;
  priority_score: number;
  priority_breakdown: Record<string, number>;
  status: string;
  assignee_id: string | null;
  validated: boolean;
  validation_note: string | null;
  merged_from: string[];
  client_visible: boolean;
  created_at: string;
  business_name?: string;
  notes_count?: number;
}

export interface RoadmapItem {
  id: string;
  investigation_id: string;
  phase: "immediate" | "short" | "medium" | "long" | string;
  objective: string;
  work: string | null;
  finding_ids: string[];
  priority: string;
  effort: string;
  owner: string | null;
  dependencies: string[];
  expected_outcome: string | null;
  status: string;
  position: number;
  findings?: { id: string; title: string }[];
}

export interface Client {
  id: string;
  name: string;
  website: string | null;
  industry: string | null;
  business_type: string | null;
  country: string | null;
  city: string | null;
  service_areas: string[];
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  notes: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  investigations?: number;
  proposals?: number;
  last_investigation_at?: string | null;
}

export interface Report {
  id: string;
  investigation_id: string;
  client_id: string | null;
  number: string;
  title: string;
  status: string;
  pdf_bytes: number | null;
  page_count: number | null;
  error: string | null;
  shared_with_client: boolean;
  created_at: string;
  business_name?: string;
  url?: string;
}

export interface Service {
  id: string;
  name: string;
  description: string | null;
  categories: string[];
  base_price: number;
  pricing_model: "one_time" | "monthly" | "hourly" | "project";
  delivery_time: string | null;
  scope: string | null;
  deliverables: string[];
  maintenance_fee: number | null;
  is_active: boolean;
  is_sample: boolean;
}

export interface Totals {
  one_time: number;
  monthly: number;
  maintenance: number;
  subtotal: number;
  discount: number;
  taxable: number;
  tax: number;
  total: number;
  monthly_after_discount: number;
}

export interface Proposal {
  id: string;
  client_id: string | null;
  investigation_id: string | null;
  number: string;
  title: string;
  status: string;
  currency: string;
  discount_pct: number;
  tax_rate: number;
  tax_label: string;
  validity_days: number;
  valid_until: string | null;
  client_info: { name?: string; website?: string; location?: string; contact?: string | null };
  overview: string | null;
  investigation_summary: string | null;
  problems: string[];
  opportunities: string[];
  timeline: { phase: string; duration?: string; activities: string }[];
  milestones: { name: string; percent: number; due?: string }[];
  terms: string | null;
  next_steps: string | null;
  sent_at: string | null;
  viewed_at: string | null;
  decided_at: string | null;
  decision_note: string | null;
  created_at: string;
  has_pdf?: boolean;
  totals?: Totals;
  items_count?: number;
}

export interface ProposalItem {
  id: string;
  service_id: string | null;
  name: string;
  description: string | null;
  scope: string | null;
  deliverables: string[];
  quantity: number;
  unit_price: number;
  pricing_model: string;
  delivery_time: string | null;
  maintenance_fee: number | null;
  related_finding_ids: string[];
  rationale: string | null;
  position: number;
}

export interface ShareLinkRow {
  id: string;
  resource_type: string;
  resource_id: string;
  token_hint: string;
  expires_at: string;
  allow_download: boolean;
  allow_decision: boolean;
  revoked_at: string | null;
  view_count: number;
  last_viewed_at: string | null;
  created_at: string;
  has_passcode: boolean;
}

export interface Task {
  id: string;
  client_id: string | null;
  investigation_id: string | null;
  finding_id: string | null;
  roadmap_item_id: string | null;
  title: string;
  description: string | null;
  status: "todo" | "in_progress" | "blocked" | "done";
  priority: "high" | "medium" | "low";
  assignee_id: string | null;
  due_date: string | null;
  created_at: string;
  assignee_name?: string | null;
  client_name?: string | null;
}

export interface Competitor {
  id: string;
  investigation_id: string;
  name: string;
  website: string | null;
  source: string;
  reason: string | null;
  evidence: Record<string, unknown>;
  profile: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  strengths: string[];
  gaps: string[];
  opportunities: string[];
  address: string | null;
  lat: number | null;
  lng: number | null;
  crawl_status: string;
  for_business?: string;
  investigated_at?: string;
}

export interface AuditRow {
  id: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown>;
  created_at: string;
  user_name?: string | null;
}
