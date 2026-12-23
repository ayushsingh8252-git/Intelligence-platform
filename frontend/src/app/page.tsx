import Link from "next/link";
import {
  ArrowRight,
  Asterisk,
  Bot,
  FileText,
  Globe2,
  Handshake,
  MapPin,
  MessageSquareText,
  MonitorPlay,
  Radar,
  ScanSearch,
  Sparkles,
  Swords,
  Target,
  Workflow,
} from "lucide-react";
import { Logo } from "@/components/logo";
import { CountUp, Reveal } from "@/components/ui";
import { HeroStart } from "@/components/marketing/hero-start";
import { Showcase, Steps } from "@/components/marketing/showcase";
import { EnginesStrip, FactsMarquee } from "@/components/marketing/strips";

const CAPABILITIES = [
  { icon: ScanSearch, label: "Technical SEO" },
  { icon: MessageSquareText, label: "Answer engines" },
  { icon: Sparkles, label: "AI visibility" },
  { icon: MapPin, label: "Local & maps" },
  { icon: Swords, label: "Competitors" },
  { icon: Target, label: "Conversion" },
  { icon: Workflow, label: "Automation" },
  { icon: MonitorPlay, label: "Session replay" },
  { icon: FileText, label: "White-label PDF" },
  { icon: Handshake, label: "Proposals" },
];

const FAQ = [
  {
    q: "Where does the data come from?",
    a: "A real crawl of the site, a recorded Chromium session, live Google results via SerpApi, and the providers you connect: PageSpeed, Google Places, and Gemini with Search grounding. Every finding is labelled as a verified check, a provider measurement or an AI interpretation.",
  },
  {
    q: "What happens when a data source isn't connected?",
    a: "The module says so. Rankings, traffic, reviews and AI-visibility numbers are never estimated. If we couldn't measure something, it's marked unavailable or pending credentials.",
  },
  {
    q: "Can I watch an investigation while it runs?",
    a: "Yes. The agent studio streams every assignment, tool call, message and finding live, with the browser's screen alongside. Finished runs can be replayed from the same event log.",
  },
  {
    q: "Is it built for agencies?",
    a: "Workspaces, clients, roles for owners, team members and read-only client viewers, branding on reports and proposals, expiring share links, and online proposal acceptance.",
  },
  {
    q: "Which AI models does it use?",
    a: "A fallback chain of Gemini models and open-weight models served by Groq (OpenAI's GPT-OSS and Qwen). When a provider rate-limits, the router moves to the next model, and every call is logged with tokens and latency under Usage.",
  },
  {
    q: "What do I need to start?",
    a: "Just the website. Paste a URL and the investigation starts: the business name, location, language and services are read from the site. Client, city and depth are optional advanced settings.",
  },
];

