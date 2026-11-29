import Link from "next/link";
import { cn } from "cn";

const TABS = [
  { key: "overview", label: "Overview", path: "" },
  { key: "highlights", label: "Highlights", path: "/highlights" },
] as const;

export type ProjectTab = (typeof TABS)[number]["key"];

export function ProjectNav({ projectId, active }: { projectId: string; active: ProjectTab }) {
  return (
    <nav aria-label="Project sections" className="mb-6 flex gap-1 border-b border-border">
      {TABS.map((tab) => (
        <Link
          key={tab.key}
          href={`/projects/${projectId}${tab.path}`}
          aria-current={tab.key === active ? "page" : undefined}
          className={cn(
            "-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors",
            tab.key === active
              ? "border-primary text-foreground"
              : "border-transparent text-muted-foreground hover:text-foreground",
          )}
        >
          {tab.label}
        </Link>
      ))}
    </nav>
  );
}
