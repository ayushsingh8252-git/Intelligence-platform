import Link from "next/link";
import {
  ArrowRight,
  Bot,
  Building2,
  FileCheck2,
  FileText,
  Globe2,
  Handshake,
  MapPin,
  MessageSquareText,
  MonitorPlay,
  Radar,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  Swords,
  Target,
} from "lucide-react";
import { Logo } from "@/components/logo";

const modules = [
  { icon: ScanSearch, title: "Technical & on-page SEO", body: "Real crawl of your pages: status codes, titles, canonicals, schema, alt text, internal links and thin content, with a URL behind every finding." },
  { icon: MessageSquareText, title: "Answer engine optimisation", body: "Checks whether pages answer questions directly, with FAQ structure, concise definitions and markup that answer engines can quote." },
  { icon: Sparkles, title: "AI visibility (GEO)", body: "Asks AI assistants the prompts your buyers ask and records whether you are mentioned, cited or replaced by a competitor." },
  { icon: MapPin, title: "Local SEO", body: "NAP consistency, service-area pages, LocalBusiness schema and map presence. With a Places key it adds real ratings and nearby competitors." },
  { icon: Swords, title: "Competitor intelligence", body: "Finds and profiles real competitors from search grounding, then compares positioning, proof, offers and content depth side by side." },
  { icon: Target, title: "Conversion review", body: "Calls to action, contact friction, trust signals and testimonials, judged on the rendered page rather than guessed." },
];

const steps = [
  { n: "01", title: "Enter a website", body: "Add the business, its location and goals. The URL is validated and checked against private networks before anything is fetched." },
  { n: "02", title: "Watch the agents work", body: "Eleven specialist agents split the work, share evidence and challenge each other, while a real browser records its session." },
  { n: "03", title: "Ship the outcome", body: "Export a white-label PDF, turn findings into a phased roadmap and tasks, and send a priced proposal your client can accept online." },
];

