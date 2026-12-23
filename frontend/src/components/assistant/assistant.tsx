"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Check, CircleAlert, Ear, EarOff, Loader2, Mic, MicOff, Send, Square, X } from "lucide-react";
import { ApiError, errorMessage } from "@/lib/api";
import { MAX_COMMAND, RESOLVED_LABEL, sendCommand, type AssistantReply } from "@/lib/assistant";
import { cn } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { StreamState } from "@/lib/stream";
import { LiveFeed } from "./live-feed";
import { Orb, type OrbMode } from "./orb";
import { useVoice } from "./use-voice";

interface Step {
  label: string;
  state: "pending" | "done" | "error";
}
interface Msg {
  id: number;
  role: "user" | "assistant";
  text: string;
  via?: "voice" | "text";
  error?: boolean;
  steps?: Step[];
}

const SHORTCUT_LABEL = "Alt+A";
// the framework's dev-mode indicator sits in the bottom-right corner; keep clear of it during development
const DEV_OFFSET = process.env.NODE_ENV === "development" ? 72 : 20;
const FOLLOW_UP = /^which (company or )?website\??$/i;
const COMMAND_VERB = /^(research|audit|analy[sz]e|investigate|check|scan|review|look|open|show|status|what|how|do|run|start)\b/i;

let msgId = 0;

function friendlyError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 404) return "The assistant service isn't available on this server yet (404). Please try again after the API is updated.";
    if (e.status === 403) return e.message || "You don't have permission to do that in this workspace.";
    if (e.status === 429) return "Too many requests. Give me a moment and try again.";
  }
  return errorMessage(e);
}

export function Assistant() {
  const { canRun, isViewer } = useSession();
  if (isViewer) return null;
  return <AssistantInner canRun={canRun} />;
}

