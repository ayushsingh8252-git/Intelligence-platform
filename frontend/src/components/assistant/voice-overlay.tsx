"use client";

import * as React from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Check, CircleAlert, Ear, EarOff, Keyboard, Loader2, RotateCcw, X } from "lucide-react";
import { cn } from "@/lib/format";
import { EASE } from "@/components/ui";
import { Orb, type OrbMode, type OrbSignal } from "./orb";

export interface VoiceStep {
  label: string;
  state: "pending" | "done" | "error";
}

export interface VoiceResult {
  text: string;
  steps: VoiceStep[];
  error?: boolean;
  needs?: string | null;
  done?: boolean; // an investigation was started or opened
}

const DEFAULT_PROMPT = "Which company should I research?";

const WIDE = "(min-width: 640px)";
function subscribeWide(cb: () => void) {
  const mq = window.matchMedia(WIDE);
  mq.addEventListener("change", cb);
  return () => mq.removeEventListener("change", cb);
}
const readWide = () => window.matchMedia(WIDE).matches;

/**
 * Full-screen voice mode, in the manner of Siri: the page dims behind frosted white, a rainbow glow runs round the
 * screen edge and swells with your voice, the orb sits in the middle, and what you say appears in large type as you
 * say it. Just say a company name ("Blue Bottle Coffee") or a website and the investigation starts.
 *
 * Purely presentational: the parent owns speech recognition, the command request and navigation.
 */
