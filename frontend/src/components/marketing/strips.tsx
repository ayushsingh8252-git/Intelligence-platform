import { ProviderIcon } from "@/components/brand-icons";

/**
 * What the platform really calls: the Gemini and Groq model chains in the API settings (Gemini, OpenAI's
 * open-weight GPT-OSS and Qwen, the latter two served by Groq) and SerpApi for live Google results.
 */
const ENGINES = [
  { p: "gemini", name: "Gemini", note: "with Google Search grounding" },
  { p: "openai", name: "GPT-OSS", note: "OpenAI open-weight, on Groq" },
  { p: "qwen", name: "Qwen", note: "open-weight, on Groq" },
  { p: "groq", name: "Groq", note: "fast inference" },
  { p: "google", name: "Google results", note: "live, via SerpApi" },
];

export function EnginesStrip() {
  return (
    <div className="mx-auto mt-12 max-w-[1040px]">
      <div className="text-center text-[12.5px] text-subtle">Models and data sources each investigation calls</div>
      <ul className="mx-auto mt-4 grid w-fit grid-cols-2 gap-x-5 gap-y-3 sm:flex sm:w-auto sm:flex-wrap sm:items-center sm:justify-center sm:gap-x-7">
        {ENGINES.map((e, i) => (
          <li
            key={e.p}
            className="enter-rise group flex items-center gap-2"
            style={{ ["--i" as string]: i, ["--d" as string]: "520ms" } as React.CSSProperties}
            title={`${e.name}: ${e.note}`}
          >
            <span className="grid size-8 place-items-center rounded-lg border border-border bg-surface shadow-card transition-transform duration-300 ease-[var(--ease)] group-hover:-translate-y-0.5">
              <ProviderIcon provider={e.p} className="size-[18px]" />
            </span>
            <span className="text-left leading-tight">
              <span className="block text-[13.5px] font-medium text-fg">{e.name}</span>
              <span className="block text-[11.5px] text-subtle">{e.note}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Ticker of plain platform facts (no customer claims, no numbers we don't measure). */
const FACTS = [
  "13 specialist agents per investigation",
  "A recorded Chromium session for every run",
  "Every finding labelled by evidence type",
  "Contradicted claims dismissed before they reach a report",
  "Live Google results via SerpApi",
  "Gemini with Google Search grounding",
  "No estimated rankings, traffic or reviews",
  "Every model call logged with tokens and latency",
  "White-label PDF reports",
  "Expiring share links with optional passcode",
  "Online proposal acceptance",
];

export function FactsMarquee() {
  const row = (hidden?: boolean) => (
    <ul className="flex shrink-0 items-center" aria-hidden={hidden || undefined}>
      {FACTS.map((f) => (
        <li key={f} className="flex items-center gap-3 whitespace-nowrap px-5 text-[14px] text-muted">
          <span className="size-1 rounded-full bg-spark" aria-hidden />
          {f}
        </li>
      ))}
    </ul>
  );
  return (
    <div className="marquee-mask overflow-hidden rule-t rule-b py-4" aria-label="Platform facts">
      <div className="marquee" style={{ ["--marquee-duration" as string]: "60s" } as React.CSSProperties}>
        {row()}
        {row(true)}
      </div>
    </div>
  );
}
