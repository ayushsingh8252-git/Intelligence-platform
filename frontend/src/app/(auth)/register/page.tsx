"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, setWorkspaceId } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Button, Callout, Field, Input } from "@/components/ui";

export default function RegisterPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [f, setF] = React.useState({ name: "", email: "", password: "", workspace_name: "" });
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const pwOk = f.password.length >= 10 && /[A-Za-z]/.test(f.password) && /\d/.test(f.password);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!pwOk) {
      setError("Password must be at least 10 characters and include letters and numbers.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>("/auth/register", {
        method: "POST",
        workspace: null,
        body: { name: f.name, email: f.email, password: f.password, workspace_name: f.workspace_name || null },
      });
      qc.setQueryData(["me"], me);
      if (me.workspaces[0]) setWorkspaceId(me.workspaces[0].id);
      router.replace("/dashboard");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  return (
    <div>
      <h1 className="font-display text-[28px] leading-tight">Create your workspace</h1>
      <p className="mt-1 text-sm text-muted">One workspace per agency. Invite your team and clients later.</p>
      <form onSubmit={submit} className="mt-8 space-y-4">
        {error && <Callout tone="err">{error}</Callout>}
        <Field label="Your name" htmlFor="name">
          <Input id="name" required autoComplete="name" value={f.name} onChange={set("name")} />
        </Field>
        <Field label="Work email" htmlFor="email">
          <Input id="email" type="email" required autoComplete="email" value={f.email} onChange={set("email")} />
        </Field>
        <Field label="Agency name" htmlFor="ws" optional>
          <Input id="ws" value={f.workspace_name} onChange={set("workspace_name")} placeholder="e.g. Northwind Digital" />
        </Field>
        <Field
          label="Password"
          htmlFor="pw"
          hint="At least 10 characters, with letters and numbers."
          error={f.password && !pwOk ? "At least 10 characters, with letters and numbers." : undefined}
        >
          <Input id="pw" type="password" required autoComplete="new-password" value={f.password} onChange={set("password")} />
        </Field>
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
          Create workspace
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-fg underline-offset-4 hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
