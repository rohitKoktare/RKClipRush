import {
  CaptionsIcon,
  FilmIcon,
  FolderKanbanIcon,
  LayoutDashboardIcon,
  SettingsIcon,
  UploadIcon,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  title: string;
  href: string;
  icon: LucideIcon;
}

export const MAIN_NAV: readonly NavItem[] = [
  { title: "Dashboard", href: "/", icon: LayoutDashboardIcon },
  { title: "Projects", href: "/projects", icon: FolderKanbanIcon },
  { title: "Import Video", href: "/import", icon: UploadIcon },
  { title: "Generated Clips", href: "/clips", icon: FilmIcon },
  { title: "Caption Templates", href: "/caption-templates", icon: CaptionsIcon },
  { title: "Settings", href: "/settings", icon: SettingsIcon },
];

export function isNavItemActive(href: string, pathname: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}
