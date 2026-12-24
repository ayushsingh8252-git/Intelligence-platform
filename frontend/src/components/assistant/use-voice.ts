"use client";

import * as React from "react";
import { matchWake, recognitionCtor, ttsAvailable, type Recognition, type SpeechResultEvent } from "@/lib/assistant";
import type { OrbSignal } from "./orb";

const WAKE_KEY = "gi.assistant.wake";
const SILENCE_MS = 1300; // end of command after this much quiet
const NO_SPEECH_MS = 7000; // give up waiting for a command

export type VoicePhase = "off" | "wake" | "capture" | "paused";

interface Options {
  onCommand: (text: string) => void;
  onWake: () => void;
  onError: (message: string) => void;
}

const noopSubscribe = () => () => undefined;

function readWake(): boolean {
  try {
    return window.localStorage.getItem(WAKE_KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * Browser voice I/O: wake-word listening ("hey Ayush"), command capture, live mic level and spoken replies.
 *
 * One SpeechRecognition session runs in continuous mode. While waiting for the wake phrase only the transcript is
 * inspected; nothing is sent anywhere by this app until a command is captured. Recognition pauses while the tab is
 * hidden and while a reply is being spoken (so the assistant never hears itself), and restarts when the engine ends a
 * session on its own.
 */
export function useVoice({ onCommand, onWake, onError }: Options) {
  // null during server render / before hydration, then the browser's real capability
  const supported = React.useSyncExternalStore<boolean | null>(noopSubscribe, () => !!recognitionCtor(), () => null);
  const tts = React.useSyncExternalStore(noopSubscribe, ttsAvailable, () => false);
  const [wakeEnabled, setWakeEnabledState] = React.useState(false);
  const [phase, setPhase] = React.useState<VoicePhase>("off");
  const [interim, setInterim] = React.useState("");
  const [speaking, setSpeaking] = React.useState(false);
  const signal = React.useRef<OrbSignal>({ mic: 0, speak: 0 });

  const cb = React.useRef({ onCommand, onWake, onError });
  React.useEffect(() => {
    cb.current = { onCommand, onWake, onError };
  }, [onCommand, onWake, onError]);

  // mutable engine state (never read during render)
  const st = React.useRef({
    rec: null as Recognition | null,
    running: false,
    desired: "off" as "off" | "wake" | "capture",
    wake: false,
    consumed: 0, // results before this index were already handled in this session
    capturing: false,
    captureText: "",
    silence: null as ReturnType<typeof setTimeout> | null,
    noSpeech: null as ReturnType<typeof setTimeout> | null,
    restart: null as ReturnType<typeof setTimeout> | null,
    backoff: 250,
    speaking: false,
    hidden: false,
    stream: null as MediaStream | null,
    audio: null as AudioContext | null,
    meterRaf: 0,
  });

  /* ------------------------------------------------------------------ microphone level meter */
  const stopMeter = React.useCallback(() => {
    const s = st.current;
    cancelAnimationFrame(s.meterRaf);
    s.stream?.getTracks().forEach((t) => t.stop());
    s.stream = null;
    void s.audio?.close().catch(() => undefined);
    s.audio = null;
    signal.current.mic = 0;
  }, []);

  const startMeter = React.useCallback(async (): Promise<boolean> => {
    const s = st.current;
    if (s.stream) return true;
    if (!navigator.mediaDevices?.getUserMedia) return true; // recognition may still work; orb just won't react
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      s.stream = stream;
      const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const audio = new AC();
      s.audio = audio;
      const src = audio.createMediaStreamSource(stream);
      const analyser = audio.createAnalyser();
      analyser.fftSize = 512;
      analyser.smoothingTimeConstant = 0.6;
      src.connect(analyser);
      const buf = new Float32Array(analyser.fftSize);
      const tick = () => {
        analyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);
        // perceptual-ish mapping: quiet room ~0, normal speech ~0.5-0.9
        signal.current.mic = Math.min(1, Math.max(0, (20 * Math.log10(rms + 1e-6) + 55) / 40));
        s.meterRaf = requestAnimationFrame(tick);
      };
      tick();
      return true;
    } catch (e) {
      const name = (e as { name?: string }).name;
      if (name === "NotAllowedError" || name === "SecurityError") {
        cb.current.onError("Microphone permission was denied. Allow the microphone for this site to use voice.");
        return false;
      }
      if (name === "NotFoundError") {
        cb.current.onError("No microphone was found.");
        return false;
      }
      return true;
    }
  }, []);

  /* ------------------------------------------------------------------ recognition engine */
  const clearTimers = React.useCallback(() => {
    const s = st.current;
    if (s.silence) clearTimeout(s.silence);
    if (s.noSpeech) clearTimeout(s.noSpeech);
    s.silence = s.noSpeech = null;
  }, []);

  const syncPhase = React.useCallback(() => {
    const s = st.current;
    if (s.desired === "off") setPhase("off");
    else if (s.hidden || s.speaking) setPhase("paused");
    else setPhase(s.capturing ? "capture" : "wake");
  }, []);

  const ensureRef = React.useRef<() => void>(() => undefined);

  const finishCapture = React.useCallback(
    (send: boolean) => {
      const s = st.current;
      clearTimers();
      const text = s.captureText.trim();
      s.capturing = false;
      s.captureText = "";
      setInterim("");
      // everything heard so far in this session is handled; start fresh for the next wake phrase
      s.consumed = Number.MAX_SAFE_INTEGER;
      s.desired = s.wake ? "wake" : "off";
      if (s.rec && s.running) {
        try {
          s.rec.abort();
        } catch {
          /* already stopped */
        }
      }
      if (!s.wake) stopMeter();
      syncPhase();
      if (send && text) cb.current.onCommand(text);
      else if (send) cb.current.onError("I didn't catch a command. Try again, or type it below.");
    },
    [clearTimers, stopMeter, syncPhase],
  );

  const armSilence = React.useCallback(() => {
    const s = st.current;
    if (s.silence) clearTimeout(s.silence);
    s.silence = setTimeout(() => finishCapture(true), SILENCE_MS);
  }, [finishCapture]);

  const beginCapture = React.useCallback(
    (initial: string) => {
      const s = st.current;
      s.capturing = true;
      s.captureText = initial;
      s.desired = "capture";
      setInterim(initial);
      if (s.noSpeech) clearTimeout(s.noSpeech);
      s.noSpeech = setTimeout(() => {
        if (!st.current.captureText.trim()) finishCapture(false);
      }, NO_SPEECH_MS);
      if (initial) armSilence();
      syncPhase();
    },
    [armSilence, finishCapture, syncPhase],
  );

  const onResult = React.useCallback(
    (e: SpeechResultEvent) => {
      const s = st.current;
      if (s.speaking) return;
      if (s.consumed > e.results.length) s.consumed = e.results.length; // new session
      let text = "";
      let allFinal = true;
      for (let i = s.consumed; i < e.results.length; i++) {
        text += (text ? " " : "") + e.results[i][0].transcript.trim();
        if (!e.results[i].isFinal) allFinal = false;
      }
      text = text.replace(/\s+/g, " ").trim();
      if (!text) return;

      if (s.capturing) {
        // push-to-talk or post-wake: the whole tail is the command (minus a repeated wake phrase)
        const after = matchWake(text);
        s.captureText = after ?? text;
        setInterim(s.captureText);
        if (s.captureText) armSilence();
        return;
      }
      if (s.desired !== "wake") return;
      const after = matchWake(text);
      if (after === null) {
        // not addressed to us: forget finished phrases so the buffer stays short
        if (allFinal) s.consumed = e.results.length;
        return;
      }
      cb.current.onWake();
      beginCapture(after);
    },
    [armSilence, beginCapture],
  );

  const onResultRef = React.useRef(onResult);
  React.useEffect(() => {
    onResultRef.current = onResult;
  }, [onResult]);

  const ensure = React.useCallback(() => {
    const s = st.current;
    const want = s.desired !== "off" && !s.hidden && !s.speaking;
    if (want && !s.running) {
      const Ctor = recognitionCtor();
      if (!Ctor) return;
      if (!s.rec) {
        const rec = new Ctor();
        rec.continuous = true;
        rec.interimResults = true;
        rec.maxAlternatives = 1;
        rec.lang = navigator.language || "en-US";
        rec.onresult = (ev) => onResultRef.current(ev);
        rec.onstart = () => {
          st.current.backoff = 250;
        };
        rec.onerror = (ev) => {
          const cur = st.current;
          if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
            cur.desired = "off";
            cur.wake = false;
            cur.capturing = false;
            try {
              window.localStorage.removeItem(WAKE_KEY);
            } catch {
              /* ignore */
            }
            setWakeEnabledState(false);
            stopMeter();
            cb.current.onError(
              ev.error === "not-allowed"
                ? "Microphone permission was denied. Allow the microphone for this site to use voice."
                : "This browser's speech service is unavailable. Type your command instead.",
            );
            syncPhase();
          } else if (ev.error === "network") {
            cur.backoff = Math.min(8000, cur.backoff * 2);
          } else if (ev.error === "audio-capture") {
            cb.current.onError("No microphone input is available.");
          }
        };
        rec.onend = () => {
          const cur = st.current;
          cur.running = false;
          cur.consumed = 0; // a new session starts its results at index 0
          if (cur.restart) clearTimeout(cur.restart);
          cur.restart = setTimeout(() => ensureRef.current(), cur.backoff);
        };
        s.rec = rec;
      }
      try {
        s.consumed = 0;
        s.rec.start();
        s.running = true;
      } catch {
        /* InvalidStateError: already starting; onend will re-evaluate */
      }
    } else if (!want && s.running && s.rec) {
      try {
        s.rec.abort();
      } catch {
        /* ignore */
      }
    }
    syncPhase();
  }, [stopMeter, syncPhase]);

  React.useEffect(() => {
    ensureRef.current = ensure;
  }, [ensure]);

  /* ------------------------------------------------------------------ public controls */
  const setWakeEnabled = React.useCallback(
    async (on: boolean) => {
      const s = st.current;
      if (on) {
        if (!recognitionCtor()) return;
        const ok = await startMeter(); // explicit permission request happens here
        if (!ok) return;
        s.wake = true;
        if (!s.capturing) s.desired = "wake";
        try {
          window.localStorage.setItem(WAKE_KEY, "1");
        } catch {
          /* ignore */
        }
      } else {
        s.wake = false;
        if (!s.capturing) s.desired = "off";
        try {
          window.localStorage.removeItem(WAKE_KEY);
        } catch {
          /* ignore */
        }
        if (!s.capturing) stopMeter();
      }
      setWakeEnabledState(on);
      ensure();
    },
    [ensure, startMeter, stopMeter],
  );

  const startCapture = React.useCallback(async () => {
    const s = st.current;
    if (!recognitionCtor()) return;
    if (s.speaking) window.speechSynthesis?.cancel();
    const ok = await startMeter();
    if (!ok) return;
    beginCapture("");
    if (s.running && s.rec) {
      // start a fresh session so nothing said before the button press counts; onend restarts it
      try {
        s.rec.abort();
      } catch {
        /* ignore */
      }
    } else {
      ensure();
    }
  }, [beginCapture, ensure, startMeter]);

  const stopCapture = React.useCallback(
    (send: boolean) => {
      if (st.current.capturing) finishCapture(send);
    },
    [finishCapture],
  );

  const speak = React.useCallback(
    (text: string, after?: () => void) => {
      if (!ttsAvailable() || !text) {
        after?.();
        return;
      }
      const synth = window.speechSynthesis;
      synth.cancel();
      const u = new SpeechSynthesisUtterance(text);
      const voices = synth.getVoices();
      const lang = navigator.language || "en-US";
      u.voice =
        voices.find((v) => v.lang === lang && /natural|google|samantha|neural/i.test(v.name)) ??
        voices.find((v) => v.lang === lang) ??
        voices.find((v) => v.lang.startsWith("en")) ??
        null;
      u.rate = 1.04;
      const s = st.current;
      let finished = false;
      let started = false;
      // Some engines never fire start/end (no voices installed, headless browsers, long-utterance bugs). Don't
      // leave the conversation hanging: give up on silence after 2.5 s, and on a stuck utterance after its
      // expected length plus a margin.
      const noStart = setTimeout(() => {
        if (!started) {
          synth.cancel();
          done();
        }
      }, 2500);
      const stuck = setTimeout(() => done(), 4000 + text.length * 90);
      const done = () => {
        if (finished) return;
        finished = true;
        clearTimeout(noStart);
        clearTimeout(stuck);
        s.speaking = false;
        setSpeaking(false);
        signal.current.speak = 0;
        ensure();
        after?.();
      };
      u.onstart = () => {
        started = true;
        s.speaking = true;
        setSpeaking(true);
        signal.current.speak = 1;
        ensure(); // pauses recognition so we don't hear ourselves
      };
      u.onboundary = () => {
        signal.current.speak = 1; // each spoken word pulses the orb
      };
      u.onend = done;
      u.onerror = done;
      synth.speak(u);
    },
    [ensure],
  );

  const stopSpeaking = React.useCallback(() => {
    if (ttsAvailable()) window.speechSynthesis.cancel();
  }, []);

  /* ------------------------------------------------------------------ lifecycle */
  React.useEffect(() => {
    const ok = !!recognitionCtor();
    // resume a previously enabled wake word; the browser remembers the mic grant for this origin
    const resume = ok && readWake() ? setTimeout(() => void setWakeEnabled(true), 0) : null;
    const s = st.current;
    const onVis = () => {
      s.hidden = document.visibilityState === "hidden";
      if (s.hidden && s.capturing) finishCapture(false);
      if (s.hidden) stopMeter();
      else if (s.desired !== "off") void startMeter();
      ensure();
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      if (resume) clearTimeout(resume);
      s.desired = "off";
      clearTimers();
      if (s.restart) clearTimeout(s.restart);
      try {
        s.rec?.abort();
      } catch {
        /* ignore */
      }
      stopMeter();
      if (ttsAvailable()) window.speechSynthesis.cancel();
    };
    // mount/unmount only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return {
    supported,
    tts,
    wakeEnabled,
    setWakeEnabled,
    phase,
    interim,
    speaking,
    signal,
    startCapture,
    stopCapture,
    speak,
    stopSpeaking,
  };
}
