"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Check, CircleAlert, Ear, EarOff, Loader2, Mic, MicOff, Send, X } from "lucide-react";
import { ApiError, errorMessage } from "@/lib/api";
import { DISMISS, MAX_COMMAND, RESOLVED_LABEL, sendCommand, type AssistantReply } from "@/lib/assistant";
import { cn } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { StreamState } from "@/lib/stream";
import { LiveFeed } from "./live-feed";
import { Orb, type OrbMode } from "./orb";
import { useVoice } from "./use-voice";
import { VoiceOverlay, type VoiceResult, type VoiceStep } from "./voice-overlay";

interface Msg {
  id: number;
  role: "user" | "assistant";
  text: string;
  via?: "voice" | "text";
  error?: boolean;
  steps?: VoiceStep[];
}

/** closed: just the floating orb · voice: full-screen Siri-style listening · panel: typing, history and live feed */
type View = "closed" | "voice" | "panel";

const SHORTCUT_LABEL = "Alt+A";
// the framework's dev-mode indicator sits in the bottom-right corner; keep clear of it during development
const DEV_OFFSET = process.env.NODE_ENV === "development" ? 72 : 20;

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
  const [view, setView] = React.useState<View>("closed");
  const [msgs, setMsgs] = React.useState<Msg[]>([]);
  const [busy, setBusy] = React.useState(false);
  const [pending, setPending] = React.useState<string | null>(null); // the command being worked on
  const [result, setResult] = React.useState<VoiceResult | null>(null); // the last answer, for the voice screen
  const [error, setError] = React.useState<string | null>(null); // voice/mic problems
  const [failed, setFailed] = React.useState(false); // the last command failed: tint the orb briefly
  const [text, setText] = React.useState("");
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const [stream, setStream] = React.useState<StreamState | null>(null);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const fabRef = React.useRef<HTMLButtonElement>(null);
  const listRef = React.useRef<HTMLDivElement>(null);
  const viewRef = React.useRef<View>("closed");
  const closeTimer = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  React.useEffect(() => {
    viewRef.current = view;
  }, [view]);

  const pathInv = pathname?.match(/^\/investigations\/([a-z0-9]{8,})/i)?.[1] ?? null;
  const feedId = activeId ?? pathInv;

  const runRef = React.useRef<(t: string, via: "voice" | "text") => void>(() => undefined);
  const onCommand = React.useCallback((t: string) => runRef.current(t, "voice"), []);
  // "Hey Ayush" from anywhere opens the voice screen; the voice hook is already capturing the command
  const onWake = React.useCallback(() => {
    if (closeTimer.current) clearTimeout(closeTimer.current);
    setView("voice");
    setResult(null);
    setError(null);
  }, []);
  const onError = React.useCallback((m: string) => setError(m), []);
  const voice = useVoice({ onCommand, onWake, onError });
  const { speak, startCapture, stopCapture, stopSpeaking } = voice;
  const capturing = voice.phase === "capture";

  const close = React.useCallback(() => {
    if (closeTimer.current) clearTimeout(closeTimer.current);
    setView("closed");
    stopCapture(false);
    stopSpeaking();
    requestAnimationFrame(() => fabRef.current?.focus());
  }, [stopCapture, stopSpeaking]);

  /** Open the full-screen voice mode and start listening at once (falls back to the typing panel). */
  const openVoice = React.useCallback(() => {
    if (closeTimer.current) clearTimeout(closeTimer.current);
    if (!voice.supported) {
      setView("panel");
      requestAnimationFrame(() => inputRef.current?.focus());
      return;
    }
    setView("voice");
    setResult(null);
    setError(null);
    void startCapture();
  }, [voice.supported, startCapture]);

  const openPanel = React.useCallback(() => {
    if (closeTimer.current) clearTimeout(closeTimer.current);
    stopCapture(false);
    setView("panel");
    requestAnimationFrame(() => inputRef.current?.focus({ preventScroll: true }));
  }, [stopCapture]);

  const run = React.useCallback(
    async (raw: string, via: "voice" | "text") => {
      const t = raw.trim().slice(0, MAX_COMMAND);
      if (!t || busy) return;
      // "cancel" / "never mind" said to the voice screen just closes it
      if (via === "voice" && DISMISS.test(t)) {
        close();
        return;
      }
      if (closeTimer.current) clearTimeout(closeTimer.current);
      if (viewRef.current === "closed") setView(via === "voice" ? "voice" : "panel");
      setError(null);
      setBusy(true);
      setPending(t);
      setResult(null);
      const userId = ++msgId;
      const botId = ++msgId;
      setMsgs((prev) => [
        ...prev.slice(-30),
        { id: userId, role: "user", text: t, via },
        { id: botId, role: "assistant", text: "", steps: [{ label: "Understanding the request", state: "pending" }] },
      ]);
      try {
        // the assistant always asks "which company?", so a bare name is a research request
        const r: AssistantReply = await sendCommand(t, "company");
        const steps: VoiceStep[] = [{ label: "Understood", state: "done" }];
        if (r.resolved_via) steps.push({ label: RESOLVED_LABEL[r.resolved_via] ?? "Website resolved", state: "done" });
        if (r.action === "start_investigation") steps.push({ label: "Investigation started", state: "done" });
        if (r.action === "open") steps.push({ label: "Found the investigation", state: "done" });
        const done = (r.action === "start_investigation" || r.action === "open") && !!r.investigation_id;
        setMsgs((prev) => prev.map((m) => (m.id === botId ? { ...m, text: r.reply, steps } : m)));
        setResult({ text: r.reply, steps, needs: r.needs, done });
        if (r.investigation_id) {
          setActiveId(r.investigation_id);
          setStream(null);
        }
        if (done) router.push(`/investigations/${r.investigation_id}?tab=studio`);
        if (viewRef.current === "closed") return; // dismissed while working: act, but don't talk
        // Spoken reply. Then: a question asked by voice is answered by voice; a started run closes the voice
        // screen so the studio underneath is in view (after a beat, so the result can be read without speech).
        speak(r.reply, () => {
          if (viewRef.current !== "voice") return;
          if (r.needs && via === "voice") void startCapture();
          else if (done) closeTimer.current = setTimeout(close, voice.tts ? 900 : 2600);
        });
      } catch (e) {
        const m = friendlyError(e);
        const steps: VoiceStep[] = [{ label: "Request failed", state: "error" }];
        setMsgs((prev) => prev.map((x) => (x.id === botId ? { ...x, text: m, error: true, steps } : x)));
        setResult({ text: m, steps, error: true });
        setFailed(true);
        setTimeout(() => setFailed(false), 2600);
        if (via === "voice" && viewRef.current !== "closed") speak(e instanceof ApiError && e.status === 404 ? "The assistant service isn't available yet." : m);
      } finally {
        setBusy(false);
        setPending(null);
      }
    },
    [busy, close, router, speak, startCapture, voice.tts],
  );
  React.useEffect(() => {
    runRef.current = (t, via) => void run(t, via);
  }, [run]);

  React.useEffect(() => () => {
    if (closeTimer.current) clearTimeout(closeTimer.current);
  }, []);

  // keep the newest message in view
  React.useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: reduce ? "auto" : "smooth" });
  }, [msgs, reduce, feedId, stream]);

  // Escape closes; Alt+A opens the voice screen, or (on it) starts / finishes listening
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && view !== "closed") {
        e.preventDefault();
        close();
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === "KeyA") {
        e.preventDefault();
        if (view !== "voice") openVoice();
        else if (capturing) stopCapture(true);
        else void startCapture();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [view, capturing, close, openVoice, startCapture, stopCapture]);

  const mode: OrbMode =
    (error || failed) && !busy && !capturing
      ? "error"
      : capturing
        ? "listening"
        : busy
          ? "thinking"
          : voice.speaking
            ? "speaking"
            : voice.phase === "wake"
              ? "armed"
              : "idle";

  const talk = () => {
    if (capturing) stopCapture(true);
    else {
      if (closeTimer.current) clearTimeout(closeTimer.current);
      setError(null);
      void startCapture();
    }
  };

  return (
    <>
      {/* floating orb */}
      <AnimatePresence>
        {view === "closed" && (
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
              onClick={openVoice}
              aria-label={`Open voice assistant (${SHORTCUT_LABEL})`}
              aria-haspopup="dialog"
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

      {/* full-screen voice mode */}
      <AnimatePresence>
        {view === "voice" && (
          <VoiceOverlay
            key="voice"
            mode={mode}
            signal={voice.signal}
            capturing={capturing}
            busy={busy}
            interim={voice.interim}
            pending={pending}
            result={result}
            error={error}
            wakeEnabled={voice.wakeEnabled}
            onToggleWake={() => void voice.setWakeEnabled(!voice.wakeEnabled)}
            onTalk={talk}
            onType={openPanel}
            onClose={close}
            canRun={canRun}
          />
        )}
      </AnimatePresence>

      {/* typing panel: history, progress and the live agent feed */}
      <AnimatePresence>
        {view === "panel" && (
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
            <div className="relative shrink-0 overflow-hidden border-b border-border bg-surface px-4 pb-3 pt-3">
              <div
                aria-hidden
                className="pointer-events-none absolute inset-0"
                style={{
                  background:
                    "radial-gradient(55% 60% at 50% 40%, rgba(42,78,239,0.10), transparent 70%), radial-gradient(35% 45% at 85% 10%, rgba(255,45,149,0.08), transparent 70%), radial-gradient(35% 45% at 12% 90%, rgba(34,211,238,0.10), transparent 70%)",
                }}
              />
              <div className="relative flex items-center justify-between">
                <span className="text-[12px] font-medium tracking-wide text-muted">Ayush · assistant</span>
                <button
                  type="button"
                  onClick={close}
                  aria-label="Close assistant"
                  className="grid size-8 place-items-center rounded-full text-muted transition-colors hover:bg-bg-subtle hover:text-fg"
                >
                  <X className="size-4" />
                </button>
              </div>
              <div className="relative mt-1 flex items-center gap-3">
                <button
                  type="button"
                  onClick={openVoice}
                  aria-label={voice.supported ? `Talk (${SHORTCUT_LABEL})` : "Type a command"}
                  className="shrink-0 rounded-full"
                  style={{ borderRadius: 9999 }}
                >
                  <Orb mode={mode} signal={voice.signal} size={84} />
                </button>
                <div className="min-w-0">
                  <p className="text-[15px] font-medium text-fg">Which company should I research?</p>
                  <p className="mt-0.5 text-[12.5px] text-muted">
                    {busy ? "Working on it…" : voice.supported ? "Type the name or a website, or tap the orb and say it." : "Type the company name or a website."}
                  </p>
                </div>
              </div>
              <div className="relative mt-2.5 flex items-center gap-2">
                {voice.supported ? (
                  <>
                    <button
                      type="button"
                      onClick={openVoice}
                      className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border bg-surface px-3 text-[12px] font-medium text-fg hover:bg-bg-subtle"
                    >
                      <Mic className="size-3.5" /> Talk
                    </button>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={voice.wakeEnabled}
                      onClick={() => void voice.setWakeEnabled(!voice.wakeEnabled)}
                      className={cn(
                        "inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[12px] font-medium transition-colors",
                        voice.wakeEnabled ? "border-ok/40 bg-ok-bg text-ok" : "border-border bg-surface text-muted hover:text-fg",
                      )}
                    >
                      {voice.wakeEnabled ? <Ear className="size-3.5" /> : <EarOff className="size-3.5" />}
                      {voice.wakeEnabled ? "Listening for “Hey Ayush”" : "Listen for “Hey Ayush”"}
                    </button>
                  </>
                ) : voice.supported === false ? (
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-bg-subtle px-3 py-1.5 text-[11.5px] text-muted">
                    <MicOff className="size-3.5" /> Voice needs Chrome, Edge or Safari. Typing works everywhere.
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
                    {["Blue Bottle Coffee", "Audit example.com", "Open the last investigation", "Status"].map((s) => (
                      <li key={s}>
                        <button
                          type="button"
                          onClick={() => void run(s, "text")}
                          disabled={busy || (!canRun && !/^(open|status)/i.test(s))}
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
                  placeholder="Company name or website…"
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
                {voice.supported ? `${SHORTCUT_LABEL} to talk · Esc to close` : "Esc to close"}
              </p>
            </form>
          </motion.aside>
        )}
      </AnimatePresence>
    </>
  );
}
