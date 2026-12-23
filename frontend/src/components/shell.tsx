"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  Briefcase,
  Check,
  ChevronsUpDown,
  ClipboardList,
  FileText,
  Gauge,
  LogOut,
  MapPin,
  Menu as MenuIcon,
  Monitor,
  Moon,
  Plus,
  Radar,
  Route,
  ScrollText,
  Settings,
  Shield,
  Sparkles,
  Sun,
  Swords,
  Tag,
  Users,
  X,
  Search,
} from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { useSession } from "@/lib/session";
import { Avatar, Menu, MenuItem } from "@/components/ui";
import { Logo } from "@/components/logo";

type NavItem = { href: string; label: string; icon: React.ComponentType<{ className?: string }>; match?: string[] };

const AGENCY_NAV: { title?: string; items: NavItem[] }[] = [
  {
    items: [
      { href: "/dashboard", label: "Dashboard", icon: Gauge },
      { href: "/investigations", label: "Investigations", icon: Search, match: ["/investigations"] },
    ],
  },
  {
    title: "Intelligence",
    items: [
      { href: "/visibility", label: "AI Visibility", icon: Sparkles },
      { href: "/findings", label: "Findings", icon: ClipboardList },
      { href: "/competitors", label: "Competitors", icon: Swords },
      { href: "/local", label: "Local & Maps", icon: MapPin },
      { href: "/monitoring", label: "Monitoring", icon: Activity },
    ],
  },
  {
    title: "Delivery",
    items: [
      { href: "/clients", label: "Clients", icon: Briefcase },
      { href: "/roadmaps", label: "Roadmaps", icon: Route },
      { href: "/tasks", label: "Tasks", icon: ScrollText },
      { href: "/reports", label: "Reports", icon: FileText },
      { href: "/proposals", label: "Proposals", icon: BarChart3 },
      { href: "/services", label: "Services & pricing", icon: Tag },
    ],
  },
];

const VIEWER_NAV: { title?: string; items: NavItem[] }[] = [
  { items: [{ href: "/portal", label: "Reports & proposals", icon: FileText }] },
];

function NavLink({ item, onNavigate }: { item: NavItem; onNavigate?: () => void }) {
  const pathname = usePathname();
  const active = (item.match ?? [item.href]).some((m) => pathname === m || pathname.startsWith(m + "/"));
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      className={cn(
        "group flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] transition-colors",
        active ? "bg-surface font-medium text-fg shadow-[0_1px_2px_rgb(0_0_0/0.06)] ring-1 ring-border" : "text-muted hover:bg-bg-muted hover:text-fg",
      )}
    >
      <Icon className={cn("size-4", active ? "text-fg" : "text-subtle group-hover:text-muted")} />
      {item.label}
    </Link>
  );
}

function WorkspaceSwitcher() {
  const { me, workspace, setWorkspace } = useSession();
  const router = useRouter();
  return (
    <Menu
      align="start"
      className="w-[236px]"
      trigger={({ toggle }) => (
        <button
          onClick={toggle}
          className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition hover:bg-bg-muted"
        >
          <span
            className="grid size-7 shrink-0 place-items-center rounded-md text-[11px] font-bold text-white"
            style={{ background: workspace.brand_color || "var(--accent)" }}
          >
            {(workspace.brand_name || workspace.name).slice(0, 2).toUpperCase()}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-semibold text-fg">{workspace.brand_name || workspace.name}</span>
            <span className="block text-[11px] capitalize text-subtle">{workspace.role.replace("_", " ")}</span>
          </span>
          <ChevronsUpDown className="size-3.5 text-subtle" />
        </button>
      )}
    >
      {(close) => (
        <>
          <div className="px-2.5 pb-1 pt-1.5 text-[12px] text-subtle">Workspaces</div>
          {me.workspaces.map((w) => (
            <MenuItem
              key={w.id}
              onClick={() => {
                close();
                if (w.id !== workspace.id) setWorkspace(w.id);
              }}
            >
              <span className="flex-1 truncate">{w.brand_name || w.name}</span>
              {w.id === workspace.id && <Check className="size-3.5 text-accent" />}
            </MenuItem>
          ))}
          <div className="my-1 h-px bg-border" />
          <MenuItem
            icon={Plus}
            onClick={() => {
              close();
              router.push("/onboarding");
            }}
          >
            New workspace
          </MenuItem>
        </>
      )}
    </Menu>
  );
}

function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const opts = [
    { v: "light", icon: Sun, label: "Light" },
    { v: "dark", icon: Moon, label: "Dark" },
    { v: "system", icon: Monitor, label: "System" },
  ];
  return (
    <div className="flex rounded-lg border border-border bg-bg-subtle p-0.5" role="radiogroup" aria-label="Theme">
      {opts.map((o) => (
        <button
          key={o.v}
          role="radio"
          aria-checked={mounted && theme === o.v}
          aria-label={o.label}
          title={o.label}
          onClick={() => setTheme(o.v)}
          className={cn(
            "grid size-6 place-items-center rounded-md transition",
            mounted && theme === o.v ? "bg-surface text-fg shadow-card" : "text-subtle hover:text-fg",
          )}
        >
          <o.icon className="size-3.5" />
        </button>
      ))}
    </div>
  );
}

