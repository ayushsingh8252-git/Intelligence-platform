import Link from "next/link";
import { Asterisk, Check } from "lucide-react";
import { Logo } from "@/components/logo";
import { ProviderIcon } from "@/components/brand-icons";

const POINTS = [
  "Paste a website and the investigation starts. Nothing else to fill in",
  "Real crawl and a recorded Chromium session you can watch live",
  "Every finding labelled: verified check, provider data or AI interpretation",
  "White-label reports and proposals priced from your catalogue",
];

/** Engines and data sources the platform calls (model chains in the API settings, plus SerpApi for Google results). */
const ENGINES = [
  { p: "gemini", label: "Gemini" },
  { p: "openai", label: "GPT-OSS" },
  { p: "qwen", label: "Qwen" },
  { p: "groq", label: "Groq" },
  { p: "google", label: "Google results" },
];

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh bg-bg lg:grid-cols-[1fr_1fr]">
      <div className="flex flex-col px-5 py-6 sm:px-12">
        <Link href="/" className="press flex w-fit items-center gap-2">
          <Logo className="size-[22px]" animated />
          <span className="font-display text-[18px]">Growth Intelligence</span>
        </Link>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="enter w-full max-w-[380px] rounded-2xl border border-border bg-surface p-6 shadow-[0_1px_2px_rgb(0_0_0/0.03),0_24px_60px_-36px_rgb(0_0_0/0.22)] sm:p-7">
            {children}
          </div>
        </div>
        <p className="text-xs text-subtle">Evidence-backed growth investigations for agencies.</p>
      </div>
      <div className="relative hidden overflow-hidden border-l border-border bg-bg-subtle lg:block">
        <div className="line-grid fade-b absolute inset-0 opacity-60" aria-hidden />
        <div className="relative flex h-full flex-col justify-center px-14">
          <div className="max-w-[520px]">
            <h2 className="enter-rise font-display text-[42px] leading-[1.04]">
              Watch the audit happen{" "}
              <Asterisk className="spin-slow inline size-[0.6em] -translate-y-[0.05em] text-spark" strokeWidth={2.6} aria-hidden />
              <br />
              ship the evidence.
            </h2>
            <ul className="mt-8 divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface text-[14px] shadow-card">
              {POINTS.map((t, i) => (
                <li key={t} className="enter flex items-start gap-3 px-4 py-3" style={{ ["--i" as string]: i + 2 } as React.CSSProperties}>
                  <Check className="mt-0.5 size-4 shrink-0 text-fg" />
                  <span className="text-muted">{t}</span>
                </li>
              ))}
            </ul>
            <div className="enter mt-8" style={{ ["--i" as string]: 7 } as React.CSSProperties}>
              <div className="text-[12px] text-subtle">Runs on</div>
              <div className="mt-2.5 flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-muted">
                {ENGINES.map((e) => (
                  <span key={e.p} className="inline-flex items-center gap-1.5">
                    <ProviderIcon provider={e.p} className="size-4" />
                    {e.label}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
