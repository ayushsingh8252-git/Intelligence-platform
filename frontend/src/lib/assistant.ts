import { api } from "@/lib/api";

export interface AssistantReply {
  reply: string;
  action: "start_investigation" | "open" | "none";
  investigation_id?: string;
  url?: string;
  business_name?: string;
  needs: string | null;
  resolved_via?: "serpapi" | "grounded" | "checked" | "matched" | "url";
}

export const MAX_COMMAND = 500;

/**
 * `expect: "company"` tells the API the assistant is asking "which company?", so a bare name ("Blue Bottle Coffee")
 * is a research request. The assistant UI always asks that, so it always sends it.
 */
export function sendCommand(text: string, expect: "company" | null = "company"): Promise<AssistantReply> {
  return api<AssistantReply>("/assistant/command", {
    method: "POST",
    body: { text: text.slice(0, MAX_COMMAND), ...(expect ? { expect } : {}) },
  });
}

/** Spoken words that dismiss the voice assistant instead of being sent as a command. */
export const DISMISS = /^(?:cancel|stop|close|exit|quit|dismiss|never\s*mind|forget\s+it|nothing|go\s+away|that'?s\s+all)[.!]*$/i;

/*
 * Wake phrase: "hey / hi / ok Ayush". Browser speech engines spell the name many ways ("Aayush", "a yush",
 * "I ush", "hey I wish"), so the loose variants only count when they follow a greeting.
 */
const NAME_STRICT = String.raw`(?:aa?yush|ayoosh|aayus|ayus)`;
const NAME_LOOSE = String.raw`(?:aa?yush|ayoosh|aayus|ayus|a[\s-]?yush|i[\s-]?y?ush|eyush|aush|yush|i\s+wish|a\s+wish|ayesh)`;
const WAKE_RE = new RegExp(
  String.raw`(?:^|\b)(?:(?:hey|hi|hello|ok|okay|hay|he|a)[\s,.!]+${NAME_LOOSE}|^\s*${NAME_STRICT})\b[\s,.!?:;-]*`,
  "i",
);

/** Finds the wake phrase in a transcript. Returns the words spoken after it (possibly empty), or null. */
export function matchWake(transcript: string): string | null {
  const m = WAKE_RE.exec(transcript);
  if (!m) return null;
  return transcript.slice(m.index + m[0].length).trim();
}

export const RESOLVED_LABEL: Record<string, string> = {
  serpapi: "Official website found via Google search (SerpApi)",
  grounded: "Official website found via grounded web search",
  checked: "Official website found and confirmed by visiting it",
  matched: "Website matched by name (the site blocks automated checks)",
  url: "Website taken from your command",
};

/* ----------------------------------------------------------------------------- Web Speech typings (not in lib.dom) */
export interface SpeechAlternative {
  transcript: string;
  confidence: number;
}
export interface SpeechResult {
  readonly isFinal: boolean;
  readonly length: number;
  [index: number]: SpeechAlternative;
}
export interface SpeechResultEvent extends Event {
  readonly resultIndex: number;
  readonly results: { readonly length: number; [index: number]: SpeechResult };
}
export interface SpeechErrorEvent extends Event {
  readonly error: string;
}
export interface Recognition extends EventTarget {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((e: SpeechResultEvent) => void) | null;
  onerror: ((e: SpeechErrorEvent) => void) | null;
  onend: (() => void) | null;
  onstart: (() => void) | null;
}
type RecognitionCtor = new () => Recognition;

export function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function ttsAvailable(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}
