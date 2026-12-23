"use client";

import * as React from "react";
import { AnimatePresence, motion, useInView, useReducedMotion } from "framer-motion";
import {
  ArrowUpRight,
  Bot,
  CheckCircle2,
  ChevronRight,
  FileSearch,
  Globe,
  LayoutGrid,
  ListChecks,
  Loader2,
  MessageSquareText,
  MonitorPlay,
  Radar,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { cn } from "@/lib/format";
import { CountUp, EASE } from "@/components/ui";

/**
 * Product showcase for the landing page. Every value shown comes from a real investigation of
 * seowebplanet.com run on this platform (23 Dec 2026), and the panel says so. Nothing is invented.
 */

const TABS = [
  { key: "findings", label: "Evidence-backed findings", icon: ListChecks },
  { key: "studio", label: "Agent collaboration", icon: Bot },
  { key: "evidence", label: "Finding detail", icon: FileSearch },
] as const;
type TabKey = (typeof TABS)[number]["key"];

const SEV: Record<string, { label: string; cls: string; bars: number }> = {
  high: { label: "High", cls: "text-[var(--sev-high)] bg-[var(--sev-high-bg)]", bars: 3 },
  medium: { label: "Medium", cls: "text-[var(--sev-medium)] bg-[var(--sev-medium-bg)]", bars: 2 },
  low: { label: "Low", cls: "text-[var(--sev-low)] bg-[var(--sev-low-bg)]", bars: 1 },
};

const FINDINGS = [
  { t: "Absence of case studies or portfolio", sev: "high", area: "GEO", ev: "AI interpretation", path: "/services/" },
  { t: "Malformed click-to-call link(s)", sev: "medium", area: "Conversion", ev: "Verified check", path: "/" },
  { t: "13 crawled internal URLs redirect before resolving", sev: "medium", area: "Technical SEO", ev: "Verified check", path: "/digital-marketing-training…" },
  { t: "No LocalBusiness-type structured data", sev: "medium", area: "Local SEO", ev: "Verified check", path: "/" },
  { t: "Incomplete answer coverage for pricing and terms", sev: "medium", area: "AEO", ev: "AI interpretation", path: "/services/search-engine-optimization/" },
  { t: "Thin content on About Us page", sev: "medium", area: "Content", ev: "AI interpretation", path: "/company/about-us/" },
  { t: "Enquiry form(s) with more than 7 fields", sev: "low", area: "Conversion", ev: "Verified check", path: "/" },
];

const AREAS = [
  ["AEO", 94],
  ["Local", 92],
  ["On-page & content", 88],
  ["GEO", 84],
  ["Conversion", 84],
  ["Technical", 76],
] as const;

const TAB_MS = 7000;

export function Showcase() {
  const [tab, setTab] = React.useState<TabKey>("findings");
  const [paused, setPaused] = React.useState(false);
  const reduce = useReducedMotion();
  const ref = React.useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { margin: "-20% 0px -20% 0px" });
  const auto = !reduce && inView && !paused;
  React.useEffect(() => {
    if (!auto) return;
    const t = setTimeout(() => setTab((cur) => TABS[(TABS.findIndex((x) => x.key === cur) + 1) % TABS.length].key), TAB_MS);
    return () => clearTimeout(t);
  }, [auto, tab]);
  return (
    <div ref={ref} onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)} onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
      <div className="grid grid-cols-3 rule-t rule-b" role="tablist" aria-label="Product views">
        {TABS.map((t, i) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            aria-label={t.label}
            onClick={() => setTab(t.key)}
            className={cn(
              "press relative flex h-[68px] items-center justify-center gap-2.5 text-[15px] transition-colors duration-200 md:text-[17px]",
              i > 0 && "border-l border-rule",
              tab === t.key ? "text-fg" : "text-subtle hover:text-muted",
            )}
          >
            {tab === t.key && (
              <motion.span layoutId="tab-bg" className="absolute inset-1.5 overflow-hidden rounded-lg bg-bg-muted/70" transition={{ type: "spring", stiffness: 500, damping: 40 }}>
                {/* auto-advance progress, as a hairline at the foot of the active tab */}
                <motion.span
                  key={`${t.key}-${auto}`}
                  className="absolute inset-x-0 bottom-0 h-[2px] origin-left bg-fg/70"
                  initial={{ scaleX: 0 }}
                  animate={{ scaleX: auto ? 1 : 0 }}
                  transition={{ duration: auto ? TAB_MS / 1000 : 0.2, ease: "linear" }}
                />
              </motion.span>
            )}
            <t.icon className="relative size-4" aria-hidden />
            <span className="relative hidden sm:inline">{t.label}</span>
          </button>
        ))}
      </div>
      <div className="px-2 pt-2 md:px-2" role="tabpanel">
        <div className="overflow-hidden rounded-xl border border-border bg-surface shadow-[0_30px_80px_-40px_rgb(0_0_0/0.25)]">
          <div className="flex min-h-[460px]">
            <Rail tab={tab} />
            <div className="min-w-0 flex-1">
              <TopBar />
              <AnimatePresence mode="wait">
                <motion.div
                  key={tab}
                  initial={{ opacity: 0, y: 8, filter: "blur(4px)" }}
                  animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                  exit={{ opacity: 0, filter: "blur(2px)", transition: { duration: 0.15 } }}
                  transition={{ duration: 0.5, ease: EASE }}
                >
                  {tab === "findings" && <FindingsPane />}
                  {tab === "studio" && <StudioPane />}
                  {tab === "evidence" && <EvidencePane />}
                </motion.div>
              </AnimatePresence>
            </div>
          </div>
        </div>
        <p className="px-1 py-3 text-center text-[12px] text-subtle">
          Real output from an investigation of seowebplanet.com on this platform. Nothing in this preview is mocked up.
        </p>
      </div>
    </div>
  );
}

