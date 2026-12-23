"use client";

import * as React from "react";

/** Query-string params read on the client after mount (avoids Suspense bail-outs for static routes). */
export function useQueryParams(): URLSearchParams | null {
  const [p, setP] = React.useState<URLSearchParams | null>(null);
  React.useEffect(() => {
    setP(new URLSearchParams(window.location.search));
  }, []);
  return p;
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = React.useState(value);
  React.useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Wall-clock time that ticks while `active`, so render stays pure. */
export function useNow(active = true, ms = 1000): number {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [active, ms]);
  return now;
}
