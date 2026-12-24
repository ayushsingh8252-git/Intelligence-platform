"use client";

import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider, useTheme } from "next-themes";
import { Toaster } from "sonner";
import { ApiError } from "@/lib/api";

function ThemedToaster() {
  const { resolvedTheme } = useTheme();
  return <Toaster theme={(resolvedTheme as "light" | "dark") ?? "light"} position="bottom-right" richColors closeButton />;
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [qc] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            refetchOnWindowFocus: false,
            retry: (count, err) => !(err instanceof ApiError && [400, 401, 403, 404].includes(err.status)) && count < 2,
          },
        },
      }),
  );
  return (
    // White by default, whatever the OS theme: dark is an explicit choice in the sidebar, never inherited from
    // Windows/macOS. A new storage key drops "system" choices saved by earlier versions, which kept pages black.
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem={false} storageKey="gi-theme-v2" disableTransitionOnChange>
      <QueryClientProvider client={qc}>
        {children}
        <ThemedToaster />
      </QueryClientProvider>
    </ThemeProvider>
  );
}
