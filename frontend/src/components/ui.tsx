"use client";

import * as React from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { AnimatePresence, LayoutGroup, animate, motion, useInView, useReducedMotion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Info, Loader2, PlugZap, X, XCircle } from "lucide-react";
import {
  cn,
  EVIDENCE_LABELS,
  INV_STATUS,
  AGENT_STATUS,
  PROPOSAL_STATUS,
  SEVERITY_LABEL,
  type Tone,
} from "@/lib/format";

/* ------------------------------------------------------------------ buttons */
type BtnVariant = "primary" | "secondary" | "ghost" | "danger" | "accent" | "outline";
type BtnSize = "xs" | "sm" | "md" | "lg";

const btnBase =
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-[background-color,border-color,color,box-shadow,transform] duration-150 ease-[var(--ease)] active:scale-[0.97] disabled:pointer-events-none disabled:opacity-50 select-none";
const btnVariants: Record<BtnVariant, string> = {
  primary: "bg-fg text-bg hover:bg-fg/85 shadow-[inset_0_1px_0_rgb(255_255_255/0.12),0_1px_2px_rgb(0_0_0/0.12)]",
  accent: "bg-accent text-accent-fg hover:bg-accent-hover shadow-card",
  secondary: "bg-surface text-fg border border-border hover:border-border-strong hover:bg-bg-subtle shadow-[0_1px_2px_rgb(0_0_0/0.04)]",
  outline: "border border-border-strong text-fg hover:bg-bg-subtle",
  ghost: "text-muted hover:text-fg hover:bg-bg-muted",
  danger: "bg-err text-white hover:opacity-90",
};
const btnSizes: Record<BtnSize, string> = {
  xs: "h-7 px-2 text-xs",
  sm: "h-8 px-3 text-[13px]",
  md: "h-9 px-3.5 text-[13.5px]",
  lg: "h-11 px-5 text-[15px] rounded-lg",
};

export type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: BtnVariant;
  size?: BtnSize;
  loading?: boolean;
  href?: string;
  external?: boolean;
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", loading, className, children, href, external, disabled, ...rest },
  ref,
) {
  const cls = cn(btnBase, btnVariants[variant], btnSizes[size], className);
  if (href) {
    if (external)
      return (
        <a href={href} className={cls} target="_blank" rel="noreferrer">
          {children}
        </a>
      );
    return (
      <Link href={href} className={cls}>
        {children}
      </Link>
    );
  }
  return (
    <button ref={ref} className={cls} disabled={disabled || loading} {...rest}>
      {loading && <Loader2 className="size-3.5 animate-spin" />}
      {children}
    </button>
  );
});

/* ------------------------------------------------------------------ surfaces */
export function Card({ className, interactive, ...p }: React.HTMLAttributes<HTMLDivElement> & { interactive?: boolean }) {
  return <div className={cn("rounded-xl border border-border bg-surface shadow-card", interactive && "lift", className)} {...p} />;
}

