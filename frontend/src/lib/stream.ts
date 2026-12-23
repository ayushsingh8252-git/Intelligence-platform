"use client";

import * as React from "react";
import { api, getWorkspaceId, streamBase } from "@/lib/api";
import type { InvEvent } from "@/lib/types";

export type StreamState = "connecting" | "live" | "reconnecting" | "closed" | "error";

/**
 * Durable, ordered investigation events. Loads the persisted history first (so a refresh shows
 * everything that already happened), then follows live via SSE from the last seen seq. EventSource
 * reconnects with Last-Event-ID and the server fills any gap from the database.
 */
export function useInvestigationEvents(id: string, active: boolean) {
  const [events, setEvents] = React.useState<InvEvent[]>([]);
  const [state, setState] = React.useState<StreamState>("connecting");
  const lastSeq = React.useRef(0);
  const seen = React.useRef(new Set<number>());

  const push = React.useCallback((batch: InvEvent[]) => {
    const fresh = batch.filter((e) => !seen.current.has(e.seq));
    if (!fresh.length) return;
    for (const e of fresh) {
      seen.current.add(e.seq);
      if (e.seq > lastSeq.current) lastSeq.current = e.seq;
    }
    setEvents((prev) => {
      const next = prev.concat(fresh);
      if (fresh.some((e, i) => i > 0 && e.seq < fresh[i - 1].seq) || (prev.length && fresh[0].seq < prev[prev.length - 1].seq)) {
        next.sort((a, b) => a.seq - b.seq);
      }
      return next;
    });
  }, []);

  React.useEffect(() => {
    let cancelled = false;
    let es: EventSource | null = null;
    seen.current = new Set();
    lastSeq.current = 0;
    setEvents([]);
    setState("connecting");

    (async () => {
      // 1) persisted history, in pages
      try {
        for (;;) {
          const page = await api<InvEvent[]>(`/investigations/${id}/events?after=${lastSeq.current}&limit=2000`);
          if (cancelled) return;
          push(page);
          if (page.length < 2000) break;
        }
      } catch {
        if (!cancelled) setState("error");
      }
      if (cancelled) return;
      if (!active) {
        setState("closed");
        return;
      }
      // 2) live
      const ws = getWorkspaceId() ?? "";
      const url = `${streamBase()}/api/investigations/${id}/stream?ws=${encodeURIComponent(ws)}&after=${lastSeq.current}`;
      es = new EventSource(url, { withCredentials: true });
      es.addEventListener("open", () => !cancelled && setState("live"));
      es.addEventListener("investigation", (ev) => {
        try {
          const data = JSON.parse((ev as MessageEvent).data) as InvEvent;
          push([data]);
          if (["investigation.completed", "investigation.failed", "investigation.cancelled"].includes(data.type)) {
            setTimeout(() => {
              es?.close();
              if (!cancelled) setState("closed");
            }, 1500);
          }
        } catch {
          /* ignore malformed */
        }
      });
      es.addEventListener("error", () => {
        if (cancelled) return;
        setState(es && es.readyState === EventSource.CLOSED ? "error" : "reconnecting");
      });
    })();

    return () => {
      cancelled = true;
      es?.close();
    };
  }, [id, active, push]);

  return { events, state };
}

export interface Frame {
  data: string;
  url?: string | null;
  title?: string | null;
  ts?: string;
}

/** Live Chromium screencast frames for this investigation's isolated browser session. */
export function useBrowserFrames(id: string, active: boolean) {
  const [frame, setFrame] = React.useState<Frame | null>(null);
  const [state, setState] = React.useState<StreamState>(active ? "connecting" : "closed");
  const [fps, setFps] = React.useState(0);
  const count = React.useRef(0);

  React.useEffect(() => {
    if (!active) {
      setState("closed");
      return;
    }
    const ws = getWorkspaceId() ?? "";
    const es = new EventSource(`${streamBase()}/api/investigations/${id}/browser/stream?ws=${encodeURIComponent(ws)}`, {
      withCredentials: true,
    });
    setState("connecting");
    es.addEventListener("open", () => setState("live"));
    es.addEventListener("frame", (ev) => {
      try {
        const d = JSON.parse((ev as MessageEvent).data);
        count.current += 1;
        setFrame({ data: d.data, url: d.url, title: d.title, ts: d.ts });
      } catch {
        /* ignore */
      }
    });
    es.addEventListener("error", () => setState(es.readyState === EventSource.CLOSED ? "error" : "reconnecting"));
    const t = setInterval(() => {
      setFps(count.current);
      count.current = 0;
    }, 1000);
    return () => {
      es.close();
      clearInterval(t);
    };
  }, [id, active]);

  return { frame, state, fps };
}
