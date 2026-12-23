"use client";

import * as React from "react";
import { Globe, Lock, MonitorPlay, Radio, Video } from "lucide-react";
import { useBrowserFrames } from "@/lib/stream";
import { fileUrl } from "@/lib/api";
import { cn, bytes, duration } from "@/lib/format";
import type { Artifact } from "@/lib/types";
import { Badge } from "@/components/ui";

export function BrowserPanel({
  investigationId,
  live,
  recording,
  lastScreenshot,
  currentStep,
  currentUrl,
}: {
  investigationId: string;
  live: boolean;
  recording: Artifact | null;
  lastScreenshot: Artifact | null;
  currentStep: string | null;
  currentUrl: string | null;
}) {
  const { frame, state, fps } = useBrowserFrames(investigationId, live);
  const [mode, setMode] = React.useState<"live" | "replay">(live ? "live" : "replay");
  React.useEffect(() => {
    if (!live && recording) setMode("replay");
  }, [live, recording]);

  const url = frame?.url || currentUrl || lastScreenshot?.page_url || null;
  const showLive = mode === "live" && live;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-border px-3 py-2">
        <div className="flex items-center gap-2 text-[13px] font-semibold">
          {showLive ? <MonitorPlay className="size-4 text-accent" /> : <Video className="size-4 text-subtle" />}
          Browser
          {showLive && state === "live" && frame && (
            <Badge tone="err">
              <Radio className="size-3" /> LIVE
            </Badge>
          )}
          {showLive && <span className="tabular text-[11px] font-normal text-subtle">{fps} fps</span>}
        </div>
        <div className="flex items-center gap-1">
          {live && (
            <button
              onClick={() => setMode("live")}
              className={cn("rounded-md px-2 py-0.5 text-[11px] font-medium", mode === "live" ? "bg-bg-muted text-fg" : "text-muted")}
            >
              Live
            </button>
          )}
          {recording && (
            <button
              onClick={() => setMode("replay")}
              className={cn("rounded-md px-2 py-0.5 text-[11px] font-medium", mode === "replay" ? "bg-bg-muted text-fg" : "text-muted")}
            >
              Recording
            </button>
          )}
        </div>
      </div>
      {/* address bar */}
      <div className="flex items-center gap-2 border-b border-border bg-bg-subtle px-3 py-1.5">
        <div className="flex gap-1">
          <span className="size-2 rounded-full bg-border-strong" />
          <span className="size-2 rounded-full bg-border-strong" />
          <span className="size-2 rounded-full bg-border-strong" />
        </div>
        <div className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md border border-border bg-surface px-2 py-0.5">
          {url?.startsWith("https") ? <Lock className="size-3 shrink-0 text-ok" /> : <Globe className="size-3 shrink-0 text-subtle" />}
          <span className="truncate font-mono text-[11px] text-muted">{url ?? "about:blank"}</span>
        </div>
      </div>
      <div className="relative min-h-0 flex-1 bg-bg-muted">
        {showLive ? (
          frame ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={`data:image/jpeg;base64,${frame.data}`} alt={`Live browser view of ${url ?? "page"}`} className="h-full w-full object-contain" />
          ) : (
            <div className="grid h-full place-items-center p-6 text-center text-xs text-subtle">
              {state === "connecting" || state === "reconnecting"
                ? "Connecting to the browser stream…"
                : "The browser starts after the crawl begins. Frames appear here as the agent navigates."}
            </div>
          )
        ) : recording ? (
          <video
            key={recording.id}
            controls
            preload="metadata"
            className="h-full w-full bg-black object-contain"
            src={`${fileUrl(`/artifacts/${recording.id}/file`)}#t=4`}
          />
        ) : lastScreenshot ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={fileUrl(`/artifacts/${lastScreenshot.id}/file`)}
            alt={lastScreenshot.step ?? "Screenshot"}
            className="h-full w-full object-contain"
          />
        ) : (
          <div className="grid h-full place-items-center p-6 text-center text-xs text-subtle">
            No browser session was recorded for this investigation.
          </div>
        )}
        {showLive && currentStep && (
          <div className="absolute bottom-2 left-2 rounded-md bg-black/70 px-2 py-1 text-[11px] text-white">{currentStep}</div>
        )}
      </div>
      {!showLive && recording && (
        <div className="flex items-center justify-between border-t border-border px-3 py-1.5 text-[11px] text-subtle">
          <span>
            Full session recording · {duration(recording.duration_ms)} · {bytes(recording.bytes)}
          </span>
          <a className="font-medium text-accent hover:underline" href={fileUrl(`/artifacts/${recording.id}/file`, { download: true })}>
            Download
          </a>
        </div>
      )}
    </div>
  );
}