export function CardHeader({
  title,
  description,
  action,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex items-start justify-between gap-4 border-b border-border px-5 py-4", className)}>
      <div className="min-w-0">
        <h3 className="text-[14px] font-medium text-fg">{title}</h3>
        {description && <p className="mt-0.5 text-[13px] text-muted">{description}</p>}
      </div>
      {action && <div className="flex shrink-0 items-center gap-2">{action}</div>}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  eyebrow,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  eyebrow?: React.ReactNode;
}) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="enter min-w-0">
        {eyebrow && <div className="mb-1 text-xs font-medium text-subtle">{eyebrow}</div>}
        <h1 className="font-display text-[26px] leading-[1.1] text-fg sm:text-[28px]">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm text-muted">{description}</p>}
      </div>
      {actions && (
        <div className="enter flex flex-wrap items-center gap-2" style={stagger(1)}>
          {actions}
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ badges */
const toneCls: Record<Tone, string> = {
  neutral: "bg-bg-muted text-muted border-border",
  accent: "bg-accent-soft text-accent-soft-fg border-transparent",
  ok: "bg-ok-bg text-ok border-transparent",
  warn: "bg-warn-bg text-warn border-transparent",
  err: "bg-err-bg text-err border-transparent",
  info: "bg-[var(--sev-low-bg)] text-[var(--sev-low)] border-transparent",
};

export function Badge({
  tone = "neutral",
  className,
  children,
  dot,
  title,
}: {
  tone?: Tone;
  className?: string;
  children: React.ReactNode;
  dot?: boolean;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-md border px-1.5 text-[11px] font-medium",
        toneCls[tone],
        className,
      )}
    >
      {dot && <span className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

export function StatusBadge({ status, kind = "investigation" }: { status: string; kind?: "investigation" | "agent" | "proposal" }) {
  const map = kind === "agent" ? AGENT_STATUS : kind === "proposal" ? PROPOSAL_STATUS : INV_STATUS;
  const m = map[status] ?? { label: status.replace(/_/g, " "), tone: "neutral" as Tone };
  const live = m.tone === "accent" && kind !== "proposal";
  return (
    <Badge tone={m.tone}>
      {live ? <Loader2 className="size-3 animate-spin" /> : <span className="size-1.5 rounded-full bg-current" />}
      {m.label}
    </Badge>
  );
}

export function SeverityBadge({ severity, className }: { severity: string; className?: string }) {
  return (
    <span
      className={cn("inline-flex h-5 items-center gap-1 rounded-md px-1.5 text-[11px] font-semibold", className)}
      style={{ background: `var(--sev-${severity}-bg)`, color: `var(--sev-${severity})` }}
    >
      <SeverityGlyph severity={severity} />
      {SEVERITY_LABEL[severity] ?? severity}
    </span>
  );
}

function SeverityGlyph({ severity }: { severity: string }) {
  const bars = { critical: 4, high: 3, medium: 2, low: 1, info: 0 }[severity] ?? 0;
  return (
    <span className="inline-flex items-end gap-[1.5px]" aria-hidden>
      {[1, 2, 3, 4].map((i) => (
        <span
          key={i}
          className="w-[2px] rounded-sm"
          style={{ height: 3 + i * 1.6, background: "currentColor", opacity: i <= bars ? 1 : 0.25 }}
        />
      ))}
    </span>
  );
}

export function EvidenceBadge({ type }: { type: string }) {
  const m = EVIDENCE_LABELS[type] ?? { label: type, hint: "" };
  const tone: Tone =
    type === "verified_check" ? "ok" : type === "provider_measurement" ? "info" : type === "ai_interpretation" ? "accent" : "neutral";
  return (
    <Badge tone={tone} title={m.hint}>
      {m.label}
    </Badge>
  );
}

/* ------------------------------------------------------------------ forms */
export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className, ...p },
  ref,
) {
  return (
    <input
      ref={ref}
      className={cn(
        "h-9 w-full rounded-lg border border-border bg-surface px-3 text-sm text-fg shadow-card no-focus-ring outline-none transition placeholder:text-subtle focus:border-accent focus:ring-2 focus:ring-[var(--ring)] disabled:opacity-60",
        className,
      )}
      {...p}
    />
  );
});

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, ...p }, ref) {
    return (
      <textarea
        ref={ref}
        className={cn(
          "min-h-[84px] w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm text-fg shadow-card no-focus-ring outline-none transition placeholder:text-subtle focus:border-accent focus:ring-2 focus:ring-[var(--ring)]",
          className,
        )}
        {...p}
      />
    );
  },
);

export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(function Select(
  { className, children, ...p },
  ref,
) {
  return (
    <select
      ref={ref}
      className={cn(
        "h-9 w-full appearance-none rounded-lg border border-border bg-surface bg-[length:14px] bg-[right_10px_center] bg-no-repeat px-3 pr-8 text-sm text-fg shadow-card no-focus-ring outline-none focus:border-accent focus:ring-2 focus:ring-[var(--ring)]",
        className,
      )}
      style={{
        backgroundImage:
          "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%238b8b85' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")",
      }}
      {...p}
    >
      {children}
    </select>
  );
});

export function Label({ children, htmlFor, className }: { children: React.ReactNode; htmlFor?: string; className?: string }) {
  return (
    <label htmlFor={htmlFor} className={cn("mb-1.5 block text-[13px] font-medium text-fg", className)}>
      {children}
    </label>
  );
}

