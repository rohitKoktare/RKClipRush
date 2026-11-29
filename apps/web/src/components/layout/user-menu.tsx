import { LogOutIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { getSupabaseConfig } from "@/lib/env";
import { getCurrentUser } from "@/lib/supabase/server";

/**
 * Reads the session cookie, so it must be rendered inside <Suspense>.
 */
export async function UserMenu() {
  if (!getSupabaseConfig()) {
    return (
      <span className="rounded-md bg-warning/10 px-2 py-1 text-xs font-medium text-warning ring-1 ring-warning/20">
        Demo mode · Supabase not configured
      </span>
    );
  }

  const user = await getCurrentUser();
  if (!user) return null;

  const initial = (user.email ?? "?").charAt(0).toUpperCase();
  return (
    <div className="flex items-center gap-3">
      <div className="hidden text-right sm:block">
        <p className="max-w-48 truncate text-sm font-medium">{user.email}</p>
      </div>
      <div
        aria-hidden
        className="flex size-8 items-center justify-center rounded-full bg-primary/20 text-sm font-semibold text-violet-200 ring-1 ring-primary/30"
      >
        {initial}
      </div>
      <form action="/auth/signout" method="post">
        <Button type="submit" variant="ghost" size="icon-sm" aria-label="Sign out">
          <LogOutIcon />
        </Button>
      </form>
    </div>
  );
}

export function UserMenuSkeleton() {
  return <div className="size-8 animate-pulse rounded-full bg-muted" aria-hidden />;
}
