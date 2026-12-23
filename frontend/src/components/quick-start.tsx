"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import { ArrowRight, ChevronDown, CornerDownLeft, Globe, Loader2 } from "lucide-react";
import { api, ApiError, errorMessage } from "@/lib/api";
import { cn } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Client, Investigation } from "@/lib/types";
import { EASE, Field, Input, Segmented, Select } from "@/components/ui";

/* ------------------------------------------------------------------ URL handling */
export type SiteCheck = { ok: true; url: string; host: string } | { ok: false; error: string };

const HOST_RE = /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$/;

/** Turn whatever was typed or pasted ("example.com", "www.example.com/page", "Visit https://x.io") into a public https URL. */
export function normalizeSite(raw: string): SiteCheck {
  let t = raw.trim();
  if (!t) return { ok: false, error: "Paste a website address to investigate." };
  if (/\s/.test(t)) {
    const m = t.match(/https?:\/\/[^\s<>"']+|(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:[/?#][^\s<>"']*)?/i);
    if (!m) return { ok: false, error: "That doesn't look like a website address. Try example.com" };
    t = m[0];
  }
  t = t.replace(/[)\],.;:!?'"]+$/, "");
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(t)) {
    if (/^[a-z][a-z0-9+.-]*:(?!\d)/i.test(t)) return { ok: false, error: "Only http and https websites can be investigated." };
    t = `https://${t.replace(/^\/+/, "")}`;
  }
  let u: URL;
  try {
    u = new URL(t);
  } catch {
    return { ok: false, error: "That doesn't look like a website address. Try example.com" };
  }
  if (u.protocol !== "http:" && u.protocol !== "https:") return { ok: false, error: "Only http and https websites can be investigated." };
  if (u.username || u.password) return { ok: false, error: "Remove the username and password from the address." };
  const host = u.hostname.toLowerCase().replace(/\.$/, "");
  if (
    host === "localhost" ||
    /\.(local|localhost|internal|lan|home|test|invalid|example)$/.test(host) ||
    /^\d{1,3}(\.\d{1,3}){3}$/.test(host) ||
    host.startsWith("[")
  )
    return { ok: false, error: "Use a public website. Local, private and IP addresses are blocked." };
  if (!HOST_RE.test(host)) return { ok: false, error: "Enter a full domain, like example.com" };
  u.hash = "";
  return { ok: true, url: u.toString(), host: host.replace(/^www\./, "") };
}

/* ------------------------------------------------------------------ advanced options */
export interface QuickStartOptions {
  client_id: string;
  city: string;
  country: string;
  depth: "" | "quick" | "standard" | "deep";
}
const EMPTY_OPTS: QuickStartOptions = { client_id: "", city: "", country: "", depth: "" };

function needsBusinessName(e: unknown) {
  if (!(e instanceof ApiError) || e.status !== 422) return false;
  return JSON.stringify(e.data ?? "").includes("business_name");
}

/** POST /investigations with only what the user gave us. Everything else is inferred from the site. */
async function startInvestigation(site: { url: string; host: string }, opts: QuickStartOptions): Promise<Investigation> {
  const body: Record<string, unknown> = { url: site.url };
  if (opts.client_id) {
    body.client_id = opts.client_id;
    body.create_client = false;
  }
  if (opts.city.trim()) body.city = opts.city.trim();
  if (opts.country.trim()) body.country = opts.country.trim();
  if (opts.depth) body.depth = opts.depth;
  try {
    return await api<Investigation>("/investigations", { method: "POST", body });
  } catch (e) {
    // Older API builds still require business_name: fall back to the domain, which the crawl then refines.
    if (needsBusinessName(e)) return api<Investigation>("/investigations", { method: "POST", body: { ...body, business_name: site.host } });
    throw e;
  }
}

function runningConflict(e: unknown): { id: string; message: string } | null {
  if (!(e instanceof ApiError) || e.status !== 409) return null;
  try {
    const d = JSON.parse((e.data as { detail: string }).detail);
    return d?.id ? { id: String(d.id), message: String(d.message ?? "Already running") } : null;
  } catch {
    return null;
  }
}

/* ------------------------------------------------------------------ component */
export function QuickStart({
  size = "lg",
  autoFocus,
  initialUrl = "",
  initialOptions,
  autoStart,
  advanced = true,
  hotkey,
  className,
  placeholder = "Paste a website URL",
}: {
  size?: "lg" | "md";
  autoFocus?: boolean;
  initialUrl?: string;
  initialOptions?: Partial<QuickStartOptions>;
  /** Start immediately with initialUrl (used after sign-up from the landing page). */
  autoStart?: boolean;
  advanced?: boolean;
  /** Focus the input when "/" is pressed outside other fields. */
  hotkey?: boolean;
  className?: string;
  placeholder?: string;
}) {
  const router = useRouter();
  const inputRef = React.useRef<HTMLInputElement>(null);
  const [value, setValue] = React.useState(initialUrl);
  const [error, setError] = React.useState<string | null>(null);
  const [opts, setOpts] = React.useState<QuickStartOptions>({ ...EMPTY_OPTS, ...initialOptions });
  const [open, setOpen] = React.useState(false);
  const errId = React.useId();
  const advId = React.useId();
  const pasteTimer = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  React.useEffect(() => setValue((v) => v || initialUrl), [initialUrl]);
  React.useEffect(() => {
    if (initialOptions) setOpts((o) => ({ ...o, ...initialOptions }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialOptions?.client_id, initialOptions?.city, initialOptions?.country]);

  const clients = useQuery({
    queryKey: useWsKey("clients", ""),
    queryFn: () => api<Client[]>("/clients"),
    enabled: open || !!opts.client_id,
  });

  const start = useMutation({
    mutationFn: (site: { url: string; host: string }) => startInvestigation(site, opts),
    onSuccess: (inv) => router.push(`/investigations/${inv.id}?tab=studio`),
    onError: (e) => {
      const running = runningConflict(e);
      if (running) {
        toast.message("Already running", { description: "Opened the live investigation of this site." });
        router.push(`/investigations/${running.id}?tab=studio`);
        return;
      }
      setError(errorMessage(e));
      inputRef.current?.focus();
    },
  });
  const busy = start.isPending || start.isSuccess;

  const submit = React.useCallback(
    (raw: string) => {
      if (busy) return;
      const site = normalizeSite(raw);
      if (!site.ok) {
        setError(site.error);
        inputRef.current?.focus();
        return;
      }
      setError(null);
      setValue(site.url.replace(/\/$/, ""));
      start.mutate(site);
    },
    [busy, start],
  );

  // Start once from a deep link (?url=…&go=1).
  const autoStarted = React.useRef(false);
  React.useEffect(() => {
    if (autoStart && initialUrl && !autoStarted.current) {
      autoStarted.current = true;
      // Drop ?go=1 so Back or a reload doesn't start a second run.
      window.history.replaceState(window.history.state, "", window.location.pathname);
      submit(initialUrl);
    }
  }, [autoStart, initialUrl, submit]);

  React.useEffect(() => {
    if (!hotkey) return;
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
      if (t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
      e.preventDefault();
      inputRef.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hotkey]);

  React.useEffect(() => () => (pasteTimer.current ? clearTimeout(pasteTimer.current) : undefined), []);

  const preview = value.trim() ? normalizeSite(value) : null;
  const lg = size === "lg";

  return (
    <div className={cn("w-full", className)}>
      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          submit(value);
        }}
        className={cn(
          "group/qs relative flex items-center gap-2 rounded-2xl border bg-surface pl-4 pr-1.5 transition-[border-color,box-shadow] duration-200 ease-[var(--ease)]",
          "focus-within:border-border-strong focus-within:shadow-[0_0_0_4px_var(--ring),0_8px_30px_-12px_rgb(0_0_0/0.18)]",
          lg ? "h-[60px] shadow-[0_1px_2px_rgb(0_0_0/0.04),0_12px_40px_-24px_rgb(0_0_0/0.25)]" : "h-12 shadow-card",
          error ? "border-err/60" : "border-border",
        )}
      >
        <Globe
          className={cn("shrink-0 text-subtle transition-colors duration-200 group-focus-within/qs:text-fg", lg ? "size-5" : "size-4")}
          aria-hidden
        />
        <label htmlFor={`${errId}-input`} className="sr-only">
          Website to investigate
        </label>
        <input
          id={`${errId}-input`}
          ref={inputRef}
          type="text"
          inputMode="url"
          autoComplete="url"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="go"
          autoFocus={autoFocus}
          readOnly={busy}
          placeholder={placeholder}
          value={value}
          aria-invalid={!!error}
          aria-describedby={error ? errId : undefined}
          onChange={(e) => {
            setValue(e.target.value);
            if (error) setError(null);
            if (pasteTimer.current) clearTimeout(pasteTimer.current);
          }}
          onPaste={(e) => {
            const text = e.clipboardData.getData("text");
            const el = e.currentTarget;
            const replacesAll = !el.value || (el.selectionStart === 0 && el.selectionEnd === el.value.length);
            const site = normalizeSite(text);
            if (!replacesAll || !site.ok) return;
            // Paste-to-start: a clean URL pasted into an empty field starts right away.
            e.preventDefault();
            setValue(site.url.replace(/\/$/, ""));
            setError(null);
            if (pasteTimer.current) clearTimeout(pasteTimer.current);
            pasteTimer.current = setTimeout(() => submit(site.url), 280);
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              if (pasteTimer.current) clearTimeout(pasteTimer.current);
              if (!busy) {
                setValue("");
                setError(null);
              }
            }
          }}
          className={cn(
            "h-full min-w-0 flex-1 bg-transparent text-fg outline-none placeholder:text-subtle no-focus-ring",
            lg ? "text-[16px] sm:text-[17px]" : "text-[15px] sm:text-sm",
          )}
        />
        <button
          type="submit"
          disabled={busy}
          aria-label="Investigate"
          className={cn(
            "press inline-flex shrink-0 items-center justify-center gap-1.5 rounded-xl bg-fg font-medium text-bg shadow-[0_1px_2px_rgb(0_0_0/0.15)] hover:bg-fg/85 disabled:opacity-80",
            lg ? "h-12 px-3.5 text-[15px] sm:px-5" : "h-9 px-3 text-[13.5px]",
          )}
        >
          {busy ? <Loader2 className="size-4 animate-spin" /> : <ArrowRight className="size-4 sm:hidden" />}
          <span className="hidden sm:inline">{busy ? "Starting" : "Investigate"}</span>
          {!busy && lg && <CornerDownLeft className="hidden size-3.5 opacity-50 sm:inline" aria-hidden />}
        </button>
        {busy && (
          <span className="progress-line pointer-events-none absolute inset-x-5 -bottom-px h-[2px] rounded-full" aria-hidden />
        )}
      </form>

      <div className={cn("flex min-h-6 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-1", lg ? "mt-2.5" : "mt-1.5")}>
        <AnimatePresence mode="wait" initial={false}>
          {error ? (
            <motion.p
              key="err"
              id={errId}
              role="alert"
              className="text-[12.5px] text-err"
              initial={{ opacity: 0, y: -3 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2, ease: EASE }}
            >
              {error}
            </motion.p>
          ) : busy ? (
            <motion.p key="busy" className="text-shimmer text-[12.5px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              Starting the agent team on {preview?.ok ? preview.host : "the site"}…
            </motion.p>
          ) : preview?.ok ? (
            <motion.p
              key="ok"
              className="truncate text-[12.5px] text-subtle"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.15 }}
            >
              Investigating <span className="font-medium text-muted">{preview.url.replace(/\/$/, "")}</span>
            </motion.p>
          ) : (
            <motion.p key="hint" className="text-[12.5px] text-subtle" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              {lg ? "Paste a link to start. Business, location and services are read from the site." : hotkey ? "Press / to jump here from anywhere on this page." : "Paste a link and press Enter."}
            </motion.p>
          )}
        </AnimatePresence>
        {advanced && (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={advId}
            onClick={() => setOpen((o) => !o)}
            className="press inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[12.5px] text-muted hover:bg-bg-subtle hover:text-fg"
          >
            Advanced options
            {(opts.client_id || opts.city || opts.country || opts.depth) && <span className="size-1.5 rounded-full bg-accent" aria-label="(set)" />}
            <ChevronDown className={cn("size-3.5 transition-transform duration-300 ease-[var(--ease)]", open && "rotate-180")} />
          </button>
        )}
      </div>

      <AnimatePresence initial={false}>
        {advanced && open && (
          <motion.div
            id={advId}
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4, transition: { duration: 0.12 } }}
            transition={{ duration: 0.3, ease: EASE }}
            className="mt-3 rounded-xl border border-border bg-bg-subtle p-4"
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Client" hint="Auto: matched by website, or created from the site." className="sm:col-span-2">
                <Select value={opts.client_id} onChange={(e) => setOpts({ ...opts, client_id: e.target.value })}>
                  <option value="">Auto</option>
                  {(clients.data ?? []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="City" hint="Auto: read from the site.">
                <Input value={opts.city} placeholder="Auto" onChange={(e) => setOpts({ ...opts, city: e.target.value })} />
              </Field>
              <Field label="Country" hint="Auto: read from the site.">
                <Input value={opts.country} placeholder="Auto" onChange={(e) => setOpts({ ...opts, country: e.target.value })} />
              </Field>
              <div className="sm:col-span-2">
                <div className="mb-1.5 text-[13px] font-medium text-fg">Depth</div>
                <Segmented
                  value={opts.depth || "auto"}
                  onChange={(v) => setOpts({ ...opts, depth: v === "auto" ? "" : (v as QuickStartOptions["depth"]) })}
                  options={[
                    { value: "auto", label: "Auto" },
                    { value: "quick", label: "Quick" },
                    { value: "standard", label: "Standard" },
                    { value: "deep", label: "Deep" },
                  ]}
                />
                <p className="mt-1.5 text-xs text-subtle">Auto runs a standard investigation: key pages, live browser and the full agent team.</p>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