export function VoiceOverlay({
  mode,
  signal,
  capturing,
  busy,
  interim,
  pending,
  result,
  error,
  wakeEnabled,
  onToggleWake,
  onTalk,
  onType,
  onClose,
  canRun,
}: {
  mode: OrbMode;
  signal: React.RefObject<OrbSignal>;
  capturing: boolean;
  busy: boolean;
  interim: string;
  pending: string | null;
  result: VoiceResult | null;
  error: string | null;
  wakeEnabled: boolean;
  onToggleWake: () => void;
  onTalk: () => void;
  onType: () => void;
  onClose: () => void;
  canRun: boolean;
}) {
  const reduce = useReducedMotion();
  const dialogRef = React.useRef<HTMLDivElement>(null);
  const orbRef = React.useRef<HTMLButtonElement>(null);
  const wide = React.useSyncExternalStore(subscribeWide, readWide, () => true);
  const orbSize = wide ? 220 : 172;

  // focus the orb when the overlay opens, keep Tab inside the dialog, and hold the page still underneath
  React.useEffect(() => {
    requestAnimationFrame(() => orbRef.current?.focus({ preventScroll: true }));
    const root = document.documentElement;
    const prev = root.style.overflow;
    root.style.overflow = "hidden";
    return () => {
      root.style.overflow = prev;
    };
  }, []);
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "Tab" || !dialogRef.current) return;
    const items = Array.from(dialogRef.current.querySelectorAll<HTMLElement>("button:not([disabled]),[href]"));
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  // What the big line says, in priority order: your words as you speak, the request being worked on, the answer,
  // and otherwise the question being asked.
  const asking = result?.needs ? result.text : DEFAULT_PROMPT;
  let headline: string;
  let headlineKind: "speech" | "pending" | "answer" | "prompt";
  if (capturing && interim) {
    headline = `“${interim}”`;
    headlineKind = "speech";
  } else if (busy && pending) {
    headline = `“${pending}”`;
    headlineKind = "pending";
  } else if (capturing) {
    headline = asking;
    headlineKind = "prompt";
  } else if (result) {
    headline = result.text;
    headlineKind = "answer";
  } else {
    headline = DEFAULT_PROMPT;
    headlineKind = "prompt";
  }

  const status = busy
    ? "Finding the website and starting the investigation…"
    : capturing
      ? interim
        ? "Listening…"
        : canRun
          ? "Listening. Just say a company name, or a website."
          : "Listening. Your role can open investigations but not start new ones."
      : result?.done
        ? "Opening the live studio…"
        : result?.needs
          ? "Tap the orb to answer"
          : "Tap the orb to talk";

  return (
    <motion.div
      ref={dialogRef}
      role="dialog"
      aria-modal="true"
      aria-label="Voice assistant"
      id="gi-voice"
      onKeyDown={onKeyDown}
      className="fixed inset-0 z-[70] overflow-hidden print:hidden"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: reduce ? 0.1 : 0.28, ease: EASE }}
    >
      {/* frosted white backdrop: tapping it dismisses, like Siri */}
      <div className="absolute inset-0 bg-white/80 backdrop-blur-2xl" onClick={onClose} aria-hidden data-testid="voice-backdrop" />
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(38% 34% at 50% 54%, rgba(42,78,239,0.10), transparent 70%), radial-gradient(26% 26% at 62% 44%, rgba(255,45,149,0.08), transparent 70%), radial-gradient(26% 26% at 38% 62%, rgba(34,211,238,0.09), transparent 70%)",
        }}
      />
      <EdgeGlow mode={mode} signal={signal} />

      {/* top bar */}
      <div className="absolute inset-x-0 top-0 flex items-center justify-between gap-3 p-4 sm:p-6">
        <button
          type="button"
          role="switch"
          aria-checked={wakeEnabled}
          onClick={onToggleWake}
          className={cn(
            "inline-flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-[12.5px] font-medium shadow-[0_1px_2px_rgb(0_0_0/0.04)] transition-colors",
            wakeEnabled ? "border-ok/40 bg-ok-bg text-ok" : "border-border bg-white/80 text-muted hover:text-fg",
          )}
        >
          {wakeEnabled ? <Ear className="size-3.5" /> : <EarOff className="size-3.5" />}
          {wakeEnabled ? "Listening for “Hey Ayush”" : "Listen for “Hey Ayush”"}
        </button>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close voice assistant"
          className="grid size-10 place-items-center rounded-full border border-border bg-white/80 text-muted shadow-[0_1px_2px_rgb(0_0_0/0.04)] transition-colors hover:text-fg"
        >
          <X className="size-[18px]" />
        </button>
      </div>

      {/* centre stage */}
      <div className="pointer-events-none relative mx-auto flex h-full max-w-[880px] flex-col items-center justify-center px-6 pb-24 pt-20 text-center">
        <div className="pointer-events-auto flex min-h-[132px] w-full flex-col items-center justify-end">
          <AnimatePresence mode="wait" initial={false}>
            <motion.p
              key={headlineKind + (headlineKind === "speech" ? "" : headline)}
              initial={reduce ? { opacity: 0 } : { opacity: 0, y: 10, filter: "blur(4px)" }}
              animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
              exit={reduce ? { opacity: 0 } : { opacity: 0, y: -8, filter: "blur(4px)" }}
              transition={{ duration: 0.28, ease: EASE }}
              className={cn(
                "font-display line-clamp-3 max-w-full text-balance leading-[1.08] tracking-[-0.01em]",
                headlineKind === "answer"
                  ? "text-[22px] sm:text-[30px]"
                  : "text-[30px] sm:text-[46px]",
                headlineKind === "pending" ? "text-muted" : "text-fg",
                result?.error && headlineKind === "answer" && "text-err",
              )}
              data-testid="voice-headline"
            >
              {headline}
            </motion.p>
          </AnimatePresence>
        </div>

        <button
          ref={orbRef}
          type="button"
          onClick={onTalk}
          aria-label={capturing ? "Stop listening and send" : "Talk (Alt+A)"}
          aria-pressed={capturing}
          className="pointer-events-auto my-7 rounded-full transition-transform duration-200 hover:scale-[1.02] active:scale-[0.98]"
          style={{ borderRadius: 9999 }}
        >
          <motion.div
            animate={{ scale: capturing ? 1.06 : busy ? 0.97 : 1 }}
            transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 220, damping: 18 }}
          >
            <Orb mode={mode} signal={signal} size={orbSize} />
          </motion.div>
        </button>

        <div className="pointer-events-auto flex min-h-[88px] w-full max-w-[520px] flex-col items-center gap-3" aria-live="polite">
          <p className="flex items-center gap-2 text-[14px] font-medium text-muted" data-testid="voice-status">
            {busy ? (
              <Loader2 className="size-4 animate-spin text-accent" />
            ) : capturing ? (
              <span className="relative flex size-2.5">
                <span className="absolute inline-flex size-full animate-ping rounded-full bg-accent/60" />
                <span className="relative inline-flex size-2.5 rounded-full bg-accent" />
              </span>
            ) : null}
            {status}
          </p>
          {error && (
            <p role="alert" className="flex items-start gap-1.5 rounded-xl bg-err-bg px-3 py-2 text-left text-[13px] text-err">
              <CircleAlert className="mt-px size-4 shrink-0" />
              {error}
            </p>
          )}
          {result && !capturing && !busy && result.steps.length > 0 && (
            <motion.ol
              initial={reduce ? false : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25, ease: EASE }}
              className="flex flex-wrap justify-center gap-1.5"
              aria-label="Progress"
            >
              {result.steps.map((s) => (
                <li
                  key={s.label}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px]",
                    s.state === "error" ? "border-err/30 bg-err-bg text-err" : "border-border bg-white/80 text-muted",
                  )}
                >
                  {s.state === "done" ? <Check className="size-3.5 text-ok" /> : s.state === "error" ? <CircleAlert className="size-3.5" /> : <Loader2 className="size-3.5 animate-spin" />}
                  {s.label}
                </li>
              ))}
            </motion.ol>
          )}
          {result?.error && !capturing && !busy && (
            <button
              type="button"
              onClick={onTalk}
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-fg px-4 text-[13px] font-medium text-bg hover:bg-fg/85"
            >
              <RotateCcw className="size-3.5" /> Try again
            </button>
          )}
        </div>
      </div>

      {/* bottom bar */}
      <div className="absolute inset-x-0 bottom-0 flex flex-col items-center gap-2 p-5 pb-[max(env(safe-area-inset-bottom),20px)]">
        <button
          type="button"
          onClick={onType}
          className="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-white/80 px-3.5 text-[12.5px] font-medium text-muted shadow-[0_1px_2px_rgb(0_0_0/0.04)] transition-colors hover:text-fg"
        >
          <Keyboard className="size-3.5" /> Type instead
        </button>
        <p className="text-[11.5px] text-subtle">Speech is transcribed by your browser. Alt+A to talk · Esc to close</p>
      </div>
    </motion.div>
  );
}

