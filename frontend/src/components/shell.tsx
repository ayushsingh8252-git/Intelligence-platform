"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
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
  TrendingUp,
  X,
  Search,
} from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { useSession } from "@/lib/session";
import { Avatar, EASE, Menu, MenuItem, PageTransition, SPRING } from "@/components/ui";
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
      { href: "/rankings", label: "Rank tracker", icon: TrendingUp },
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

function NavLink({ item, onNavigate, layoutKey }: { item: NavItem; onNavigate?: () => void; layoutKey: string }) {
  const pathname = usePathname();
  const active = (item.match ?? [item.href]).some((m) => pathname === m || pathname.startsWith(m + "/"));
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cn(
        "group relative flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] transition-colors duration-150",
        active ? "font-medium text-fg" : "text-muted hover:bg-bg-subtle hover:text-fg",
      )}
    >
      {active && <motion.span layoutId={`nav-active-${layoutKey}`} className="absolute inset-0 rounded-md bg-bg-muted" transition={SPRING} />}
      <Icon
        className={cn(
          "relative size-4 transition-[color,transform] duration-200 ease-[var(--ease)] group-hover:translate-x-px",
          active ? "text-fg" : "text-subtle group-hover:text-muted",
        )}
      />
      <span className="relative">{item.label}</span>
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
          className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition-colors duration-150 hover:bg-bg-subtle"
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
  // no "System" option: the app is white unless someone picks Dark here
  const opts = [
    { v: "light", icon: Sun, label: "Light" },
    { v: "dark", icon: Moon, label: "Dark" },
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
            "relative grid size-6 place-items-center rounded-md transition-colors",
            mounted && theme === o.v ? "text-fg" : "text-subtle hover:text-fg",
          )}
        >
          {mounted && theme === o.v && (
            <motion.span layoutId="theme-pill" className="absolute inset-0 rounded-md bg-surface shadow-[0_1px_2px_rgb(0_0_0/0.08)] ring-1 ring-border" transition={SPRING} />
          )}
          <o.icon className="relative size-3.5" />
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
        <button onClick={toggle} className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition-colors duration-150 hover:bg-bg-subtle">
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

function SidebarBody({ onNavigate, layoutKey }: { onNavigate?: () => void; layoutKey: string }) {
  const { isViewer, canRun } = useSession();
  const nav = isViewer ? VIEWER_NAV : AGENCY_NAV;
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center justify-between px-4">
        <Link href={isViewer ? "/portal" : "/dashboard"} className="press flex items-center gap-2" onClick={onNavigate}>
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
            className="press group flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-fg text-[13px] font-medium text-bg shadow-[0_1px_2px_rgb(0_0_0/0.12)] hover:bg-fg/85"
          >
            <Radar className="size-3.5 transition-transform duration-500 ease-[var(--ease)] group-hover:rotate-90" /> New investigation
          </Link>
        </div>
      )}
      <nav className="mt-4 flex-1 space-y-5 overflow-y-auto px-2.5 pb-4" aria-label="Main">
        {nav.map((group, i) => (
          <div key={i}>
            {group.title && <div className="mb-1 px-2.5 text-[11.5px] font-medium text-subtle">{group.title}</div>}
            <div className="space-y-px">
              {group.items.map((it) => (
                <NavLink key={it.href} item={it} onNavigate={onNavigate} layoutKey={layoutKey} />
              ))}
            </div>
          </div>
        ))}
      </nav>
      <div className="space-y-1 border-t border-border p-2.5">
        <NavLink item={{ href: "/settings", label: "Settings", icon: Settings }} onNavigate={onNavigate} layoutKey={layoutKey} />
        <div className="flex items-center justify-between px-2.5 py-1">
          <span className="text-[11.5px] text-subtle">Appearance</span>
          <ThemeToggle />
        </div>
        <UserMenu />
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const closeRef = React.useRef<HTMLButtonElement>(null);
  React.useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMobileOpen(false);
    window.addEventListener("keydown", onKey);
    closeRef.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [mobileOpen]);
  const pathname = usePathname();
  React.useEffect(() => setMobileOpen(false), [pathname]);
  const wide = /^\/investigations\/[^/]+$/.test(pathname) && pathname !== "/investigations/new";
  return (
    <div className="flex min-h-screen bg-bg">
      <aside className="sticky top-0 hidden h-screen w-[248px] shrink-0 border-r border-border bg-bg lg:block">
        <SidebarBody layoutKey="desktop" />
      </aside>
      <AnimatePresence>
        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
            <motion.div
              className="absolute inset-0 bg-black/25 backdrop-blur-[2px]"
              onClick={() => setMobileOpen(false)}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
            />
            <motion.aside
              className="absolute inset-y-0 left-0 w-[280px] max-w-[85vw] border-r border-border bg-bg shadow-pop"
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%", transition: { duration: 0.2, ease: EASE } }}
              transition={{ duration: 0.38, ease: EASE }}
            >
              <button
                ref={closeRef}
                className="press absolute right-2 top-3 z-10 rounded-md p-1.5 text-subtle hover:bg-bg-subtle hover:text-fg"
                aria-label="Close menu"
                onClick={() => setMobileOpen(false)}
              >
                <X className="size-4" />
              </button>
              <SidebarBody onNavigate={() => setMobileOpen(false)} layoutKey="mobile" />
            </motion.aside>
          </div>
        )}
      </AnimatePresence>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b border-border bg-bg/85 px-4 backdrop-blur-md lg:hidden">
          <button aria-label="Open menu" onClick={() => setMobileOpen(true)} className="press -ml-1.5 rounded-md p-1.5 text-muted hover:bg-bg-subtle">
            <MenuIcon className="size-4" />
          </button>
          <Link href="/dashboard" className="flex items-center gap-2">
            <Logo className="size-5" />
            <span className="font-display text-[15px]">Growth Intelligence</span>
          </Link>
        </header>
        <main className="min-w-0 flex-1">
          <PageTransition
            routeKey={pathname}
            className={cn(wide ? "px-4 py-5 lg:px-6" : "mx-auto max-w-[1240px] px-4 py-6 sm:px-6 lg:px-10 lg:py-9")}
          >
            {children}
          </PageTransition>
        </main>
      </div>
    </div>
  );
}
