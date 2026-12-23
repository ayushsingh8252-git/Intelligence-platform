import Link from "next/link";
import { Logo } from "@/components/logo";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_1.05fr]">
      <div className="flex flex-col px-6 py-6 sm:px-12">
        <Link href="/" className="flex items-center gap-2">
          <Logo className="size-6" />
          <span className="text-sm font-semibold tracking-tight">Growth Intelligence</span>
        </Link>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-[380px]">{children}</div>
        </div>
        <p className="text-xs text-subtle">Evidence-backed growth investigations for agencies.</p>
      </div>
      <div className="relative hidden overflow-hidden border-l border-border bg-bg-subtle lg:block">
        <div className="dot-grid absolute inset-0 opacity-70" />
        <div className="relative flex h-full flex-col justify-center px-14">
          <div className="max-w-md">
            <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs text-muted shadow-card">
              <span className="size-1.5 rounded-full bg-accent" /> Ten specialist agents, one evidence trail
            </div>
            <h2 className="text-3xl font-semibold leading-tight tracking-tight text-fg">
              Watch the investigation happen. Ship the report with every claim traced to evidence.
            </h2>
            <ul className="mt-8 space-y-3 text-sm text-muted">
              {[
                "Real crawl and live Chromium inspection with session recording",
                "Technical, content, AEO, GEO, local, competitor and conversion agents",
                "Findings labelled as verified checks, provider data or AI interpretation",
                "White-label PDF reports and proposals priced from your own catalogue",
              ].map((t) => (
                <li key={t} className="flex items-start gap-2.5">
                  <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-accent" />
                  {t}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
