"use client";

import { SessionProvider } from "@/lib/session";
import { AppShell } from "@/components/shell";
import { Logo } from "@/components/logo";
import { Assistant } from "@/components/assistant/assistant";

function Splash() {
  return (
    <div className="grid min-h-screen place-items-center bg-bg-subtle">
      <div className="flex flex-col items-center gap-3">
        <Logo className="size-9 animate-pulse" />
        <span className="text-xs text-subtle">Loading workspace…</span>
      </div>
    </div>
  );
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider fallback={<Splash />}>
      <AppShell>{children}</AppShell>
      <Assistant />
    </SessionProvider>
  );
}