function Rail({ tab }: { tab: TabKey }) {
  const items = [
    { icon: LayoutGrid, label: "Home" },
    { icon: Radar, label: "Audits", on: tab !== "studio" },
    { icon: Bot, label: "Studio", on: tab === "studio" },
    { icon: Sparkles, label: "AI vis." },
    { icon: MonitorPlay, label: "Replay" },
  ];
  return (
    <div className="hidden w-[64px] shrink-0 flex-col items-center gap-3 border-r border-border bg-bg-subtle py-3 sm:flex">
      <span className="grid size-7 place-items-center rounded-md bg-fg">
        <span className="size-2 rounded-full bg-spark" />
      </span>
      {items.map((i) => (
        <div key={i.label} className="flex flex-col items-center gap-1">
          <span className={cn("grid size-8 place-items-center rounded-md", i.on ? "bg-surface text-fg ring-1 ring-border" : "text-subtle")}>
            <i.icon className="size-4" />
          </span>
          <span className="text-[9.5px] text-subtle">{i.label}</span>
        </div>
      ))}
    </div>
  );
}

function TopBar() {
  return (
    <div className="flex h-12 items-center gap-2 border-b border-border px-4 text-[12.5px]">
      <span className="flex items-center gap-1.5 rounded-md border border-border px-2 py-1">
        <Globe className="size-3.5 text-subtle" /> seowebplanet.com
      </span>
      <span className="hidden rounded-md border border-border px-2 py-1 text-muted sm:inline">Standard depth · 25 pages</span>
      <span className="ml-auto text-subtle">Completed · 11 of 11 agents</span>
    </div>
  );
}

function SevPill({ sev }: { sev: string }) {
  const s = SEV[sev];
  return (
    <span className={cn("inline-flex h-5 items-center gap-1 rounded px-1.5 text-[11px] font-medium", s.cls)}>
      <span className="inline-flex items-end gap-[1.5px]">
        {[1, 2, 3, 4].map((b) => (
          <span key={b} className="w-[2px] rounded-sm bg-current" style={{ height: 3 + b * 1.6, opacity: b <= s.bars ? 1 : 0.25 }} />
        ))}
      </span>
      {s.label}
    </span>
  );
}

