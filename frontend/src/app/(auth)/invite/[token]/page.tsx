"use client";

import * as React from "react";
import { useParams, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, setWorkspaceId } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Button, Callout, Field, Input, Spinner } from "@/components/ui";

interface InviteInfo {
  email: string;
  role: string;
  workspace: string;
  account_exists: boolean;
}

export default function InvitePage() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const info = useQuery({ queryKey: ["invite", token], queryFn: () => api<InviteInfo>(`/auth/invitation/${token}`, { workspace: null }), retry: false });
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me", { workspace: null }), retry: false });
  const [name, setName] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  async function finish(m: Me, inviteWs?: string) {
    qc.setQueryData(["me"], m);
    const ws = m.workspaces.find((w) => w.name === inviteWs) ?? m.workspaces[m.workspaces.length - 1];
    if (ws) setWorkspaceId(ws.id);
    router.replace(ws?.role === "client_viewer" ? "/portal" : "/dashboard");
  }

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      const m = await api<Me>(`/auth/invitation/${token}/accept`, { method: "POST", workspace: null });
      await finish(m, info.data?.workspace);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function register(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const m = await api<Me>("/auth/register", {
        method: "POST",
        workspace: null,
        body: { name, email: info.data!.email, password, invite_token: token },
      });
      await finish(m, info.data?.workspace);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (info.isLoading || me.isLoading) return <Spinner />;
  if (info.error)
    return (
      <div>
        <h1 className="font-display text-[28px] leading-tight">Invitation unavailable</h1>
        <Callout tone="err" className="mt-6">
          {errorMessage(info.error)}. Ask the workspace owner for a new invitation.
        </Callout>
      </div>
    );
  const inv = info.data!;
  const signedIn = me.data?.user;
  return (
    <div>
      <h1 className="font-display text-[28px] leading-tight">Join {inv.workspace}</h1>
      <p className="mt-1 text-sm text-muted">
        You&apos;ve been invited as <span className="font-medium text-fg">{inv.role.replace("_", " ")}</span> ({inv.email}).
      </p>
      <div className="mt-8 space-y-4">
        {error && <Callout tone="err">{error}</Callout>}
        {signedIn ? (
          signedIn.email === inv.email.toLowerCase() ? (
            <Button variant="primary" size="lg" className="w-full" loading={busy} onClick={accept}>
              Accept invitation
            </Button>
          ) : (
            <Callout tone="warn" title="Signed in as a different account">
              You are signed in as {signedIn.email}. Sign out and sign in as {inv.email} to accept.
            </Callout>
          )
        ) : inv.account_exists ? (
          <>
            <Callout tone="info">An account already exists for {inv.email}. Sign in to accept the invitation.</Callout>
            <Button variant="primary" size="lg" className="w-full" href={`/login?next=/invite/${token}`}>
              Sign in to accept
            </Button>
          </>
        ) : (
          <form onSubmit={register} className="space-y-4">
            <Field label="Email">
              <Input value={inv.email} disabled />
            </Field>
            <Field label="Your name" htmlFor="name">
              <Input id="name" required value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label="Password" htmlFor="pw" hint="At least 10 characters, with letters and numbers.">
              <Input id="pw" type="password" required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
              Create account and join
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
