"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/format";
import { useSession } from "@/lib/session";
import { PageHeader } from "@/components/ui";

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { isViewer } = useSession();
  const items = [
    { href: "/settings", label: "Profile" },
    ...(isViewer
      ? []
      : [
          { href: "/settings/workspace", label: "Workspace & branding" },
          { href: "/settings/team", label: "Team & clients" },
          { href: "/settings/integrations", label: "Integrations" },
          { href: "/settings/usage", label: "Usage" },
        ]),
  ];
  return (
    <div>
      <PageHeader title="Settings" />
      <div className="grid gap-6 md:grid-cols-[200px_1fr]">
        <nav className="flex gap-1 overflow-x-auto md:flex-col">
          {items.map((i) => (
            <Link
              key={i.href}
              href={i.href}
              className={cn(
                "whitespace-nowrap rounded-lg px-3 py-1.5 text-[13px] font-medium",
                pathname === i.href ? "bg-bg-muted text-fg" : "text-muted hover:bg-bg-subtle hover:text-fg",
              )}
            >
              {i.label}
            </Link>
          ))}
        </nav>
        <div className="min-w-0">{children}</div>
      </div>
    </div>
  );
}