function FindingsPane() {
  return (
    <div className="grid lg:grid-cols-[1fr_300px]">
      <div className="min-w-0">
        <div className="grid grid-cols-[1fr_auto] gap-4 border-b border-border px-5 py-2.5 text-[11.5px] text-subtle md:grid-cols-[1fr_120px_130px]">
          <span>Finding</span>
          <span className="hidden md:block">Area</span>
          <span>Evidence</span>
        </div>
        {FINDINGS.map((f, i) => (
          <motion.div
            key={f.t}
            className="grid grid-cols-[1fr_auto] items-center gap-4 border-b border-border px-5 py-3 text-[13px] md:grid-cols-[1fr_120px_130px]"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: i > 4 ? 1 - (i - 4) * 0.3 : 1, y: 0 }}
            transition={{ duration: 0.5, ease: EASE, delay: 0.08 + i * 0.05 }}
          >
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <SevPill sev={f.sev} />
                <span className="truncate">{f.t}</span>
              </div>
              <div className="mt-0.5 truncate pl-[74px] font-mono text-[11px] text-subtle">{f.path}</div>
            </div>
            <span className="hidden text-muted md:block">{f.area}</span>
            <span
              className={cn(
                "w-fit rounded border px-1.5 py-0.5 text-[11px]",
                f.ev === "Verified check" ? "border-[var(--ok)]/25 bg-ok-bg text-ok" : "border-accent/20 bg-accent-soft text-accent-soft-fg",
              )}
            >
              {f.ev}
            </span>
          </motion.div>
        ))}
      </div>
      <div className="hidden border-l border-border p-5 lg:block">
        <div className="text-[13px] font-medium">Readiness by area</div>
        <div className="text-[12px] text-subtle">Deterministic score from validated findings</div>
        <div className="mt-4 flex items-baseline gap-2">
          <span className="font-display text-[44px] leading-none">
            <CountUp value={86} />
          </span>
          <span className="text-[12px] text-subtle">overall</span>
        </div>
        <div className="mt-5 space-y-3">
          {AREAS.map(([k, v], i) => (
            <div key={k}>
              <div className="flex justify-between text-[12px]">
                <span className="text-muted">{k}</span>
                <span className="tabular">{v}</span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-bg-muted">
                <motion.div
                  className="h-full origin-left rounded-full bg-accent"
                  initial={{ scaleX: 0 }}
                  animate={{ scaleX: v / 100 }}
                  transition={{ duration: 0.9, ease: EASE, delay: 0.15 + i * 0.06 }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/** Replays the real run's agent order: each agent shows as working, then done. */
function useReplay(n: number, stepMs = 650) {
  const reduce = useReducedMotion();
  const [done, setDone] = React.useState(reduce ? n : 0);
  React.useEffect(() => {
    if (reduce) return;
    if (done >= n) return;
    const t = setTimeout(() => setDone((d) => d + 1), done === 0 ? 350 : stepMs);
    return () => clearTimeout(t);
  }, [done, n, stepMs, reduce]);
  return reduce ? n : done;
}

function StudioPane() {
  const agents = [
    ["Orchestrator", "Planned 11 agents"],
    ["Site crawler & browser", "25 pages · 7 browser views recorded"],
    ["Technical SEO", "Checked robots, sitemap, 632 sitemap URLs"],
    ["Local SEO & maps", "3 phone numbers, 0 LocalBusiness schema"],
    ["Conversion audit", "5 CTAs above the fold, 144 form fields"],
    ["Growth strategist", "34 findings into a phased roadmap"],
  ];
  const feed = [
    { who: "Orchestrator", what: "assigned Technical SEO: robots, sitemap, canonicals, schema", tone: "muted" },
    { who: "Browser", what: "opened https://www.seowebplanet.com/ and recorded the session", tone: "accent" },
    { who: "Content", what: "withdrew 4 “missing page” claims: matching URLs exist in the sitemap or links", tone: "muted" },
    { who: "Orchestrator", what: "dismissed “Missing explicit FAQ section”: contradicted by a verified check on crawled pages", tone: "warn" },
    { who: "Strategist", what: "ranked 34 validated findings and wrote the executive summary", tone: "muted" },
  ];
  const done = useReplay(agents.length);
  return (
    <div className="grid lg:grid-cols-[1fr_1fr]">
      <div className="dot-grid relative space-y-2.5 p-5">
        {agents.map(([n, d], i) => (
          <motion.div
            key={n}
            className={cn(
              "flex items-center gap-3 rounded-lg border bg-surface px-3 py-2.5 shadow-[0_1px_2px_rgb(0_0_0/0.04)] transition-colors duration-300",
              i === done ? "border-accent/40" : "border-border",
            )}
            style={{ marginLeft: i === 0 || i === agents.length - 1 ? 0 : 24 }}
            initial={{ opacity: 0, x: -6 }}
            animate={{ opacity: i <= done ? 1 : 0.45, x: 0 }}
            transition={{ duration: 0.45, ease: EASE, delay: i * 0.04 }}
          >
            <span className="grid size-6 place-items-center rounded bg-bg-muted text-[9px] font-semibold text-muted">{n.slice(0, 3).toUpperCase()}</span>
            <div className="min-w-0 flex-1">
              <div className="text-[12.5px] font-medium">{n}</div>
              <div className={cn("truncate text-[11.5px]", i === done ? "text-shimmer" : "text-subtle")}>{d}</div>
            </div>
            {i < done ? (
              <motion.span initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 600, damping: 26 }}>
                <CheckCircle2 className="size-3.5 text-ok" />
              </motion.span>
            ) : i === done ? (
              <Loader2 className="size-3.5 animate-spin text-accent" />
            ) : (
              <span className="size-3.5 rounded-full border border-dashed border-border-strong" />
            )}
          </motion.div>
        ))}
      </div>
      <div className="border-l border-border">
        <div className="border-b border-border px-5 py-3 text-[13px] font-medium">Agent communications</div>
        <ul className="divide-y divide-border">
          {feed.map((f, i) => (
            <motion.li
              key={f.what}
              className="flex gap-3 px-5 py-3 text-[12.5px]"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: i < Math.max(1, done) ? 1 : 0, y: i < Math.max(1, done) ? 0 : 6 }}
              transition={{ duration: 0.45, ease: EASE }}
            >
              <span className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", f.tone === "accent" ? "bg-accent" : f.tone === "warn" ? "bg-warn" : "bg-border-strong")} />
              <p className="text-muted">
                <span className="font-medium text-fg">{f.who}</span> {f.what}
              </p>
            </motion.li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function EvidencePane() {
  return (
    <div className="grid lg:grid-cols-[1fr_340px]">
      <div className="px-6 py-6 md:px-10">
        <div className="flex items-center gap-2">
          <SevPill sev="medium" />
          <span className="rounded border border-[var(--ok)]/25 bg-ok-bg px-1.5 py-0.5 text-[11px] text-ok">Verified check</span>
        </div>
        <h4 className="font-display mt-3 text-[22px]">Malformed click-to-call link(s)</h4>
        <p className="mt-1 text-[13px] text-muted">tel: links with an invalid international prefix or too few digits.</p>
        <div className="mt-6 text-[12px] text-subtle">Raw evidence</div>
        <pre className="mt-1.5 overflow-x-auto rounded-lg border border-border bg-bg-subtle p-3 font-mono text-[12px] leading-relaxed">
{`{
  "type": "html_check",
  "url": "https://www.seowebplanet.com/",
  "tel_links": ["+0015032779827"]
}`}
        </pre>
        <div className="mt-6 text-[12px] text-subtle">Recommended action</div>
        <p className="mt-1 text-[13.5px]">Use E.164 format, e.g. tel:+15032779827 (no “00” after “+”).</p>
      </div>
      <div className="space-y-3 border-l border-border bg-bg-subtle/60 p-5 text-[12.5px]">
        {[
          ["Area", "Conversion"],
          ["Affected URL", "/"],
          ["Validation", "Re-checked by orchestrator"],
          ["Client-visible", "Yes"],
        ].map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3 border-b border-border pb-2.5">
            <span className="text-subtle">{k}</span>
            <span>{v}</span>
          </div>
        ))}
        <div className="flex gap-2 pt-2">
          <span className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-1 shadow-[0_1px_2px_rgb(0_0_0/0.05)]">
            <ShieldCheck className="size-3.5" /> Create task
          </span>
          <span className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-1 shadow-[0_1px_2px_rgb(0_0_0/0.05)]">
            <MessageSquareText className="size-3.5" /> Add note
          </span>
        </div>
        <span className="mt-2 inline-flex items-center gap-1 text-accent">
          Add to proposal <ArrowUpRight className="size-3.5" />
        </span>
      </div>
    </div>
  );
}

export function Steps() {
  const steps = [
    ["01", "Investigate", "Crawl, render and inspect the site with a recorded browser."],
    ["02", "Validate", "Agents challenge claims; contradicted findings are dismissed."],
    ["03", "Plan", "Findings ranked by impact and effort into a phased roadmap."],
    ["04", "Deliver", "White-label report, tasks and a proposal the client can accept."],
  ];
  const [active, setActive] = React.useState(0);
  const reduce = useReducedMotion();
  React.useEffect(() => {
    if (reduce) return;
    const t = setInterval(() => setActive((a) => (a + 1) % steps.length), 3200);
    return () => clearInterval(t);
  }, [steps.length, reduce]);
  return (
    <div className="grid gap-2 sm:grid-cols-4">
      {steps.map(([n, t, d], i) => (
        <button key={n} onClick={() => setActive(i)} className="press relative overflow-hidden rounded-lg border border-border bg-bg-subtle p-3 text-left">
          {active === i && (
            <motion.span
              key={`p-${i}-${active}`}
              className="absolute inset-0 origin-left bg-bg-muted"
              initial={{ scaleX: 0 }}
              animate={{ scaleX: 1 }}
              transition={{ duration: 3.2, ease: "linear" }}
            />
          )}
          <span className="relative flex items-center gap-2 text-[13px]">
            <span className="tabular text-subtle">{n}</span>
            <span className={active === i ? "text-fg" : "text-muted"}>{t}</span>
            <ChevronRight className={cn("ml-auto size-3.5 transition", active === i ? "text-fg" : "text-transparent")} />
          </span>
          <span className={cn("relative mt-1 block text-[12px] leading-snug transition", active === i ? "text-muted" : "text-subtle")}>{d}</span>
        </button>
      ))}
    </div>
  );
}