export default function Landing() {
  return (
    <div className="min-h-dvh bg-bg text-fg">
      {/* announcement */}
      <div className="flex h-9 items-center justify-center gap-2.5 bg-black px-4 text-[12.5px] text-white">
        <span className="rounded bg-white px-1.5 py-px text-[11px] font-medium text-black">New</span>
        <Link href="/register" className="group inline-flex items-center gap-1.5 font-medium hover:opacity-80">
          Paste a URL, watch 13 agents investigate it live
          <ArrowRight className="size-3.5 transition-transform duration-300 ease-[var(--ease)] group-hover:translate-x-0.5" />
        </Link>
      </div>

      {/* nav */}
      <header className="sticky top-0 z-40 border-b border-rule bg-bg/80 backdrop-blur-md">
        <div className="mx-auto grid h-[60px] max-w-[1248px] grid-cols-[1fr_auto_1fr] items-center px-6">
          <Link href="/" className="press flex w-fit items-center gap-2">
            <Logo className="size-[22px]" animated />
            <span className="font-display hidden text-[20px] sm:inline">Growth Intelligence</span>
          </Link>
          <nav className="hidden items-center gap-6 text-[14.5px] text-muted md:flex">
            {[
              ["#product", "Product"],
              ["#how", "How it works"],
              ["#agencies", "For agencies"],
              ["#faq", "FAQ"],
            ].map(([h, l]) => (
              <a key={h} href={h} className="transition-colors duration-200 hover:text-fg">
                {l}
              </a>
            ))}
          </nav>
          <div className="col-start-3 flex items-center justify-end gap-2">
            <Link
              href="/login"
              className="press inline-flex h-9 items-center rounded-md border border-border bg-surface px-3.5 text-[14px] shadow-[0_1px_2px_rgb(0_0_0/0.04)] hover:border-border-strong"
            >
              Log in
            </Link>
            <Link href="/register" className="press inline-flex h-9 items-center rounded-md bg-fg px-3.5 text-[14px] font-medium text-bg hover:bg-fg/85">
              Sign up
            </Link>
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-[1248px] rules-x">
        {/* hero */}
        <section className="relative overflow-hidden px-5 pb-16 pt-16 text-center sm:px-6 md:pt-24">
          <div className="dot-grid fade-b pointer-events-none absolute inset-x-0 top-0 h-[420px] opacity-60 [mask-image:radial-gradient(ellipse_at_top,black,transparent_70%)]" aria-hidden />
          <h1 className="font-display relative mx-auto max-w-[900px] text-[34px] leading-[1.02] min-[400px]:text-[38px] sm:text-[52px] md:text-[72px] md:leading-[0.95]">
            <span className="enter-rise block" style={{ ["--i" as string]: 0 } as React.CSSProperties}>
              Know what holds your
            </span>{" "}
            <span className="enter-rise block" style={{ ["--i" as string]: 1 } as React.CSSProperties}>
              clients back{" "}
              <Asterisk className="spin-slow inline size-[0.62em] -translate-y-[0.06em] text-spark" strokeWidth={2.6} aria-hidden /> in search.
            </span>
          </h1>
          <p
            className="enter-rise relative mx-auto mt-6 max-w-[560px] text-[16.5px] leading-relaxed text-muted"
            style={{ ["--i" as string]: 2 } as React.CSSProperties}
          >
            Paste a website. Thirteen AI agents investigate it across SEO, answer engines, AI search, local, competitors and conversion.
            Every claim comes with evidence you can show the client.
          </p>
          <div className="enter-rise relative mt-9" style={{ ["--i" as string]: 3 } as React.CSSProperties}>
            <HeroStart />
          </div>
          <div className="relative">
            <EnginesStrip />
          </div>
        </section>

        {/* product showcase */}
        <section id="product" className="enter-rise scroll-mt-16" style={{ ["--i" as string]: 5 } as React.CSSProperties}>
          <Showcase />
        </section>

        <div className="mt-10">
          <FactsMarquee />
        </div>

        {/* capability grid (layout of a logo wall, but listing what the product actually does) */}
        <section className="mt-10 grid rule-t rule-b lg:grid-cols-[357px_1fr]">
          <Reveal className="flex flex-col justify-between gap-8 p-6 lg:border-r lg:border-rule">
            <div>
              <h3 className="text-[16px] font-medium">One investigation, every lens</h3>
              <p className="mt-1 text-[16px] leading-relaxed text-muted">
                Specialist agents share one crawl, one browser session and one evidence trail, so their findings agree with each other.
              </p>
            </div>
            <Link href="/register" className="group inline-flex items-center gap-1.5 text-[15px] hover:text-muted">
              Run your first audit <ArrowRight className="size-4 transition-transform duration-300 ease-[var(--ease)] group-hover:translate-x-0.5" />
            </Link>
          </Reveal>
          <div className="grid grid-cols-2 gap-px bg-rule sm:grid-cols-5">
            {CAPABILITIES.map((c, i) => (
              <div
                key={c.label}
                className="group bg-bg text-[13.5px] text-muted transition-colors duration-300 hover:bg-bg-subtle hover:text-fg"
              >
                <Reveal delay={(i % 5) * 0.05 + Math.floor(i / 5) * 0.08} y={10} className="flex h-[120px] flex-col items-center justify-center gap-2.5">
                  <c.icon className="size-5 text-fg transition-transform duration-300 ease-[var(--ease)] group-hover:-translate-y-0.5 group-hover:scale-110" strokeWidth={1.6} />
                  {c.label}
                </Reveal>
              </div>
            ))}
          </div>
        </section>

        {/* section: evidence */}
        <SectionIntro
          id="how"
          title={["Find what's really", "holding a site back"]}
          lead="Evidence first, opinions labelled."
          body="Deterministic checks run on every crawled page. AI interpretations are kept separate, and any quote they use is checked against the page."
        />
        <div className="grid border-t border-rule md:grid-cols-3">
          <Cell index={0} title="Real crawl, real browser" body="HTTP crawl with sitemap and robots, plus a recorded Chromium session that scrolls, inspects and screenshots each page." />
          <Cell index={1} title="Agents that check each other" body="Specialists message each other, and the orchestrator dismisses claims the evidence contradicts before anything reaches a report." border />
          <Cell index={2} title="Honest about gaps" body="If a provider isn't connected or is rate-limited, the module says so. Nothing is filled in with estimates." border />
        </div>

        <Reveal className="px-2 py-10 md:px-2">
          <Steps />
        </Reveal>

        {/* proof cards with true product facts */}
        <section className="grid gap-2 px-2 pb-2 md:grid-cols-3">
          {[
            { big: 13, line: "specialist agents in every investigation", tag: "Agents", icon: Bot },
            { big: 3, line: "evidence types on every finding", tag: "Evidence", icon: ScanSearch },
            { big: 0, line: "estimated rankings, traffic or review counts", tag: "Honesty", icon: Radar },
          ].map((c, i) => (
            <Reveal key={c.tag} delay={i * 0.08} className="lift flex flex-col rounded-xl border border-border bg-bg-subtle p-6">
              <span className="flex items-center gap-2 text-[17px]">
                <span className="grid size-6 place-items-center rounded-md bg-fg text-bg">
                  <c.icon className="size-3.5" />
                </span>
                {c.tag}
              </span>
              <span className="font-display mt-14 text-[76px] leading-none">
                <CountUp value={c.big} startOnView duration={1.2} />
              </span>
              <span className="mt-2 text-[16px]">{c.line}</span>
              <span className="mt-8 border-t border-border pt-4 text-[14px] text-muted">From the platform, not a case study</span>
            </Reveal>
          ))}
        </section>

        {/* agencies */}
        <SectionIntro
          id="agencies"
          title={["From finding to", "signed proposal"]}
          lead="Built for the way agencies work."
          body="Turn validated findings into a phased roadmap, assign tasks, export a branded report and send a proposal priced from your own service catalogue."
        />
        <div className="grid border-t border-rule md:grid-cols-3">
          <Cell index={0} title="Clients & roles" body="Owners, team members and read-only client viewers. Each workspace's data is kept separate." icon={Globe2} />
          <Cell index={1} title="White-label everything" body="Your logo, colours and footer on reports, proposals and share pages." icon={FileText} border />
          <Cell index={2} title="Share and get a yes" body="Expiring links, optional passcode and online acceptance, all written to the audit log." icon={Handshake} border />
        </div>

        {/* FAQ */}
        <section id="faq" className="grid scroll-mt-16 border-t border-rule lg:grid-cols-[1fr_1.4fr]">
          <Reveal className="p-6 md:p-10">
            <h2 className="font-display text-[40px] leading-[1.05] md:text-[48px]">Questions</h2>
          </Reveal>
          <div className="divide-y divide-rule border-rule lg:border-l">
            {FAQ.map((f, i) => (
              <Reveal key={f.q} delay={i * 0.04} y={8}>
                <details className="group px-6 py-5 transition-colors duration-200 hover:bg-bg-subtle md:px-8">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-[16px] [&::-webkit-details-marker]:hidden">
                    {f.q}
                    <span className="grid size-6 shrink-0 place-items-center rounded-md border border-border bg-surface text-muted transition-transform duration-300 ease-[var(--ease)] group-open:rotate-45">
                      +
                    </span>
                  </summary>
                  <p className="enter mt-3 max-w-[620px] text-[15px] leading-relaxed text-muted">{f.a}</p>
                </details>
              </Reveal>
            ))}
          </div>
        </section>

        {/* closing CTA */}
        <section className="relative overflow-hidden border-t border-rule px-5 py-24 text-center sm:px-6">
          <div className="hatch fade-b pointer-events-none absolute inset-0 opacity-50" aria-hidden />
          <Reveal>
            <h2 className="font-display relative mx-auto max-w-[760px] text-[40px] leading-[1.02] md:text-[60px]">
              See your next audit
              <br />
              happen live.
            </h2>
          </Reveal>
          <Reveal delay={0.1} className="relative mt-9">
            <HeroStart />
            <p className="mt-1 text-[13px] text-muted">
              Already have a workspace?{" "}
              <Link href="/login" className="font-medium text-fg underline-offset-4 hover:underline">
                Log in
              </Link>
            </p>
          </Reveal>
        </section>
      </div>

      {/* footer */}
      <footer className="border-t border-rule">
        <div className="mx-auto grid max-w-[1248px] gap-10 px-6 py-12 rules-x md:grid-cols-[1.5fr_1fr_1fr_1fr]">
          <div>
            <span className="flex items-center gap-2">
              <Logo className="size-5" />
              <span className="font-display text-[17px]">Growth Intelligence</span>
            </span>
            <p className="mt-3 max-w-[280px] text-[13.5px] text-muted">Evidence-backed growth investigations for agencies.</p>
          </div>
          <FooterCol title="Product" links={[["Investigations", "#product"], ["How it works", "#how"], ["For agencies", "#agencies"]]} />
          <FooterCol title="Account" links={[["Log in", "/login"], ["Sign up", "/register"], ["Reset password", "/forgot-password"]]} />
          <FooterCol title="Help" links={[["FAQ", "#faq"], ["API reference", "/api/docs"]]} />
        </div>
        <div className="mx-auto max-w-[1248px] border-t border-rule px-6 py-5 text-[12.5px] text-subtle rules-x">
          © {new Date().getFullYear()} Growth Intelligence
        </div>
      </footer>
    </div>
  );
}

