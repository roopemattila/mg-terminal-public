// Shared pieces of the market panels: toolbar, choice buttons, figures.
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function Toolbar({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-9 shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-border px-3 py-1">
      {children}
    </div>
  );
}

export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  label,
}: {
  options: readonly T[];
  value: T;
  onChange: (v: T) => void;
  label?: (v: T) => string;
}) {
  return (
    <div className="flex items-center gap-1 rounded-md border border-border bg-surface p-0.5">
      {options.map((o) => (
        <button
          key={String(o)}
          type="button"
          onClick={() => onChange(o)}
          className={cn(
            "num rounded px-2 py-0.5 text-[11px] transition",
            o === value ? "bg-surface-2 text-accent shadow-[inset_0_0_0_1px_var(--color-border-strong)]" : "text-muted hover:text-ink",
          )}
        >
          {label ? label(o) : String(o)}
        </button>
      ))}
    </div>
  );
}

export function Stat({ label, value, tone, sub }: { label: string; value: string; tone?: string; sub?: string }) {
  return (
    <div className="min-w-0 rounded-lg border border-border bg-surface px-3 py-2">
      <div className="truncate text-[10px] font-semibold uppercase tracking-[0.1em] text-faint">{label}</div>
      <div className={cn("num mt-0.5 truncate text-[16px] font-medium", tone ?? "text-ink")} title={value}>
        {value}
      </div>
      {sub && <div className="num mt-0.5 truncate text-[10.5px] text-muted">{sub}</div>}
    </div>
  );
}

export function StatGrid({ children, min = 140 }: { children: ReactNode; min?: number }) {
  return (
    <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(auto-fill,minmax(${min}px,1fr))` }}>
      {children}
    </div>
  );
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="mt-3 text-[11px] leading-relaxed text-faint">{children}</p>;
}
