import { FlaskConicalIcon } from "lucide-react";
import type { ReactNode } from "react";

/** Shown on every screen that renders data from src/lib/mock. */
export function MockDataBanner({ children }: { children?: ReactNode }) {
  return (
    <div
      role="note"
      className="mb-6 flex items-start gap-3 rounded-lg border border-dashed border-warning/30 bg-warning/5 px-4 py-3 text-sm"
    >
      <FlaskConicalIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <div className="text-muted-foreground">
        <span className="font-medium text-warning">Sample data.</span>{" "}
        {children ?? "This screen shows mock data for UI development. It is not connected to YouTube, Supabase, or the worker yet."}
      </div>
    </div>
  );
}
