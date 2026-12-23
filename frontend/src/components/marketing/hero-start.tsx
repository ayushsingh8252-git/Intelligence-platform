"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Globe, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { normalizeSite } from "@/components/quick-start";
import { EASE } from "@/components/ui";

/**
 * Landing-page URL box. Signed-in users go straight to the live studio; everyone else signs up first and the
 * investigation starts the moment the workspace exists.
 */
export function HeroStart({ className, autoFocus }: { className?: string; autoFocus?: boolean }) {
  const router = useRouter();
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const errId = React.useId();

  async function go(raw: string) {
    const site = normalizeSite(raw);
    if (!site.ok) {
      setError(site.error);
      return;
    }
    setError(null);
    setBusy(true);
    const target = `/investigations/new?url=${encodeURIComponent(site.url)}&go=1`;
    const signedIn = await api("/auth/me", { workspace: null }).then(
      () => true,
      () => false,
    );
    router.push(signedIn ? target : `/register?next=${encodeURIComponent(target)}`);
  }

  return (
    <div className={cn("mx-auto w-full max-w-[560px]", className)}>
      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void go(value);
        }}
        className={cn(
          "group/hs relative flex h-[60px] items-center gap-2 rounded-2xl border bg-surface pl-4 pr-1.5 text-left",
          "shadow-[0_1px_2px_rgb(0_0_0/0.04),0_18px_50px_-28px_rgb(0_0_0/0.35)] transition-[border-color,box-shadow] duration-200 ease-[var(--ease)]",
          "focus-within:border-border-strong focus-within:shadow-[0_0_0_4px_var(--ring),0_18px_50px_-28px_rgb(0_0_0/0.35)]",
          error ? "border-err/60" : "border-border",
        )}
      >
        <Globe className="size-5 shrink-0 text-subtle transition-colors group-focus-within/hs:text-fg" aria-hidden />
        <label htmlFor={`${errId}-in`} className="sr-only">
          Website to investigate
        </label>
        <input
          id={`${errId}-in`}
          type="text"
          inputMode="url"
          autoComplete="url"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="go"
          autoFocus={autoFocus}
          placeholder="Paste your client's website"
          value={value}
          readOnly={busy}
          aria-invalid={!!error}
          aria-describedby={error ? errId : undefined}
          onChange={(e) => {
            setValue(e.target.value);
            if (error) setError(null);
          }}
          onPaste={(e) => {
            const text = e.clipboardData.getData("text");
            const site = normalizeSite(text);
            if (e.currentTarget.value || !site.ok) return;
            e.preventDefault();
            setValue(site.url.replace(/\/$/, ""));
            setTimeout(() => void go(site.url), 280);
          }}
          className="h-full min-w-0 flex-1 bg-transparent text-[16px] text-fg outline-none placeholder:text-subtle no-focus-ring sm:text-[17px]"
        />
        <button
          type="submit"
          disabled={busy}
          className="press inline-flex h-12 shrink-0 items-center gap-1.5 rounded-xl bg-fg px-3.5 text-[15px] font-medium text-bg hover:bg-fg/85 disabled:opacity-80 sm:px-5"
        >
          {busy ? <Loader2 className="size-4 animate-spin" /> : null}
          <span className="hidden sm:inline">Investigate</span>
          {!busy && <ArrowRight className="size-4" aria-hidden />}
          <span className="sr-only sm:hidden">Investigate</span>
        </button>
      </form>
      <div className="mt-2.5 min-h-5 text-center text-[12.5px]">
        <AnimatePresence mode="wait" initial={false}>
          {error ? (
            <motion.p key="e" id={errId} role="alert" className="text-err" initial={{ opacity: 0, y: -3 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2, ease: EASE }}>
              {error}
            </motion.p>
          ) : (
            <motion.p key="h" className="text-subtle" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              No brief, no setup. Paste a URL and the investigation starts.
            </motion.p>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
