"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ListTodo, Plus, Trash2 } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { cn, date, titleCase } from "@/lib/format";
import { useWsKey } from "@/lib/session";
import type { Client, Task } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Input, LoadingBlock, Modal, PageHeader, Select, Textarea } from "@/components/ui";

const COLS: { key: Task["status"]; label: string }[] = [
  { key: "todo", label: "To do" },
  { key: "in_progress", label: "In progress" },
  { key: "blocked", label: "Blocked" },
  { key: "done", label: "Done" },
];

interface Members {
  members: { user_id: string; name: string; role: string }[];
}

export default function TasksPage() {
  const qc = useQueryClient();
  const [client, setClient] = React.useState("");
  const [assignee, setAssignee] = React.useState("");
  const key = useWsKey("tasks", client, assignee);
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<Task[]>(`/tasks?${new URLSearchParams({ ...(client && { client_id: client }), ...(assignee && { assignee_id: assignee }) })}`),
  });
  const clients = useQuery({ queryKey: useWsKey("clients", ""), queryFn: () => api<Client[]>("/clients") });
  const members = useQuery({ queryKey: useWsKey("members"), queryFn: () => api<Members>("/workspaces/current/members") });
  const team = (members.data?.members ?? []).filter((m) => m.role !== "client_viewer");
  const [edit, setEdit] = React.useState<Partial<Task> | null>(null);

  const save = useMutation({
    mutationFn: (t: Partial<Task>) => {
      const body = {
        title: t.title,
        description: t.description || null,
        status: t.status ?? "todo",
        priority: t.priority ?? "medium",
        assignee_id: t.assignee_id || null,
        due_date: t.due_date || null,
        client_id: t.client_id || null,
        investigation_id: t.investigation_id || null,
        finding_id: t.finding_id || null,
      };
      return t.id ? api(`/tasks/${t.id}`, { method: "PATCH", body }) : api(`/tasks`, { method: "POST", body });
    },
    onSuccess: () => {
      qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("tasks") });
      setEdit(null);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/tasks/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ predicate: (x) => x.queryKey.includes("tasks") });
      setEdit(null);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const tasks = q.data ?? [];
  return (
    <div>
      <PageHeader
        title="Tasks"
        description="Implementation work for your team. Create tasks directly, or from any finding."
        actions={
          <>
            <Select className="h-8 w-44" value={client} onChange={(e) => setClient(e.target.value)} aria-label="Client">
              <option value="">All clients</option>
              {(clients.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
            <Select className="h-8 w-40" value={assignee} onChange={(e) => setAssignee(e.target.value)} aria-label="Assignee">
              <option value="">Anyone</option>
              {team.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name}
                </option>
              ))}
            </Select>
            <Button variant="primary" onClick={() => setEdit({ status: "todo", priority: "medium", client_id: client || null })}>
              <Plus className="size-4" /> New task
            </Button>
          </>
        }
      />
      {q.isLoading ? (
        <LoadingBlock rows={6} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !tasks.length ? (
        <Card>
          <EmptyState
            icon={ListTodo}
            title="No tasks"
            description="Open a finding and choose “Create task”, or add one here."
            action={<Button onClick={() => setEdit({ status: "todo", priority: "medium" })}>New task</Button>}
          />
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-4">
          {COLS.map((col) => {
            const xs = tasks.filter((t) => t.status === col.key);
            return (
              <div key={col.key} className="rounded-xl border border-border bg-bg-subtle p-3">
                <div className="mb-3 flex items-center justify-between text-[13px] font-semibold">
                  {col.label}
                  <span className="tabular text-xs font-normal text-subtle">{xs.length}</span>
                </div>
                <div className="space-y-2">
                  {xs.map((t) => (
                    <button
                      key={t.id}
                      onClick={() => setEdit(t)}
                      className="block w-full rounded-lg border border-border bg-surface p-3 text-left shadow-card transition hover:border-border-strong"
                    >
                      <div className="text-[13px] font-medium leading-snug">{t.title}</div>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                        <Badge tone={t.priority === "high" ? "err" : t.priority === "medium" ? "warn" : "neutral"}>{titleCase(t.priority)}</Badge>
                        {t.client_name && <span>{t.client_name}</span>}
                        {t.assignee_name && <span>· {t.assignee_name}</span>}
                        {t.due_date && (
                          <span className={cn(new Date(t.due_date) < new Date() && t.status !== "done" && "text-err")}>· due {date(t.due_date)}</span>
                        )}
                      </div>
                      {t.finding_id && <div className="mt-1 text-[11px] text-subtle">From a finding</div>}
                    </button>
                  ))}
                  {!xs.length && <div className="py-4 text-center text-[11px] text-subtle">Empty</div>}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <Modal
        open={!!edit}
        onClose={() => setEdit(null)}
        title={edit?.id ? "Edit task" : "New task"}
        size="lg"
        footer={
          <div className="flex w-full items-center justify-between">
            <div>
              {edit?.id && (
                <Button variant="ghost" onClick={() => del.mutate(edit.id!)} loading={del.isPending}>
                  <Trash2 className="size-4" /> Delete
                </Button>
              )}
            </div>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button variant="primary" disabled={!edit?.title?.trim()} loading={save.isPending} onClick={() => edit && save.mutate(edit)}>
                Save
              </Button>
            </div>
          </div>
        }
      >
        {edit && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Title" className="sm:col-span-2">
              <Input value={edit.title ?? ""} onChange={(e) => setEdit({ ...edit, title: e.target.value })} autoFocus />
            </Field>
            <Field label="Description" className="sm:col-span-2" optional>
              <Textarea value={edit.description ?? ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} className="min-h-[110px]" />
            </Field>
            <Field label="Status">
              <Select value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value as Task["status"] })}>
                {COLS.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Priority">
              <Select value={edit.priority} onChange={(e) => setEdit({ ...edit, priority: e.target.value as Task["priority"] })}>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </Select>
            </Field>
            <Field label="Assignee" optional>
              <Select value={edit.assignee_id ?? ""} onChange={(e) => setEdit({ ...edit, assignee_id: e.target.value || null })}>
                <option value="">Unassigned</option>
                {team.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Due date" optional>
              <Input type="date" value={edit.due_date ?? ""} onChange={(e) => setEdit({ ...edit, due_date: e.target.value || null })} />
            </Field>
            <Field label="Client" optional className="sm:col-span-2">
              <Select value={edit.client_id ?? ""} onChange={(e) => setEdit({ ...edit, client_id: e.target.value || null })}>
                <option value="">No client</option>
                {(clients.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
            {edit.investigation_id && (
              <p className="text-xs text-subtle sm:col-span-2">
                Linked to{" "}
                <Link className="text-accent hover:underline" href={`/investigations/${edit.investigation_id}?tab=findings`}>
                  an investigation
                </Link>
                .
              </p>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}