/** The rainbow ring round the screen edge; its thickness and glow follow the live mic / speech level. */
function EdgeGlow({ mode, signal }: { mode: OrbMode; signal: React.RefObject<OrbSignal> }) {
  const ref = React.useRef<HTMLDivElement>(null);
  const modeRef = React.useRef(mode);
  React.useEffect(() => {
    modeRef.current = mode;
  }, [mode]);

  React.useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      el.style.setProperty("--level", "0.25");
      return;
    }
    let raf = 0;
    let lvl = 0;
    const tick = (now: number) => {
      const s = signal.current;
      const m = modeRef.current;
      const target =
        m === "listening"
          ? Math.min(1, 0.14 + (s?.mic ?? 0) * 1.05)
          : m === "speaking"
            ? Math.min(1, 0.25 + (s?.speak ?? 0) * 0.6)
            : m === "thinking"
              ? 0.36 + 0.16 * Math.sin(now / 260)
              : m === "error"
                ? 0.3
                : 0.12;
      lvl += (target - lvl) * (target > lvl ? 0.35 : 0.08);
      el.style.setProperty("--level", lvl.toFixed(3));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [signal]);

  return (
    <div ref={ref} className="siri-edge" data-mode={mode} aria-hidden>
      <div className="siri-glow">
        <div className="siri-ring" />
      </div>
      <div className="siri-ring" />
    </div>
  );
}
