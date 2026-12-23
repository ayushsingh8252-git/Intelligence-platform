"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { Button, Callout, Field, Input } from "@/components/ui";

export default function ResetPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [token, setToken] = React.useState<string | null>(null);
  const [pw, setPw] = React.useState("");
  const [pw2, setPw2] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    setToken(new URLSearchParams(window.location.search).get("token"));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (pw !== pw2) return setError("Passwords do not match.");
    setBusy(true);
    setError(null);
    try {
      await api("/auth/reset-password", { method: "POST", body: { token, password: pw }, workspace: null });
      await qc.invalidateQueries({ queryKey: ["me"] });
      router.replace("/dashboard");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <h1 className="font-display text-[28px] leading-tight">Choose a new password</h1>
      <p className="mt-1 text-sm text-muted">This signs out every other session on your account.</p>
      {token === null ? null : !token ? (
        <Callout tone="err" className="mt-8">
          This reset link is missing its token. Request a new link.
        </Callout>
      ) : (
        <form onSubmit={submit} className="mt-8 space-y-4">
          {error && <Callout tone="err">{error}</Callout>}
          <Field label="New password" htmlFor="pw" hint="At least 10 characters, with letters and numbers.">
            <Input id="pw" type="password" required autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          </Field>
          <Field label="Confirm password" htmlFor="pw2">
            <Input id="pw2" type="password" required autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
          </Field>
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
            Update password
          </Button>
        </form>
      )}
    </div>
  );
}
