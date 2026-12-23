export class ApiError extends Error {
  status: number;
  data: unknown;
  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

const WS_KEY = "gi.workspace";

export function getWorkspaceId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(WS_KEY);
}

export function setWorkspaceId(id: string | null) {
  if (typeof window === "undefined") return;
  if (id) window.localStorage.setItem(WS_KEY, id);
  else window.localStorage.removeItem(WS_KEY);
}

/** Base for long-lived streams. The Next dev proxy is not designed for hours-long SSE, so streams go to the API origin. */
export function streamBase(): string {
  const env = process.env.NEXT_PUBLIC_API_URL;
  if (env) return env.replace(/\/$/, "");
  if (typeof window === "undefined") return "";
  return `${window.location.protocol}//${window.location.hostname}:8000`;
}

function detailMessage(data: unknown, status: number): string {
  if (data && typeof data === "object" && "detail" in data) {
    const d = (data as { detail: unknown }).detail;
    if (typeof d === "string") {
      try {
        const parsed = JSON.parse(d);
        if (parsed && typeof parsed === "object" && "message" in parsed) return String(parsed.message);
      } catch {
        /* plain string */
      }
      return d;
    }
    if (Array.isArray(d)) {
      return d
        .map((e) => {
          const loc = Array.isArray(e?.loc) ? e.loc.filter((x: unknown) => x !== "body").join(".") : "";
          return `${loc ? loc + ": " : ""}${e?.msg ?? "invalid"}`;
        })
        .join("; ");
    }
  }
  if (status === 429) return "Too many requests. Please wait a moment and try again.";
  if (status >= 500) return "The server had a problem handling this request.";
  return `Request failed (${status})`;
}

type Opts = Omit<RequestInit, "body"> & { body?: unknown; workspace?: string | null; raw?: boolean };

export async function api<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  const { body, workspace, raw, headers, ...rest } = opts;
  const h = new Headers(headers);
  h.set("X-Requested-With", "growth-intelligence");
  const ws = workspace === undefined ? getWorkspaceId() : workspace;
  if (ws) h.set("X-Workspace-Id", ws);
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    h.set("Content-Type", "application/json");
    payload = JSON.stringify(body);
  }
  const res = await fetch(`/api${path}`, { credentials: "include", ...rest, headers: h, body: payload });
  if (raw) {
    if (!res.ok) throw new ApiError(res.status, `Request failed (${res.status})`);
    return res as unknown as T;
  }
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/") && !path.startsWith("/public/")) {
      window.dispatchEvent(new CustomEvent("gi:unauthorized"));
    }
    throw new ApiError(res.status, detailMessage(data, res.status), data);
  }
  return data as T;
}

/** Same-origin URL for GET-only consumers (<img>, <video>, download links) that cannot send headers. */
export function fileUrl(path: string, params: Record<string, string | boolean | undefined> = {}): string {
  const q = new URLSearchParams();
  const ws = getWorkspaceId();
  if (ws) q.set("ws", ws);
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v));
  return `/api${path}${q.toString() ? (path.includes("?") ? "&" : "?") + q.toString() : ""}`;
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return "Something went wrong";
}

export async function downloadFile(path: string, filename: string) {
  const res = await api<Response>(path, { raw: true });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
