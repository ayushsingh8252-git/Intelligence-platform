"use client";

import * as React from "react";
import Link from "next/link";
import { api, errorMessage } from "@/lib/api";
import { Button, Callout, Field, Input } from "@/components/ui";

export default function ForgotPage() {
  const [email, setEmail] = React.useState("");
  const [state, setState] = React.useState<null | { delivery: string }>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ ok: boolean; email_delivery: string }>("/auth/forgot-password", {
        method: "POST",
        body: { email },
        workspace: null,
      });
      setState({ delivery: r.email_delivery });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <h1 className="font-display text-[28px] leading-tight">Reset your password</h1>
      <p className="mt-1 text-sm text-muted">We&apos;ll send a reset link that is valid for one hour.</p>
      {state ? (
        <div className="mt-8 space-y-4">
          <Callout tone="ok" title="Request received">
            If an account exists for {email}, a reset link has been issued.
          </Callout>
          {state.delivery === "not_configured" && (
            <Callout tone="warn" title="Email delivery is not configured on this server">
              The reset link was written to the API server log instead of being emailed. Configure SMTP in the server
              environment to deliver it by email.
            </Callout>
          )}
          <Button href="/login" variant="secondary" className="w-full">
            Back to sign in
          </Button>
        </div>
      ) : (
        <form onSubmit={submit} className="mt-8 space-y-4">
          {error && <Callout tone="err">{error}</Callout>}
          <Field label="Email" htmlFor="email">
            <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
            Send reset link
          </Button>
          <p className="text-center text-sm text-muted">
            <Link href="/login" className="hover:text-fg">
              Back to sign in
            </Link>
          </p>
        </form>
      )}
    </div>
  );
}
