"use client";

import * as React from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ClaudeMark, GeminiMark, MuseMark, OpenAIMark } from "@/components/brand-icons";
import { cn } from "@/lib/format";
import { EASE } from "@/components/ui";

/** The answer engines the headline cycles through, in order. */
export const ENGINES = [
  { key: "claude", name: "Claude", Mark: ClaudeMark },
  { key: "chatgpt", name: "ChatGPT", Mark: OpenAIMark },
  { key: "gemini", name: "Gemini", Mark: GeminiMark },
  { key: "muse", name: "Muse", Mark: MuseMark },
] as const;

/**
 * An inline mark that swaps to the next AI answer engine every `interval` ms: Claude, ChatGPT, Gemini, Muse.
 * Sized in `em`, so it sits in a line of display type like a glyph. With reduced motion the swap is a plain
 * crossfade. It pauses while the tab is hidden (no catch-up burst on return) and while hovered, so it can be looked at.
 */
export function EngineCycle({ interval = 2000, className }: { interval?: number; className?: string }) {
  const reduce = useReducedMotion();
  const [i, setI] = React.useState(0);
  const [paused, setPaused] = React.useState(false);

  React.useEffect(() => {
    if (paused) return;
    const t = setInterval(() => {
      if (document.visibilityState === "visible") setI((n) => (n + 1) % ENGINES.length);
    }, interval);
    return () => clearInterval(t);
  }, [interval, paused]);

  const e = ENGINES[i];
  return (
    <span
      className={cn("relative inline-block size-[0.62em] -translate-y-[0.06em] align-baseline", className)}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      data-engine={e.key}
      title={e.name}
      aria-hidden // decorative inside the headline: a name that changes every 2 s would garble the heading's text
    >
      <AnimatePresence initial={false}>
        <motion.span
          key={e.key}
          className="absolute inset-0"
          initial={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.35, rotate: -100, filter: "blur(6px)" }}
          animate={{ opacity: 1, scale: 1, rotate: 0, filter: "blur(0px)" }}
          exit={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.35, rotate: 100, filter: "blur(6px)" }}
          transition={{ duration: reduce ? 0.2 : 0.6, ease: EASE }}
        >
          <e.Mark className="block size-full" />
        </motion.span>
      </AnimatePresence>
    </span>
  );
}