export function Field({
  label,
  hint,
  error,
  children,
  className,
  htmlFor,
  optional,
}: {
  label?: React.ReactNode;
  hint?: React.ReactNode;
  error?: string;
  children: React.ReactNode;
  className?: string;
  htmlFor?: string;
  optional?: boolean;
}) {
  // Tie the label (and hint/error) to the control even when the caller passes no id.
  const autoId = React.useId();
  const only = React.isValidElement<{ id?: string; "aria-describedby"?: string; "aria-invalid"?: boolean }>(children) &&
    (children.type === Input || children.type === Textarea || children.type === Select)
    ? children
    : null;
  const id = htmlFor ?? only?.props.id ?? (only ? autoId : undefined);
  const noteId = `${autoId}-note`;
  const control = only
    ? React.cloneElement(only, {
        id,
        "aria-describedby": error || hint ? noteId : only.props["aria-describedby"],
        "aria-invalid": error ? true : only.props["aria-invalid"],
      })
    : children;
  return (
    <div className={className}>
      {label && (
        <Label htmlFor={id}>
          {label}
          {optional && <span className="ml-1 font-normal text-subtle">(optional)</span>}
        </Label>
      )}
      {control}
      {error ? (
        <p id={noteId} className="mt-1 text-xs text-err">{error}</p>
      ) : hint ? (
        <p id={noteId} className="mt-1 text-xs text-subtle">{hint}</p>
      ) : null}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label?: React.ReactNode;
  disabled?: boolean;
}) {
  return (
    <label className={cn("inline-flex cursor-pointer items-center gap-2 text-sm", disabled && "opacity-50")}>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cn(
          "relative h-5 w-9 shrink-0 rounded-full transition-colors",
          checked ? "bg-accent" : "bg-border-strong",
        )}
      >
        <span
          className={cn(
            "absolute left-0 top-0.5 size-4 rounded-full bg-white shadow transition-transform",
            checked ? "translate-x-[18px]" : "translate-x-0.5",
          )}
        />
      </button>
      {label && <span className="text-fg">{label}</span>}
    </label>
  );
}

export function Checkbox({
  checked,
  onChange,
  label,
  description,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: React.ReactNode;
  description?: React.ReactNode;
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition",
        checked ? "border-accent bg-accent-soft/50" : "border-border bg-surface hover:bg-bg-subtle",
      )}
    >
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-4 accent-[var(--accent)]" />
      <span className="min-w-0">
        <span className="block text-sm font-medium text-fg">{label}</span>
        {description && <span className="mt-0.5 block text-xs text-muted">{description}</span>}
      </span>
    </label>
  );
}

/** Comma/enter separated tag input */
export function TagInput({
  value,
  onChange,
  placeholder,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  placeholder?: string;
}) {
  const [draft, setDraft] = React.useState("");
  const add = (raw: string) => {
    const parts = raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .filter((s) => !value.includes(s));
    if (parts.length) onChange([...value, ...parts]);
    setDraft("");
  };
  return (
    <div className="flex min-h-9 w-full flex-wrap items-center gap-1.5 rounded-lg border border-border bg-surface px-2 py-1.5 shadow-card focus-within:border-accent focus-within:ring-2 focus-within:ring-[var(--ring)]">
      {value.map((t) => (
        <span key={t} className="inline-flex items-center gap-1 rounded-md bg-bg-muted px-1.5 py-0.5 text-xs text-fg">
          {t}
          <button type="button" aria-label={`Remove ${t}`} onClick={() => onChange(value.filter((x) => x !== t))} className="text-subtle hover:text-fg">
            <X className="size-3" />
          </button>
        </span>
      ))}
      <input
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === ",") {
            e.preventDefault();
            add(draft);
          } else if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
        }}
        onBlur={() => draft && add(draft)}
        placeholder={value.length ? "" : placeholder}
        className="min-w-[120px] flex-1 bg-transparent px-1 text-sm outline-none placeholder:text-subtle"
      />
    </div>
  );
}

/* ------------------------------------------------------------------ feedback */
export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("size-4 animate-spin text-subtle", className)} />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("skeleton rounded-md", className)} />;
}