export default function Landing() {
  return (
    <div className="min-h-dvh bg-bg text-fg">
      <header className="sticky top-0 z-30 border-b border-border/70 bg-bg/80 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-6">
          <Link href="/" className="flex items-center gap-2 text-[14px] font-semibold">
            <Logo className="size-6" /> Growth Intelligence
          </Link>
          <nav className="hidden items-center gap-5 text-[13px] text-muted md:flex">
            <a href="#modules" className="hover:text-fg">
              Modules
            </a>
            <a href="#studio" className="hover:text-fg">
              Agent studio
            </a>
            <a href="#agencies" className="hover:text-fg">
              For agencies
            </a>
            <a href="#evidence" className="hover:text-fg">
              Evidence
            </a>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Link href="/login" className="rounded-lg px-3 py-1.5 text-[13px] font-medium text-muted hover:text-fg">
              Sign in
            </Link>
            <Link href="/register" className="rounded-lg bg-fg px-3.5 py-1.5 text-[13px] font-medium text-bg hover:opacity-90">
              Get started
            </Link>
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden">
        <div className="dot-grid pointer-events-none absolute inset-0 opacity-60 [mask-image:radial-gradient(ellipse_at_top,black_30%,transparent_70%)]" />
        <div className="relative mx-auto max-w-6xl px-6 pb-16 pt-20 text-center md:pt-28">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1 text-[12px] text-muted shadow-card">
            <Bot className="size-3.5 text-accent" /> SEO · AEO · GEO · Local · Competitors · Conversion
          </span>
          <h1 className="mx-auto mt-6 max-w-3xl text-[40px] font-semibold leading-[1.05] tracking-[-0.03em] md:text-[60px]">
            Growth intelligence your clients can verify.
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-[16px] leading-relaxed text-muted md:text-[17px]">
            A team of AI agents investigates any website the way a senior strategist would. Every finding comes with its evidence, and anything we
            could not measure is marked as unavailable instead of being made up.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link href="/register" className="inline-flex h-10 items-center gap-2 rounded-lg bg-fg px-5 text-[14px] font-medium text-bg hover:opacity-90">
              Start an investigation <ArrowRight className="size-4" />
            </Link>
            <Link href="/login" className="inline-flex h-10 items-center rounded-lg border border-border bg-surface px-5 text-[14px] font-medium shadow-card hover:bg-bg-subtle">
              Sign in to your workspace
            </Link>
          </div>
        </div>

        <div id="studio" className="relative mx-auto max-w-5xl px-6 pb-20">
          <div className="overflow-hidden rounded-2xl border border-border bg-surface shadow-[0_30px_80px_-40px_rgba(0,0,0,0.35)]">
            <div className="flex items-center gap-1.5 border-b border-border px-4 py-2.5">
              <span className="size-2.5 rounded-full bg-border-strong" />
              <span className="size-2.5 rounded-full bg-border-strong" />
              <span className="size-2.5 rounded-full bg-border-strong" />
              <span className="ml-3 text-[12px] text-subtle">Agent collaboration studio</span>
            </div>
            <div className="grid md:grid-cols-[1.4fr_1fr]">
              <StudioIllustration />
              <div className="space-y-2.5 border-t border-border p-5 md:border-l md:border-t-0">
                <FeedLine who="Orchestrator" what="assigned the technical audit to Technical SEO" />
                <FeedLine who="Browser" what="opened the homepage and recorded the session" tone="accent" />
                <FeedLine who="Technical SEO" what="flagged a finding with a URL, a check and the raw value" />
                <FeedLine who="Content" what="asked Crawler whether a service page exists before reporting it missing" />
                <FeedLine who="Validator" what="dismissed a claim that the evidence did not support" tone="warn" />
                <FeedLine who="Strategist" what="merged the findings into a phased roadmap" />
                <p className="pt-2 text-[11.5px] text-subtle">This is an illustration. In the product, every line comes from a persisted event you can replay.</p>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section id="modules" className="border-t border-border bg-bg-subtle">
        <div className="mx-auto max-w-6xl px-6 py-20">
          <SectionHead eyebrow="Modules" title="One investigation, six specialist lenses" body="Each module runs as its own agent with its own tools, and reports to a strategist that ranks the findings by impact and effort." />
          <div className="mt-10 grid gap-px overflow-hidden rounded-2xl border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
            {modules.map((m) => (
              <div key={m.title} className="bg-surface p-6">
                <m.icon className="size-5 text-accent" />
                <h3 className="mt-4 text-[15px] font-semibold">{m.title}</h3>
                <p className="mt-1.5 text-[13.5px] leading-relaxed text-muted">{m.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="border-t border-border">
        <div className="mx-auto max-w-6xl px-6 py-20">
          <SectionHead eyebrow="How it works" title="From URL to signed proposal" />
          <div className="mt-10 grid gap-6 md:grid-cols-3">
            {steps.map((s) => (
              <div key={s.n} className="rounded-2xl border border-border bg-surface p-6 shadow-card">
                <span className="font-mono text-[12px] text-accent">{s.n}</span>
                <h3 className="mt-3 text-[15px] font-semibold">{s.title}</h3>
                <p className="mt-1.5 text-[13.5px] leading-relaxed text-muted">{s.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="agencies" className="border-t border-border bg-bg-subtle">
        <div className="mx-auto grid max-w-6xl gap-10 px-6 py-20 md:grid-cols-2">
          <div>
            <SectionHead align="left" eyebrow="For agencies" title="Built for teams that sell and deliver growth" body="Workspaces for each agency, client records, roles for owners, team members and read-only client viewers, and branding on everything you send out." />
          </div>
          <ul className="grid gap-3 sm:grid-cols-2">
            {[
              { icon: Building2, t: "Clients & workspaces", b: "Data is kept separate per workspace, with role-based access." },
              { icon: FileText, t: "White-label reports", b: "PDFs with your logo, colours and footer." },
              { icon: Handshake, t: "Proposals", b: "Priced from your service catalogue, with milestones, online acceptance and expiry." },
              { icon: Radar, t: "Monitoring", b: "Scheduled re-runs and run-to-run comparison." },
              { icon: MonitorPlay, t: "Session recording", b: "Replay exactly what the browser agent saw." },
              { icon: Globe2, t: "Share links", b: "Expiring links, optional passcode, revocable at any time." },
            ].map((x) => (
              <li key={x.t} className="rounded-xl border border-border bg-surface p-4 shadow-card">
                <x.icon className="size-4 text-accent" />
                <div className="mt-2.5 text-[13.5px] font-semibold">{x.t}</div>
                <div className="mt-0.5 text-[12.5px] text-muted">{x.b}</div>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section id="evidence" className="border-t border-border">
        <div className="mx-auto max-w-6xl px-6 py-20">
          <SectionHead eyebrow="Evidence" title="No invented numbers" body="We don't fake rankings, traffic, reviews or AI visibility scores. Each finding is labelled with where it came from." />
          <div className="mx-auto mt-10 grid max-w-4xl gap-3 sm:grid-cols-3">
            {[
              { icon: FileCheck2, t: "Verified check", b: "A deterministic test on fetched or rendered page data." },
              { icon: ShieldCheck, t: "Provider measurement", b: "A value measured by a connected data source, such as PageSpeed or Places." },
              { icon: Sparkles, t: "AI interpretation", b: "A model's judgement grounded in crawled text, with quotes checked against the page." },
            ].map((x) => (
              <div key={x.t} className="rounded-xl border border-border bg-surface p-5 shadow-card">
                <x.icon className="size-4 text-accent" />
                <div className="mt-2.5 text-[13.5px] font-semibold">{x.t}</div>
                <div className="mt-0.5 text-[12.5px] text-muted">{x.b}</div>
              </div>
            ))}
          </div>
          <div className="mt-14 text-center">
            <Link href="/register" className="inline-flex h-10 items-center gap-2 rounded-lg bg-fg px-5 text-[14px] font-medium text-bg hover:opacity-90">
              Create your workspace <ArrowRight className="size-4" />
            </Link>
          </div>
        </div>
      </section>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-6 py-8 text-[12.5px] text-subtle">
          <span className="flex items-center gap-2">
            <Logo className="size-5" /> Growth Intelligence
          </span>
          <span className="ml-auto flex gap-4">
            <Link href="/login" className="hover:text-fg">
              Sign in
            </Link>
            <Link href="/register" className="hover:text-fg">
              Register
            </Link>
          </span>
        </div>
      </footer>
    </div>
  );
}

function SectionHead({ eyebrow, title, body, align = "center" }: { eyebrow: string; title: string; body?: string; align?: "center" | "left" }) {
  return (
    <div className={align === "center" ? "mx-auto max-w-2xl text-center" : ""}>
      <div className="text-[12px] font-medium uppercase tracking-[0.12em] text-accent">{eyebrow}</div>
      <h2 className="mt-3 text-[28px] font-semibold leading-tight tracking-[-0.02em] md:text-[34px]">{title}</h2>
      {body && <p className="mt-3 text-[15px] leading-relaxed text-muted">{body}</p>}
    </div>
  );
}

function FeedLine({ who, what, tone }: { who: string; what: string; tone?: "accent" | "warn" }) {
  return (
    <div className="flex gap-2.5 text-[12.5px]">
      <span className={`mt-1.5 size-1.5 shrink-0 rounded-full ${tone === "warn" ? "bg-warn" : tone === "accent" ? "bg-accent" : "bg-border-strong"}`} />
      <p className="text-muted">
        <span className="font-medium text-fg">{who}</span> {what}
      </p>
    </div>
  );
}

function StudioIllustration() {
  const nodes = [
    { x: 50, y: 12, l: "Orchestrator" },
    { x: 18, y: 38, l: "Crawler" },
    { x: 50, y: 38, l: "Browser" },
    { x: 82, y: 38, l: "Competitors" },
    { x: 12, y: 66, l: "Technical" },
    { x: 34, y: 66, l: "Content" },
    { x: 56, y: 66, l: "AEO / GEO" },
    { x: 78, y: 66, l: "Local" },
    { x: 50, y: 90, l: "Strategist" },
  ];
  const edges = [
    [0, 1], [0, 2], [0, 3], [1, 4], [1, 5], [2, 6], [2, 7], [4, 8], [5, 8], [6, 8], [7, 8], [3, 8],
  ];
  return (
    <div className="dot-grid relative aspect-[16/10] w-full">
      <svg className="absolute inset-0 size-full" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
        {edges.map(([a, b], i) => (
          <line
            key={i}
            x1={nodes[a].x}
            y1={nodes[a].y}
            x2={nodes[b].x}
            y2={nodes[b].y}
            stroke="var(--border-strong)"
            strokeWidth={0.3}
            vectorEffect="non-scaling-stroke"
            className={i % 3 === 0 ? "edge-active" : undefined}
          />
        ))}
      </svg>
      {nodes.map((n) => (
        <div
          key={n.l}
          className="absolute -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-surface px-2.5 py-1 text-[11px] font-medium shadow-card"
          style={{ left: `${n.x}%`, top: `${n.y}%` }}
        >
          {n.l}
        </div>
      ))}
    </div>
  );
}