function AssistantInner({ canRun }: { canRun: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const reduce = useReducedMotion();
  const [open, setOpen] = React.useState(false);
  const [msgs, setMsgs] = React.useState<Msg[]>([]);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null); // voice/mic problems, shown above the composer
  const [failed, setFailed] = React.useState(false); // the last command failed: tint the orb briefly
  const [text, setText] = React.useState("");
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const [stream, setStream] = React.useState<StreamState | null>(null);
  const lastNeeds = React.useRef<string | null>(null);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const fabRef = React.useRef<HTMLButtonElement>(null);
  const listRef = React.useRef<HTMLDivElement>(null);

  const pathInv = pathname?.match(/^\/investigations\/([a-z0-9]{8,})/i)?.[1] ?? null;
  const feedId = activeId ?? pathInv;

  const runRef = React.useRef<(t: string, via: "voice" | "text") => void>(() => undefined);
  const onCommand = React.useCallback((t: string) => runRef.current(t, "voice"), []);
  const onWake = React.useCallback(() => {
    setOpen(true);
    setError(null);
  }, []);
  const onError = React.useCallback((m: string) => setError(m), []);
  const voice = useVoice({ onCommand, onWake, onError });
  const { speak, startCapture, stopCapture, stopSpeaking } = voice;

  const run = React.useCallback(
    async (raw: string, via: "voice" | "text") => {
      let t = raw.trim().slice(0, MAX_COMMAND);
      if (!t || busy) return;
      // answering "Which website?" with just a name or domain continues the previous request
      if (lastNeeds.current && FOLLOW_UP.test(lastNeeds.current) && !COMMAND_VERB.test(t)) t = `research ${t}`;
      lastNeeds.current = null;
      setOpen(true);
      setError(null);
      setBusy(true);
      const userId = ++msgId;
      const botId = ++msgId;
      setMsgs((prev) => [
        ...prev.slice(-30),
        { id: userId, role: "user", text: raw.trim(), via },
        { id: botId, role: "assistant", text: "", steps: [{ label: "Understanding the request", state: "pending" }] },
      ]);
      try {
        const r: AssistantReply = await sendCommand(t);
        const steps: Step[] = [{ label: "Understood", state: "done" }];
        if (r.resolved_via) steps.push({ label: RESOLVED_LABEL[r.resolved_via] ?? "Website resolved", state: "done" });
        if (r.action === "start_investigation") steps.push({ label: "Investigation started", state: "done" });
        if (r.action === "open") steps.push({ label: "Found the investigation", state: "done" });
        setMsgs((prev) => prev.map((m) => (m.id === botId ? { ...m, text: r.reply, steps } : m)));
        lastNeeds.current = r.needs;
        if (r.investigation_id) {
          setActiveId(r.investigation_id);
          setStream(null);
        }
        if ((r.action === "start_investigation" || r.action === "open") && r.investigation_id) {
          router.push(`/investigations/${r.investigation_id}?tab=studio`);
        }
        // spoken reply; if it asked a question and we were talking, listen for the answer
        speak(r.reply, via === "voice" && r.needs ? () => void startCapture() : undefined);
      } catch (e) {
        const m = friendlyError(e);
        setMsgs((prev) =>
          prev.map((x) => (x.id === botId ? { ...x, text: m, error: true, steps: [{ label: "Request failed", state: "error" }] } : x)),
        );
        setFailed(true);
        setTimeout(() => setFailed(false), 2600);
        if (via === "voice") speak(e instanceof ApiError && e.status === 404 ? "The assistant service isn't available yet." : m);
      } finally {
        setBusy(false);
      }
    },
    [busy, router, speak, startCapture],
  );
  React.useEffect(() => {
    runRef.current = (t, via) => void run(t, via);
  }, [run]);

  // keep the newest message in view
  React.useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: reduce ? "auto" : "smooth" });
  }, [msgs, reduce, feedId, stream]);

  const close = React.useCallback(() => {
    setOpen(false);
    stopCapture(false);
    stopSpeaking();
    requestAnimationFrame(() => fabRef.current?.focus());
  }, [stopCapture, stopSpeaking]);

  // Escape closes; Alt+A toggles push-to-talk (or opens the panel where voice isn't supported)
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && open) {
        e.preventDefault();
        close();
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === "KeyA") {
        e.preventDefault();
        setOpen(true);
        if (voice.phase === "capture") stopCapture(true);
        else if (voice.supported) void startCapture();
        else requestAnimationFrame(() => inputRef.current?.focus());
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, close, voice.phase, voice.supported, startCapture, stopCapture]);

  React.useEffect(() => {
    if (open) requestAnimationFrame(() => inputRef.current?.focus({ preventScroll: true }));
  }, [open]);

  const capturing = voice.phase === "capture";
  const mode: OrbMode = (error || failed) && !busy && !capturing ? "error" : capturing ? "listening" : busy ? "thinking" : voice.speaking ? "speaking" : voice.phase === "wake" ? "armed" : "idle";
  const caption = capturing
    ? voice.interim
      ? "Listening…"
      : "Listening. Say: research a company"
    : busy
      ? "Working on it…"
      : voice.speaking
        ? "Speaking"
        : voice.phase === "wake"
          ? "Say “Hey Ayush”"
          : voice.phase === "paused" && voice.wakeEnabled
            ? "Paused"
            : voice.supported
              ? "Tap the orb or press Alt+A to talk"
              : "Type a command";

  const toggleTalk = () => {
    if (!voice.supported) {
      inputRef.current?.focus();
      return;
    }
    if (capturing) stopCapture(true);
    else void startCapture();
  };

  return (
    <>
      {/* floating orb */}
      <AnimatePresence>
        {!open && (
          <motion.div
            key="fab"
            initial={reduce ? false : { opacity: 0, scale: 0.6 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={reduce ? undefined : { opacity: 0, scale: 0.6 }}
            transition={{ type: "spring", stiffness: 380, damping: 26 }}
            className="fixed right-5 z-[60] print:hidden"
            style={{ bottom: DEV_OFFSET }}
          >
            <button
              ref={fabRef}
              type="button"
              onClick={() => setOpen(true)}
              aria-label={`Open voice assistant (${SHORTCUT_LABEL})`}
              aria-expanded={open}
              aria-controls="gi-assistant"
              title={voice.phase === "wake" ? "Listening for “Hey Ayush”" : `Voice assistant (${SHORTCUT_LABEL})`}
              style={{ borderRadius: 9999 }}
              className="group relative grid size-[60px] place-items-center rounded-full transition-transform duration-200 hover:scale-105 active:scale-95"
            >
              <Orb mode={mode} signal={voice.signal} size={60} />
              {voice.phase === "wake" && (
                <span className="absolute right-2 top-2 flex size-3.5 items-center justify-center rounded-full bg-surface shadow-card">
                  <span className="size-2 rounded-full bg-ok" />
                  <span className="sr-only">Wake word listening is on</span>
                </span>
              )}
            </button>
          </motion.div>
        )}
      </AnimatePresence>

      {/* panel */}
      <AnimatePresence>
        {open && (
          <motion.aside
            key="panel"
            id="gi-assistant"
            role="dialog"
            aria-modal="false"
            aria-label="Voice assistant"
            initial={reduce ? { opacity: 0 } : { opacity: 0, x: 28, scale: 0.98 }}
            animate={{ opacity: 1, x: 0, scale: 1 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, x: 28, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 340, damping: 32 }}
            className={cn(
              "fixed z-[60] flex flex-col overflow-hidden border border-border bg-surface shadow-pop print:hidden",
              "inset-x-0 bottom-0 h-[88dvh] rounded-t-2xl",
              "sm:inset-x-auto sm:bottom-3 sm:right-3 sm:top-3 sm:h-auto sm:w-[400px] sm:rounded-2xl",
            )}
          >
            {/* stage */}
            <div className="relative shrink-0 overflow-hidden bg-[#06070d] px-4 pb-4 pt-3 text-white">
              <div
                aria-hidden
                className="pointer-events-none absolute inset-0 opacity-70"
                style={{
                  background:
                    "radial-gradient(60% 50% at 50% 45%, rgba(42,78,239,0.35), transparent 70%), radial-gradient(40% 40% at 80% 10%, rgba(255,45,149,0.18), transparent 70%), radial-gradient(40% 40% at 15% 90%, rgba(34,211,238,0.16), transparent 70%)",
                }}
              />
              <div className="relative flex items-center justify-between">
                <span className="text-[12px] font-medium tracking-wide text-white/60">Ayush · voice assistant</span>
                <button
                  type="button"
                  onClick={close}
                  aria-label="Close assistant"
                  className="grid size-8 place-items-center rounded-full text-white/60 transition-colors hover:bg-white/10 hover:text-white"
                >
                  <X className="size-4" />
                </button>
              </div>
              <div className="relative mt-1 flex flex-col items-center">
                <button
                  type="button"
                  onClick={toggleTalk}
                  aria-label={capturing ? "Stop listening and send" : voice.supported ? `Talk (${SHORTCUT_LABEL})` : "Type a command"}
                  aria-pressed={capturing}
                  className="rounded-full focus-visible:outline-white"
                  style={{ borderRadius: 9999 }}
                >
                  <motion.div
                    animate={{ scale: capturing ? 1.08 : busy ? 0.98 : 1 }}
                    transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 220, damping: 18 }}
                  >
                    <Orb mode={mode} signal={voice.signal} size={168} />
                  </motion.div>
                </button>
                <div className="mt-1 text-[12.5px] font-medium text-white/70" aria-hidden>
                  {caption}
                </div>
                <div className="mt-1.5 min-h-[44px] max-w-full px-2 text-center text-[17px] font-medium leading-snug text-white" aria-live="polite" aria-atomic>
                  {capturing && voice.interim ? (
                    <span>“{voice.interim}”</span>
                  ) : (
                    <span className="sr-only">{caption}</span>
                  )}
                </div>
              </div>
              <div className="relative mt-2 flex items-center justify-center gap-2">
                {voice.supported ? (
                  <>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={voice.wakeEnabled}
                      onClick={() => void voice.setWakeEnabled(!voice.wakeEnabled)}
                      className={cn(
                        "inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[12px] font-medium transition-colors",
                        voice.wakeEnabled
                          ? "border-ok/50 bg-ok/15 text-[#7ef0a8]"
                          : "border-white/15 bg-white/5 text-white/75 hover:bg-white/10",
                      )}
                    >
                      {voice.wakeEnabled ? <Ear className="size-3.5" /> : <EarOff className="size-3.5" />}
                      {voice.wakeEnabled ? "Listening for “Hey Ayush”" : "Listen for “Hey Ayush”"}
                    </button>
                    <button
                      type="button"
                      onClick={toggleTalk}
                      className="inline-flex h-8 items-center gap-1.5 rounded-full border border-white/15 bg-white/5 px-3 text-[12px] font-medium text-white/80 hover:bg-white/10"
                    >
                      {capturing ? <Square className="size-3" /> : <Mic className="size-3.5" />}
                      {capturing ? "Done" : "Talk"}
                    </button>
                  </>
                ) : voice.supported === false ? (
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/5 px-3 py-1.5 text-[11.5px] text-white/75">
                    <MicOff className="size-3.5" /> Voice isn&apos;t supported in this browser. Use Chrome, Edge or Safari, or type below.
                  </span>
                ) : null}
              </div>
            </div>

            {/* conversation + live feed */}
            <div ref={listRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto bg-bg-subtle/60 px-3 py-3">
              {msgs.length === 0 && (
                <div className="rounded-xl border border-border bg-surface p-3 text-[12.5px] leading-relaxed text-muted">
                  <p className="font-medium text-fg">Try saying or typing</p>
                  <ul className="mt-1.5 space-y-1">
                    {["Hey Ayush, do the research for Blue Bottle Coffee", "Audit example.com", "Open the last investigation", "Status"].map((s) => (
                      <li key={s}>
                        <button
                          type="button"
                          onClick={() => void run(s.replace(/^Hey Ayush,\s*/i, ""), "text")}
                          disabled={busy || (!canRun && /research|audit/i.test(s))}
                          className="text-left text-accent hover:underline disabled:text-subtle disabled:no-underline"
                        >
                          “{s}”
                        </button>
                      </li>
                    ))}
                  </ul>
                  {!canRun && <p className="mt-2 text-[11.5px]">Your role can open and check investigations but not start new ones.</p>}
                </div>
              )}
              <div aria-live="polite" aria-relevant="additions text" className="space-y-2">
                {msgs.map((m) =>
                  m.role === "user" ? (
                    <div key={m.id} className="flex justify-end">
                      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-fg px-3 py-2 text-[13px] text-bg">
                        <span className="sr-only">You said: </span>
                        {m.text}
                        {m.via === "voice" && <Mic className="ml-1.5 inline size-3 opacity-60" aria-label="spoken" />}
                      </div>
                    </div>
                  ) : (
                    <div key={m.id} className="flex">
                      <div
                        className={cn(
                          "max-w-[90%] rounded-2xl rounded-bl-md border px-3 py-2 text-[13px]",
                          m.error ? "border-err/30 bg-err-bg text-err" : "border-border bg-surface text-fg",
                        )}
                      >
                        {m.steps && (
                          <ol className={cn("space-y-0.5", m.text && "mb-1.5")} aria-label="Progress">
                            {m.steps.map((s) => (
                              <li key={s.label} className="flex items-center gap-1.5 text-[11.5px] text-muted">
                                {s.state === "pending" ? (
                                  <Loader2 className="size-3 animate-spin text-accent" />
                                ) : s.state === "done" ? (
                                  <Check className="size-3 text-ok" />
                                ) : (
                                  <CircleAlert className="size-3 text-err" />
                                )}
                                {s.label}
                              </li>
                            ))}
                            {m.id === msgs[msgs.length - 1]?.id && feedId && feedId === activeId && stream && !m.error && (
                              <li className="flex items-center gap-1.5 text-[11.5px] text-muted">
                                {stream === "live" || stream === "closed" ? (
                                  <Check className="size-3 text-ok" />
                                ) : (
                                  <Loader2 className="size-3 animate-spin text-accent" />
                                )}
                                {stream === "live" ? "Streaming agents live" : stream === "closed" ? "Run finished: replaying events" : "Connecting to the live stream"}
                              </li>
                            )}
                          </ol>
                        )}
                        {m.text && <span className="sr-only">Assistant: </span>}
                        {m.text}
                      </div>
                    </div>
                  ),
                )}
              </div>
              {feedId && <LiveFeed key={feedId} id={feedId} onStream={feedId === activeId ? setStream : undefined} />}
            </div>

            {/* composer */}
            <form
              className="shrink-0 border-t border-border bg-surface p-2.5"
              onSubmit={(e) => {
                e.preventDefault();
                const t = text;
                setText("");
                void run(t, "text");
              }}
            >
              {error && (
                <p role="alert" className="mb-2 flex items-start gap-1.5 rounded-md bg-err-bg px-2 py-1.5 text-[11.5px] text-err">
                  <CircleAlert className="mt-px size-3.5 shrink-0" />
                  {error}
                </p>
              )}
              <div className="flex items-center gap-2">
                <label htmlFor="gi-assistant-input" className="sr-only">
                  Command
                </label>
                <input
                  id="gi-assistant-input"
                  ref={inputRef}
                  value={text}
                  maxLength={MAX_COMMAND}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="Research a company, or paste a website…"
                  autoComplete="off"
                  className="h-10 min-w-0 flex-1 rounded-full border border-border bg-bg-subtle px-4 text-[13.5px] outline-none placeholder:text-subtle focus:border-accent focus:bg-surface"
                />
                <button
                  type="submit"
                  disabled={!text.trim() || busy}
                  aria-label="Send command"
                  className="grid size-10 shrink-0 place-items-center rounded-full bg-fg text-bg transition-opacity disabled:opacity-40"
                >
                  {busy ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
                </button>
              </div>
              <p className="mt-1.5 px-1 text-[10.5px] text-subtle">
                {voice.supported
                  ? `Speech is transcribed by your browser's speech service. ${SHORTCUT_LABEL} to talk · Esc to close.`
                  : voice.supported === false
                    ? "Voice needs the Web Speech API (Chrome, Edge, Safari). Typing works everywhere. Esc to close."
                    : ""}
              </p>
            </form>
          </motion.aside>
        )}
      </AnimatePresence>
    </>
  );
}