export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-5" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon?: React.ComponentType<{ className?: string }>;
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("enter flex flex-col items-center justify-center px-6 py-14 text-center", className)}>
      {Icon && (
        <div className="mb-3 grid size-10 place-items-center rounded-xl border border-border bg-bg-subtle shadow-card">
          <Icon className="size-5 text-subtle" />
        </div>
      )}
      <div className="text-sm font-semibold text-fg">{title}</div>
      {description && <p className="mt-1 max-w-sm text-[13px] text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Honest "data source not connected" state — never shows placeholder numbers. */
export function Unavailable({
  title,
  detail,
  action,
  className,
}: {
  title: React.ReactNode;
  detail?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex items-start gap-3 rounded-lg border border-dashed border-border-strong bg-bg-subtle p-4", className)}>
      <PlugZap className="mt-0.5 size-4 shrink-0 text-subtle" />
      <div className="min-w-0 text-[13px]">
        <div className="font-medium text-fg">{title}</div>
        {detail && <div className="mt-0.5 text-muted">{detail}</div>}
        {action && <div className="mt-2">{action}</div>}
      </div>
    </div>
  );
}

export function Callout({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: "info" | "warn" | "err" | "ok";
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}) {
  const Icon = tone === "warn" ? AlertTriangle : tone === "err" ? XCircle : tone === "ok" ? CheckCircle2 : Info;
  const cls = {
    info: "bg-[var(--sev-low-bg)] text-[var(--sev-low)]",
    warn: "bg-warn-bg text-warn",
    err: "bg-err-bg text-err",
    ok: "bg-ok-bg text-ok",
  }[tone];
  return (
    <div className={cn("flex gap-3 rounded-lg p-3 text-[13px]", cls, className)}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0">
        {title && <div className="font-semibold">{title}</div>}
        {children && <div className="text-fg/80">{children}</div>}
      </div>
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : "Something went wrong";
  return (
    <EmptyState
      icon={XCircle}
      title="Couldn't load this"
      description={msg}
      action={retry ? <Button size="sm" onClick={retry}>Try again</Button> : undefined}
    />
  );
}

/* ------------------------------------------------------------------ data display */
export function Stat({
  label,
  value,
  hint,
  icon: Icon,
  href,
  index = 0,
  className,
}: {
  label: React.ReactNode;
  value: React.ReactNode;
  hint?: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }>;
  href?: string;
  /** Position in a row of stats, for the staggered entrance. */
  index?: number;
  className?: string;
}) {
  const inner = (
    <>
      <div className="flex items-center justify-between text-[13px] text-muted">
        <span>{label}</span>
        {Icon && <Icon className="size-4 text-subtle" />}
      </div>
      <div className="tabular font-display mt-2.5 text-[30px] leading-none text-fg">
        {typeof value === "number" ? <CountUp value={value} /> : value}
      </div>
      {hint && <div className="mt-2 text-xs text-subtle">{hint}</div>}
    </>
  );
  const cls = cn("enter block rounded-xl border border-border bg-surface p-4 shadow-card", className);
  return href ? (
    <Link href={href} className={cn(cls, "lift group")} style={stagger(index)}>
      {inner}
    </Link>
  ) : (
    <div className={cls} style={stagger(index)}>
      {inner}
    </div>
  );
}

export function KV({ k, v, mono }: { k: React.ReactNode; v: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4 py-1.5 text-[13px]">
      <span className="shrink-0 text-muted">{k}</span>
      <span className={cn("min-w-0 text-right text-fg", mono && "font-mono text-xs")}>{v ?? "—"}</span>
    </div>
  );
}

export function ScoreRing({ value, size = 64, label }: { value: number | null | undefined; size?: number; label?: string }) {
  const r = size / 2 - 5;
  const c = 2 * Math.PI * r;
  const v = typeof value === "number" ? Math.max(0, Math.min(100, value)) : null;
  return (
    <div className="relative inline-grid place-items-center" style={{ width: size, height: size }} title={label}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--bg-muted)" strokeWidth={5} />
        {v !== null && (
          <motion.circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke="var(--accent)"
            strokeWidth={5}
            strokeLinecap="round"
            strokeDasharray={c}
            initial={{ strokeDashoffset: c }}
            animate={{ strokeDashoffset: c - (v / 100) * c }}
            transition={{ duration: 1, ease: EASE }}
          />
        )}
      </svg>
      <span className="tabular absolute text-sm font-semibold text-fg">{v === null ? "—" : <CountUp value={v} />}</span>
    </div>
  );
}

