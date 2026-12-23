"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, setWorkspaceId } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Button, Callout, Field, Input } from "@/components/ui";
import { Logo } from "@/components/logo";

export default function OnboardingPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me", { workspace: null }), retry: false });
  const [name, setName] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (me.error) router.replace("/login?next=/onboarding");
  }, [me.error, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<Me & { id: string }>("/workspaces", { method: "POST", body: { name }, workspace: null });
      qc.setQueryData(["me"], { user: r.user, workspaces: r.workspaces });
      setWorkspaceId(r.id);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      router.replace("/dashboard");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen place-items-center bg-bg-subtle px-4">
      <div className="w-full max-w-md rounded-2xl border border-border bg-surface p-8 shadow-card">
        <Logo className="size-8" />
        <h1 className="mt-5 text-xl font-semibold tracking-tight">Create a workspace</h1>
        <p className="mt-1 text-sm text-muted">
          Workspaces keep clients, investigations, branding and pricing fully separate.
        </p>
        <form onSubmit={submit} className="mt-6 space-y-4">
          {error && <Callout tone="err">{error}</Callout>}
          <Field label="Agency or workspace name" htmlFor="n">
            <Input id="n" required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="flex gap-2">
            {me.data?.workspaces.length ? (
              <Button type="button" variant="ghost" onClick={() => router.back()}>
                Cancel
              </Button>
            ) : null}
            <Button type="submit" variant="primary" className="flex-1" loading={busy}>
              Create workspace
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
