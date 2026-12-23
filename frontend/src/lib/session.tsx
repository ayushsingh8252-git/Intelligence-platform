"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api, ApiError, getWorkspaceId, setWorkspaceId } from "@/lib/api";
import type { Me } from "@/lib/types";

type Ws = Me["workspaces"][number];

interface SessionCtx {
  me: Me;
  workspace: Ws;
  setWorkspace: (id: string) => void;
  isOwner: boolean;
  isViewer: boolean;
  canRun: boolean;
  refresh: () => Promise<unknown>;
}

const Ctx = React.createContext<SessionCtx | null>(null);

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/auth/me", { workspace: null }),
    retry: false,
    staleTime: 60_000,
  });
}

export function SessionProvider({ children, fallback }: { children: React.ReactNode; fallback: React.ReactNode }) {
  const router = useRouter();
  const qc = useQueryClient();
  const meQ = useMe();
  const [wsId, setWsId] = React.useState<string | null>(null);

  React.useEffect(() => {
    const onUnauth = () => {
      qc.clear();
      router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
    };
    window.addEventListener("gi:unauthorized", onUnauth);
    return () => window.removeEventListener("gi:unauthorized", onUnauth);
  }, [qc, router]);

  React.useEffect(() => {
    if (meQ.error instanceof ApiError && meQ.error.status === 401) {
      router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
    }
  }, [meQ.error, router]);

  const me = meQ.data;
  React.useEffect(() => {
    if (!me) return;
    if (!me.workspaces.length) {
      router.replace("/onboarding");
      return;
    }
    const stored = getWorkspaceId();
    const valid = me.workspaces.find((w) => w.id === stored) ?? me.workspaces[0];
    if (valid.id !== stored) setWorkspaceId(valid.id);
    setWsId(valid.id);
  }, [me, router]);

  const setWorkspace = React.useCallback(
    (id: string) => {
      setWorkspaceId(id);
      setWsId(id);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      router.push("/dashboard");
    },
    [qc, router],
  );

  const workspace = me?.workspaces.find((w) => w.id === wsId);
  if (!me || !workspace) return <>{fallback}</>;

  const value: SessionCtx = {
    me,
    workspace,
    setWorkspace,
    isOwner: workspace.role === "owner",
    isViewer: workspace.role === "client_viewer",
    canRun: workspace.role !== "client_viewer" && workspace.can_run_investigations,
    refresh: () => meQ.refetch(),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): SessionCtx {
  const v = React.useContext(Ctx);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}

/** Query keys are scoped by workspace so switching workspaces never shows another tenant's cache. */
export function useWsKey(...parts: unknown[]) {
  const { workspace } = useSession();
  return [workspace.id, ...parts];
}