export function Bar({ value, max = 100, className }: { value: number; max?: number; className?: string }) {
  const pct = max ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  return (
    <div className={cn("h-1.5 w-full overflow-hidden rounded-full bg-bg-muted", className)}>
      <motion.div
        className="h-full origin-left rounded-full bg-accent"
        initial={{ scaleX: 0 }}
        animate={{ scaleX: pct / 100 }}
        transition={{ duration: 0.8, ease: EASE }}
      />
    </div>
  );
}

export function Avatar({ name, className }: { name?: string | null; className?: string }) {
  const initials = (name || "?")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
  return (
    <span className={cn("inline-grid size-7 shrink-0 place-items-center rounded-full bg-bg-muted text-[11px] font-semibold text-muted", className)}>
      {initials || "?"}
    </span>
  );
}

/* ------------------------------------------------------------------ tabs */
export function Tabs<T extends string>({
  value,
  onChange,
  tabs,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  tabs: { value: T; label: React.ReactNode; count?: number | null; disabled?: boolean }[];
  className?: string;
}) {
  const group = React.useId();
  return (
    <LayoutGroup id={group}>
      <div role="tablist" className={cn("flex items-center gap-1 overflow-x-auto border-b border-border", className)}>
        {tabs.map((t) => (
          <button
            key={t.value}
            role="tab"
            aria-selected={value === t.value}
            disabled={t.disabled}
            onClick={() => onChange(t.value)}
            className={cn(
              "group relative flex h-9 items-center gap-1.5 whitespace-nowrap px-2.5 text-[13px] font-medium transition-colors duration-200 disabled:opacity-40",
              value === t.value ? "text-fg" : "text-muted hover:text-fg",
            )}
          >
            <span className="absolute inset-x-0.5 inset-y-1 -z-0 rounded-md bg-bg-muted opacity-0 transition-opacity duration-200 group-hover:opacity-60" />
            <span className="relative">{t.label}</span>
            {typeof t.count === "number" && (
              <span className="tabular relative rounded bg-bg-muted px-1 text-[11px] text-muted">{t.count}</span>
            )}
            {value === t.value && (
              <motion.span layoutId="tab-underline" className="absolute inset-x-1 -bottom-px h-[2px] rounded-full bg-fg" transition={SPRING} />
            )}
          </button>
        ))}
      </div>
    </LayoutGroup>
  );
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  size = "sm",
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: React.ReactNode }[];
  size?: "xs" | "sm";
}) {
  const group = React.useId();
  return (
    <LayoutGroup id={group}>
      <div className="inline-flex rounded-lg border border-border bg-bg-subtle p-0.5" role="group">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            aria-pressed={value === o.value}
            onClick={() => onChange(o.value)}
            className={cn(
              "relative rounded-md px-2.5 font-medium transition-colors duration-200",
              size === "xs" ? "h-6 text-xs" : "h-7 text-[13px]",
              value === o.value ? "text-fg" : "text-muted hover:text-fg",
            )}
          >
            {value === o.value && (
              <motion.span
                layoutId="seg-pill"
                className="absolute inset-0 rounded-md bg-surface shadow-[0_1px_2px_rgb(0_0_0/0.08)] ring-1 ring-border"
                transition={SPRING}
              />
            )}
            <span className="relative">{o.label}</span>
          </button>
        ))}
      </div>
    </LayoutGroup>
  );
}

/* ------------------------------------------------------------------ overlays */
function useMounted() {
  const [m, setM] = React.useState(false);
  React.useEffect(() => setM(true), []);
  return m;
}

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "md",
}: {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  description?: React.ReactNode;
  children?: React.ReactNode;
  footer?: React.ReactNode;
  size?: "sm" | "md" | "lg" | "xl";
}) {
  const mounted = useMounted();
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!mounted) return null;
  const w = { sm: "max-w-md", md: "max-w-lg", lg: "max-w-2xl", xl: "max-w-4xl" }[size];
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto p-4 pt-[10vh]">
          <motion.div
            className="fixed inset-0 bg-black/30 backdrop-blur-[2px]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            className={cn("relative w-full rounded-2xl border border-border bg-surface-raised shadow-pop", w)}
            initial={{ opacity: 0, y: 10, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.98, transition: { duration: 0.14 } }}
            transition={{ duration: 0.32, ease: EASE }}
          >
            <div className="flex items-start justify-between gap-4 px-5 pt-5">
              <div>
                <h2 className="text-base font-semibold text-fg">{title}</h2>
                {description && <p className="mt-1 text-[13px] text-muted">{description}</p>}
              </div>
              <button onClick={onClose} aria-label="Close" className="rounded-md p-1 text-subtle hover:bg-bg-muted hover:text-fg">
                <X className="size-4" />
              </button>
            </div>
            <div className="px-5 py-4">{children}</div>
            {footer && <div className="flex justify-end gap-2 border-t border-border px-5 py-3">{footer}</div>}
          </motion.div>
        </div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

