// Small shared parts of the supply chain panels (metric tiles, legends).
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: string }) {
  return (
    <div className="flex min-w-0 flex-col rounded-lg border border-border bg-surface px-3 py-2">
      <div className="truncate text-[10px] font-semibold uppercase tracking-[0.1em] text-faint" title={label}>
        {label}
      </div>
      <div className={cn("num mt-0.5 truncate text-[16px] font-medium text-ink", tone)}>{value}</div>
      {sub && <div className="mt-0.5 truncate text-[10.5px] text-muted">{sub}</div>}
    </div>
  );
}

export function Stats({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-[repeat(auto-fill,minmax(140px,1fr))] gap-2">{children}</div>;
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-[11px] leading-snug text-faint">{children}</p>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-[12px] text-faint">{children}</p>;
}