function UserMenu() {
  const { me } = useSession();
  const router = useRouter();
  const qc = useQueryClient();
  return (
    <Menu
      align="start"
      className="bottom-full mb-1 w-[236px]"
      trigger={({ toggle }) => (
        <button onClick={toggle} className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left hover:bg-bg-muted">
          <Avatar name={me.user.name} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-medium text-fg">{me.user.name}</span>
            <span className="block truncate text-[11px] text-subtle">{me.user.email}</span>
          </span>
        </button>
      )}
    >
      {(close) => (
        <>
          <MenuItem icon={Settings} href="/settings" onClick={close}>
            Settings
          </MenuItem>
          {me.user.is_platform_admin && (
            <MenuItem icon={Shield} href="/admin" onClick={close}>
              Platform admin
            </MenuItem>
          )}
          <div className="my-1 h-px bg-border" />
          <MenuItem
            icon={LogOut}
            onClick={async () => {
              close();
              await api("/auth/logout", { method: "POST" }).catch(() => null);
              qc.clear();
              router.replace("/login");
            }}
          >
            Sign out
          </MenuItem>
        </>
      )}
    </Menu>
  );
}

function SidebarBody({ onNavigate }: { onNavigate?: () => void }) {
  const { isViewer, canRun, me } = useSession();
  const nav = isViewer ? VIEWER_NAV : AGENCY_NAV;
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center justify-between px-4">
        <Link href={isViewer ? "/portal" : "/dashboard"} className="flex items-center gap-2" onClick={onNavigate}>
          <Logo className="size-6" />
          <span className="font-display text-[17px]">Growth Intelligence</span>
        </Link>
      </div>
      <div className="px-2.5">
        <WorkspaceSwitcher />
      </div>
      {canRun && (
        <div className="px-3 pt-3">
          <Link
            href="/investigations/new"
            onClick={onNavigate}
            className="flex h-8 w-full items-center justify-center gap-1.5 rounded-md bg-fg text-[13px] font-medium text-bg transition hover:bg-fg/88"
          >
            <Radar className="size-3.5" /> New investigation
          </Link>
        </div>
      )}
      <nav className="mt-3 flex-1 space-y-4 overflow-y-auto px-2.5 pb-4">
        {nav.map((group, i) => (
          <div key={i}>
            {group.title && <div className="mb-1 px-2.5 text-[12px] text-subtle">{group.title}</div>}
            <div className="space-y-0.5">
              {group.items.map((it) => (
                <NavLink key={it.href} item={it} onNavigate={onNavigate} />
              ))}
            </div>
          </div>
        ))}
        <div>
          <div className="mb-1 px-2.5 text-[12px] text-subtle">Workspace</div>
          <div className="space-y-0.5">
            <NavLink item={{ href: "/settings", label: "Settings", icon: Settings }} onNavigate={onNavigate} />
            {!isViewer && <NavLink item={{ href: "/settings/team", label: "Team", icon: Users }} onNavigate={onNavigate} />}
            {me.user.is_platform_admin && <NavLink item={{ href: "/admin", label: "Platform admin", icon: Shield }} onNavigate={onNavigate} />}
          </div>
        </div>
      </nav>
      <div className="space-y-2 border-t border-rule p-2.5">
        <div className="flex items-center justify-between px-1">
          <span className="text-[11px] text-subtle">Appearance</span>
          <ThemeToggle />
        </div>
        <UserMenu />
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = React.useState(false);
  React.useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMobileOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]);
  const pathname = usePathname();
  React.useEffect(() => setMobileOpen(false), [pathname]);
  const wide = /^\/investigations\/[^/]+$/.test(pathname) && pathname !== "/investigations/new";
  return (
    <div className="flex min-h-screen bg-bg">
      <aside className="sticky top-0 hidden h-screen w-[248px] shrink-0 bg-bg lg:block">
        <SidebarBody />
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <div className="absolute inset-0 bg-black/30" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-[272px] border-r border-border bg-bg">
            <button className="absolute right-2 top-3 rounded p-1.5 text-subtle" aria-label="Close menu" onClick={() => setMobileOpen(false)}>
              <X className="size-4" />
            </button>
            <SidebarBody onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b border-border bg-bg/90 px-4 backdrop-blur lg:hidden">
          <button aria-label="Open menu" onClick={() => setMobileOpen(true)} className="rounded p-1.5 text-muted hover:bg-bg-muted">
            <MenuIcon className="size-4" />
          </button>
          <Logo className="size-5" />
          <span className="font-display text-[15px]">Growth Intelligence</span>
        </header>
        <main className={cn("flex-1 lg:p-2 lg:pl-0")}>
          <div className="min-h-full bg-surface lg:rounded-xl lg:border lg:border-border lg:shadow-[0_1px_3px_rgb(0_0_0/0.04)]">
            <div className={cn(wide ? "px-4 py-5 lg:px-6" : "mx-auto max-w-[1240px] px-4 py-6 lg:px-8 lg:py-8")}>{children}</div>
          </div>
        </main>
      </div>
    </div>
  );
}
