"use client";

import { Suspense } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "cn";
import { isNavItemActive, MAIN_NAV } from "./nav-config";

type Variant = "sidebar" | "mobile";

const STYLES: Record<Variant, { nav: string; link: string; active: string; idle: string; icon: string }> = {
  sidebar: {
    nav: "flex flex-col gap-0.5",
    link: "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
    active: "bg-sidebar-accent text-sidebar-accent-foreground [&_svg]:text-violet-300",
    idle: "text-sidebar-foreground/70 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground [&_svg]:text-sidebar-foreground/50",
    icon: "size-4 shrink-0",
  },
  mobile: {
    nav: "flex gap-1 overflow-x-auto px-4 pb-3 lg:hidden",
    link: "flex shrink-0 items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium",
    active: "bg-sidebar-accent text-foreground",
    idle: "text-muted-foreground hover:text-foreground",
    icon: "size-3.5",
  },
};

/** Pure markup; `pathname` null renders without an active item. */
function NavLinks({ variant, pathname }: { variant: Variant; pathname: string | null }) {
  const s = STYLES[variant];
  return (
    <nav aria-label="Main" className={s.nav}>
      {MAIN_NAV.map((item) => {
        const active = pathname !== null && isNavItemActive(item.href, pathname);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(s.link, active ? s.active : s.idle)}
          >
            <item.icon className={s.icon} aria-hidden />
            {item.title}
          </Link>
        );
      })}
    </nav>
  );
}

function ActiveNavLinks({ variant }: { variant: Variant }) {
  return <NavLinks variant={variant} pathname={usePathname()} />;
}

/**
 * The pathname is request data on dynamic routes, so with Cache Components the
 * links prerender without an active state and the highlight streams in.
 */
export function AppNav({ variant }: { variant: Variant }) {
  return (
    <Suspense fallback={<NavLinks variant={variant} pathname={null} />}>
      <ActiveNavLinks variant={variant} />
    </Suspense>
  );
}