export function Drawer({
  open,
  onClose,
  title,
  children,
  width = 560,
  headerExtra,
}: {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  children?: React.ReactNode;
  width?: number;
  headerExtra?: React.ReactNode;
}) {
  const mounted = useMounted();
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!mounted) return null;
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50">
          <motion.div className="absolute inset-0 bg-black/20" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.aside
            role="dialog"
            aria-modal="true"
            className="absolute inset-y-0 right-0 flex w-full flex-col border-l border-border bg-surface-raised shadow-pop"
            style={{ maxWidth: width }}
            initial={{ x: 48, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 48, opacity: 0, transition: { duration: 0.16 } }}
            transition={{ duration: 0.36, ease: EASE }}
          >
            <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-3.5">
              <div className="min-w-0 truncate text-sm font-semibold">{title}</div>
              <div className="flex items-center gap-2">
                {headerExtra}
                <button onClick={onClose} aria-label="Close" className="rounded-md p-1 text-subtle hover:bg-bg-muted hover:text-fg">
                  <X className="size-4" />
                </button>
              </div>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
          </motion.aside>
        </div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

export function Menu({
  trigger,
  children,
  align = "end",
  className,
}: {
  trigger: (props: { open: boolean; toggle: () => void }) => React.ReactNode;
  children: (close: () => void) => React.ReactNode;
  align?: "start" | "end";
  className?: string;
}) {
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      {trigger({ open, toggle: () => setOpen((o) => !o) })}
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, scale: 0.97, y: -4 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.98, transition: { duration: 0.1 } }}
            transition={{ duration: 0.2, ease: EASE }}
            className={cn(
              "absolute z-40 mt-1 min-w-[200px] rounded-xl border border-border bg-surface-raised p-1 shadow-pop",
              align === "end" ? "right-0 origin-top-right" : "left-0 origin-top-left",
              className,
            )}
          >
            {children(() => setOpen(false))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function MenuItem({
  children,
  onClick,
  href,
  danger,
  icon: Icon,
}: {
  children: React.ReactNode;
  onClick?: () => void;
  href?: string;
  danger?: boolean;
  icon?: React.ComponentType<{ className?: string }>;
}) {
  const cls = cn(
    "flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-[13px] transition-colors duration-150",
    danger ? "text-err hover:bg-err-bg" : "text-fg hover:bg-bg-muted",
  );
  const content = (
    <>
      {Icon && <Icon className="size-4 text-subtle" />}
      {children}
    </>
  );
  if (href)
    return (
      <Link href={href} className={cls} onClick={onClick}>
        {content}
      </Link>
    );
  return (
    <button type="button" className={cls} onClick={onClick}>
      {content}
    </button>
  );
}

export function ConfirmButton({
  onConfirm,
  title,
  description,
  confirmLabel = "Confirm",
  children,
  variant = "ghost",
  size = "sm",
  danger = true,
}: {
  onConfirm: () => Promise<unknown> | void;
  title: string;
  description?: string;
  confirmLabel?: string;
  children: React.ReactNode;
  variant?: BtnVariant;
  size?: BtnSize;
  danger?: boolean;
}) {
  const [open, setOpen] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  return (
    <>
      <Button variant={variant} size={size} onClick={() => setOpen(true)}>
        {children}
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={title}
        description={description}
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              variant={danger ? "danger" : "primary"}
              loading={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await onConfirm();
                  setOpen(false);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {confirmLabel}
            </Button>
          </>
        }
      />
    </>
  );
}

/* ------------------------------------------------------------------ table */
export function Table({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("overflow-x-auto", className)}>
      <table className="w-full border-collapse text-[13px]">{children}</table>
    </div>
  );
}
export function Th({ children, className }: { children?: React.ReactNode; className?: string }) {
  return (
    <th className={cn("border-b border-border bg-bg-subtle/70 px-4 py-2 text-left text-xs font-medium whitespace-nowrap text-muted", className)}>
      {children}
    </th>
  );
}
export function Td({ children, className, colSpan }: { children?: React.ReactNode; className?: string; colSpan?: number }) {
  return (
    <td colSpan={colSpan} className={cn("border-b border-border px-4 py-2.5 align-middle text-fg", className)}>
      {children}
    </td>
  );
}

