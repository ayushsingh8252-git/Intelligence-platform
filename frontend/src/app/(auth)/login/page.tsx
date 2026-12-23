"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, setWorkspaceId } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Button, Callout, Field, Input } from "@/components/ui";

function safeNext(): string {
  if (typeof window === "undefined") return "/dashboard";
  const n = new URLSearchParams(window.location.search).get("next");
  return n && n.startsWith("/") && !n.startsWith("//") && !n.startsWith("/login") && !n.startsWith("/register") ? n : "/dashboard";
}

function withNext(path: string): string {
  if (typeof window === "undefined") return path;
  const n = new URLSearchParams(window.location.search).get("next");
  return n ? `${path}?next=${encodeURIComponent(n)}` : path;
}

export default function LoginPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [registerHref, setRegisterHref] = React.useState("/register");
  React.useEffect(() => setRegisterHref(withNext("/register")), []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>("/auth/login", { method: "POST", body: { email, password }, workspace: null });
      qc.setQueryData(["me"], me);
      const ws = me.workspaces[0];
      if (ws) setWorkspaceId(ws.id);
      const next = safeNext();
      router.replace(ws?.role === "client_viewer" && next === "/dashboard" ? "/portal" : next);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <h1 className="font-display text-[28px] leading-tight">Sign in</h1>
      <p className="mt-1 text-sm text-muted">Welcome back. Sign in to your agency workspace.</p>
      <form onSubmit={submit} className="mt-8 space-y-4">
        {error && <Callout tone="err">{error}</Callout>}
        <Field label="Email" htmlFor="email">
          <Input id="email" type="email" autoComplete="email" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field
          label={
            <span className="flex items-center justify-between">
              Password
              <Link href="/forgot-password" className="text-xs font-normal text-muted hover:text-fg">
                Forgot password?
              </Link>
            </span>
          }
          htmlFor="password"
        >
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
          Sign in
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        New here?{" "}
        <Link href={registerHref} className="font-medium text-fg underline-offset-4 hover:underline">
          Create an agency workspace
        </Link>
      </p>
    </div>
  );
}
