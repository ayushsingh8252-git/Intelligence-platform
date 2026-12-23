import Link from "next/link";
import { Asterisk, Check } from "lucide-react";
import { Logo } from "@/components/logo";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen bg-bg lg:grid-cols-[1fr_1fr]">
      <div className="flex flex-col px-6 py-6 sm:px-12">
        <Link href="/" className="flex items-center gap-2">
          <Logo className="size-[22px]" />
          <span className="font-display text-[18px]">Growth Intelligence</span>
        </Link>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-[380px] rounded-xl border border-border bg-surface p-7 shadow-[0_1px_3px_rgb(0_0_0/0.04)]">{children}</div>
        </div>
        <p className="text-xs text-subtle">Evidence-backed growth investigations for agencies.</p>
      </div>
      <div className="relative hidden overflow-hidden border-l border-rule lg:block">
        <div className="line-grid fade-b absolute inset-0 opacity-70" />
        <div className="relative flex h-full flex-col justify-center px-14">
          <div className="max-w-[460px]">
            <h2 className="font-display text-[44px] leading-[1.02]">
              Watch the audit happen <Asterisk className="inline size-[0.6em] -translate-y-[0.05em] text-spark" strokeWidth={2.6} />
              <br />
              ship the evidence.
            </h2>
            <ul className="mt-8 divide-y divide-rule overflow-hidden rounded-xl border border-border bg-surface text-[14px]">
              {[
                "Real crawl and a recorded Chromium session",
                "Technical, content, AEO, GEO, local, competitor and conversion agents",
                "Every finding labelled: verified check, provider data or AI interpretation",
                "White-label reports and proposals priced from your catalogue",
              ].map((t) => (
                <li key={t} className="flex items-start gap-3 px-4 py-3">
                  <Check className="mt-0.5 size-4 shrink-0 text-fg" />
                  <span className="text-muted">{t}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
