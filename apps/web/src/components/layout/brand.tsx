import Link from "next/link";
import { ZapIcon } from "lucide-react";

export function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2.5 font-semibold tracking-tight">
      <span className="flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-violet-500 to-fuchsia-600 shadow-lg shadow-violet-900/40">
        <ZapIcon className="size-4 text-white" aria-hidden />
      </span>
      <span>
        ClipRush <span className="text-violet-300">AI</span>
      </span>
    </Link>
  );
}