function SectionIntro({ id, title, lead, body }: { id?: string; title: [string, string]; lead: string; body: string }) {
  return (
    <section id={id} className="grid scroll-mt-20 items-end gap-8 border-t border-rule px-6 pb-12 pt-28 md:grid-cols-[1fr_380px] md:px-6 md:pt-40">
      <Reveal>
        <h2 className="font-display text-[40px] leading-[1.04] md:text-[52px]">
          {title[0]}
          <br />
          {title[1]}
        </h2>
      </Reveal>
      <Reveal delay={0.12}>
        <p className="text-[16px] font-medium">{lead}</p>
        <p className="mt-2 text-[16px] leading-relaxed text-muted">{body}</p>
      </Reveal>
    </section>
  );
}

function Cell({
  title,
  body,
  border,
  icon: Icon,
  index = 0,
}: {
  title: string;
  body: string;
  border?: boolean;
  icon?: React.ComponentType<{ className?: string }>;
  index?: number;
}) {
  return (
    <Reveal delay={index * 0.08} y={12} className={`group p-6 ${border ? "border-t border-rule md:border-l md:border-t-0" : ""}`}>
      {Icon && <Icon className="mb-4 size-5 transition-transform duration-300 ease-[var(--ease)] group-hover:-translate-y-0.5" />}
      <h3 className="text-[16px] font-medium">{title}</h3>
      <p className="mt-2 text-[15.5px] leading-relaxed text-muted">{body}</p>
    </Reveal>
  );
}

function FooterCol({ title, links }: { title: string; links: [string, string][] }) {
  return (
    <div>
      <div className="text-[13px] text-subtle">{title}</div>
      <ul className="mt-3 space-y-2 text-[14px]">
        {links.map(([l, h]) => (
          <li key={l}>
            <a href={h} className="transition-colors duration-200 hover:text-muted">
              {l}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
