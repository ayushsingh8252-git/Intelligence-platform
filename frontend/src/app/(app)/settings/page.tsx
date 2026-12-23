"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button, Card, CardHeader, Field, Input } from "@/components/ui";

export default function ProfileSettings() {
  const { me } = useSession();
  const qc = useQueryClient();
  const router = useRouter();
  const [name, setName] = React.useState(me.user.name);
  const [pw, setPw] = React.useState({ current_password: "", new_password: "" });
  const saveName = useMutation({
    mutationFn: () => api("/auth/me", { method: "PATCH", body: { name } }),
    onSuccess: (d) => {
      qc.setQueryData(["me"], d);
      toast.success("Profile updated");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const changePw = useMutation({
    mutationFn: () => api("/auth/change-password", { method: "POST", body: pw }),
    onSuccess: () => {
      setPw({ current_password: "", new_password: "" });
      toast.success("Password changed. Other sessions were signed out.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const logoutAll = useMutation({
    mutationFn: () => api("/auth/logout-all", { method: "POST" }),
    onSuccess: () => {
      qc.clear();
      router.replace("/login");
    },
  });
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Profile" />
        <div className="grid gap-4 p-5 sm:grid-cols-2">
          <Field label="Name">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Email" hint="Email changes are not supported yet.">
            <Input value={me.user.email} disabled />
          </Field>
          <div className="sm:col-span-2">
            <Button variant="primary" disabled={!name.trim() || name === me.user.name} loading={saveName.isPending} onClick={() => saveName.mutate()}>
              Save
            </Button>
          </div>
        </div>
      </Card>
      <Card>
        <CardHeader title="Password" description="At least 10 characters, with letters and numbers. Changing it signs out other sessions." />
        <div className="grid gap-4 p-5 sm:grid-cols-2">
          <Field label="Current password">
            <Input type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
          </Field>
          <Field label="New password">
            <Input type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
          </Field>
          <div className="sm:col-span-2">
            <Button variant="primary" disabled={!pw.current_password || pw.new_password.length < 10} loading={changePw.isPending} onClick={() => changePw.mutate()}>
              Change password
            </Button>
          </div>
        </div>
      </Card>
      <Card>
        <CardHeader title="Sessions" description="Sign out of every device, including this one." />
        <div className="p-5">
          <Button variant="secondary" loading={logoutAll.isPending} onClick={() => logoutAll.mutate()}>
            Sign out everywhere
          </Button>
        </div>
      </Card>
    </div>
  );
}