export function SectionTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between">
      <h2 className="text-sm font-semibold text-fg">{children}</h2>
      {action}
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = React.useState(false);
  return (
    <Button
      size="sm"
      variant="secondary"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
    >
      {done ? "Copied" : label}
    </Button>
  );
}

/* ------------------------------------------------------------------ motion
   One easing family (ease-out-quint) and one spring for indicators. Every primitive respects
   prefers-reduced-motion and animates transform/opacity only. */
export const EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];
export const SPRING = { type: "spring" as const, stiffness: 520, damping: 42, mass: 0.9 };

/** style={stagger(i)} on an element with the .enter / .enter-row / .enter-rise class. */
export function stagger(i: number, delayMs = 0): React.CSSProperties {
  return { ["--i" as string]: i, ...(delayMs ? { ["--d" as string]: `${delayMs}ms` } : {}) } as React.CSSProperties;
}

/** Animated number. Counts from the previous value (0 on mount) to the new one. */
export function CountUp({
  value,
  decimals,
  duration = 0.9,
  format,
  className,
  startOnView,
}: {
  value: number;
  decimals?: number;
  duration?: number;
  format?: (n: number) => string;
  className?: string;
  /** Wait until the number scrolls into view (landing pages). */
  startOnView?: boolean;
}) {
  const reduce = useReducedMotion();
  const ref = React.useRef<HTMLSpanElement>(null);
  const prev = React.useRef(0);
  const seen = useInView(ref, { once: true, margin: "0px 0px -10% 0px" });
  const ready = !startOnView || seen;
  const d = decimals ?? (Number.isInteger(value) ? 0 : 1);
  const fmt = React.useCallback(
    (n: number) => (format ? format(n) : n.toLocaleString("en", { minimumFractionDigits: d, maximumFractionDigits: d })),
    [format, d],
  );
  React.useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!ready && !reduce) {
      el.textContent = fmt(0);
      return;
    }
    const from = prev.current;
    prev.current = value;
    if (reduce || from === value || !Number.isFinite(value)) {
      el.textContent = fmt(value);
      return;
    }
    el.textContent = fmt(from);
    const controls = animate(from, value, { duration, ease: EASE, onUpdate: (v) => (el.textContent = fmt(v)) });
    return () => controls.stop();
  }, [value, reduce, duration, fmt, ready]);
  return (
    <span className={cn("tabular", className)}>
      <span className="sr-only">{fmt(value)}</span>
      <span ref={ref} aria-hidden>
        {fmt(value)}
      </span>
    </span>
  );
}

/** Scroll reveal: fade, rise and de-blur once when the element enters the viewport. */
export function Reveal({
  children,
  className,
  delay = 0,
  y = 18,
  as = "div",
}: {
  children: React.ReactNode;
  className?: string;
  delay?: number;
  y?: number;
  as?: "div" | "section" | "li";
}) {
  const reduce = useReducedMotion();
  const Comp = motion[as];
  if (reduce) {
    const Plain = as;
    return <Plain className={className}>{children}</Plain>;
  }
  return (
    <Comp
      className={className}
      initial={{ opacity: 0, y, filter: "blur(6px)" }}
      whileInView={{ opacity: 1, y: 0, filter: "blur(0px)" }}
      viewport={{ once: true, margin: "0px 0px -12% 0px" }}
      transition={{ duration: 0.9, ease: EASE, delay }}
    >
      {children}
    </Comp>
  );
}

/** Route-level transition for app pages: a short fade and rise keyed by pathname. */
export function PageTransition({ children, routeKey, className }: { children: React.ReactNode; routeKey: string; className?: string }) {
  const reduce = useReducedMotion();
  return (
    <motion.div
      key={routeKey}
      className={className}
      initial={reduce ? { opacity: 0 } : { opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reduce ? 0.01 : 0.42, ease: EASE }}
    >
      {children}
    </motion.div>
  );
}
