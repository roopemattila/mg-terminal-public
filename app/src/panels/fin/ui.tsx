// Shared pieces of the company figure panels: body, toolbar, selectors, figures,
// financial statement table and chart helpers.
import type { CSSProperties, ReactNode } from "react";
import type { IDockviewPanelProps } from "dockview-react";

import { ErrorNote, Loading, SourceErrors } from "../common";
import type { Statement } from "@/api/fin";
import { CHART_COLORS } from "@/components/EChart";
import { formatValue, type FormatKind } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";

export type FinPanelProps = IDockviewPanelProps<PanelParams>;

/** A panel setting from parameters (saved with the workspace). */
export function param<T>(params: PanelParams, key: string, fallback: T): T {
  const v = params[key];
  return v === undefined || v === null ? fallback : (v as T);
}

/** A choice parameter: values saved by older versions are mapped, unknown ones fall back. */
export function choice<T extends string>(
  params: PanelParams,
  key: string,
  options: readonly T[],
  fallback: T,
  legacy: Record<string, T> = {},
): T {
  const v = params[key];
  const s = typeof v === "string" ? (legacy[v] ?? v) : undefined;
  return s !== undefined && (options as readonly string[]).includes(s) ? (s as T) : fallback;
}

export function setParam(props: FinPanelProps, patch: Record<string, unknown>) {
  props.api.updateParameters({ ...props.params, ...patch });
}

/**
 * Panel body: an optional toolbar at the top, the content scrolls.
 * The content is a size container (container-type: size), so charts can size
 * themselves by the panel height (cqh unit, see ChartBox).
 */
export function FinBody({ toolbar, children }: { toolbar?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex h-full w-full flex-col bg-bg">
      {toolbar && (
        <div className="flex min-h-9 shrink-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border px-3 py-1.5">
          {toolbar}
        </div>
      )}
      <div className="min-h-0 flex-1 [container-type:size]">
        <div className="h-full overflow-auto p-3">{children}</div>
      </div>
    </div>
  );
}

/** Query: loading, error or content + source errors. */
export function QueryState<T extends { errors?: string[] }>({
  query,
  rows = 4,
  children,
}: {
  query: { data: T | undefined; error: unknown; isPending: boolean };
  rows?: number;
  children: (data: T) => ReactNode;
}) {
  if (query.isPending) return <Loading rows={rows} />;
  if (query.error || !query.data) return <ErrorNote error={query.error} />;
  return (
    <>
      {children(query.data)}
      <SourceErrors errors={query.data.errors} />
    </>
  );
}

export function Segmented<T extends string>({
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
    <div className="flex flex-wrap items-center gap-0.5 rounded-md border border-border bg-surface p-0.5">
      {options.map((o) => (
        <button
          key={o}
          type="button"
          onClick={() => onChange(o)}
          className={cn(
            "whitespace-nowrap rounded px-2 py-0.5 text-[11px] transition",
            o === value
              ? "bg-surface-2 text-accent shadow-[inset_0_0_0_1px_var(--color-border-strong)]"
              : "text-muted hover:text-ink",
          )}
        >
          {label ? label(o) : o}
        </button>
      ))}
    </div>
  );
}

export function ToolLabel({ children }: { children: ReactNode }) {
  return <span className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-faint">{children}</span>;
}

export function Checkbox({ checked, onChange, label, title }: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  title?: string;
}) {
  return (
    <label className="flex cursor-pointer items-center gap-1.5 text-[11.5px] text-muted hover:text-ink" title={title}>
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="h-3.5 w-3.5 accent-[var(--color-accent)]"
      />
      {label}
    </label>
  );
}

export function Stat({ label, value, sub, tone, title }: {
  label: string;
  value: string;
  sub?: string;
  tone?: string;
  title?: string;
}) {
  return (
    <div className="min-w-0 rounded-lg border border-border bg-surface px-3 py-2" title={title}>
      <div className="truncate text-[10px] font-semibold uppercase tracking-[0.1em] text-faint">{label}</div>
      <div className={cn("num mt-0.5 truncate text-[16px] font-medium", tone ?? "text-ink")} title={value}>
        {value}
      </div>
      {sub && <div className="num mt-0.5 truncate text-[10.5px] text-muted">{sub}</div>}
    </div>
  );
}

export function StatGrid({ children, min = 150 }: { children: ReactNode; min?: number }) {
  return (
    <div className="mb-3 grid gap-2" style={{ gridTemplateColumns: `repeat(auto-fill,minmax(${min}px,1fr))` }}>
      {children}
    </div>
  );
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-[11px] leading-relaxed text-faint">{children}</p>;
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-border px-3 py-4 text-center text-[12px] text-muted">
      {children}
    </div>
  );
}

/** Chart box: height as a share of the panel height, lower bound min px. */
export function ChartBox({ children, share = 45, min = 200 }: { children: ReactNode; share?: number; min?: number }) {
  return (
    <div className="w-full" style={{ height: `max(${min}px, ${share}cqh)` }}>
      {children}
    </div>
  );
}

/** A table that scrolls in its own box (height as a share of the panel). */
export function TableBox({ children, share = 55, min = 220 }: { children: ReactNode; share?: number; min?: number }) {
  return <div style={{ height: `max(${min}px, ${share}cqh)` }}>{children}</div>;
}

/** Two side-by-side blocks in a wide panel, stacked in a narrow one. */
export function Split({ children, wide = "3fr 2fr" }: { children: ReactNode; wide?: string }) {
  return (
    <div
      className="grid grid-cols-[minmax(0,1fr)] gap-4 @min-[720px]:[grid-template-columns:var(--split)]"
      style={{ "--split": wide.split(" ").map((f) => `minmax(0,${f})`).join(" ") } as CSSProperties}
    >
      {children}
    </div>
  );
}

/**
 * Like a financial statement: metrics as rows, periods as columns. Each
 * row has its own format (money, percent, multiple), so DataTable does not fit.
 */
export function StatementTable({ table, highlightLast = false }: { table: Statement; highlightLast?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <table className="w-full border-collapse text-[12px]">
        <thead>
          <tr className="bg-surface">
            <th className="sticky left-0 z-10 bg-surface px-2.5 py-1.5 text-left text-[10.5px] font-semibold uppercase tracking-[0.08em] text-faint" />
            {table.columns.map((c, i) => (
              <th
                key={c}
                className={cn(
                  "num whitespace-nowrap px-2.5 py-1.5 text-right text-[11px] font-medium text-muted",
                  highlightLast && i === table.columns.length - 1 && "text-accent",
                )}
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r) => (
            <tr key={r.key} className="border-t border-grid hover:bg-surface/60">
              <td
                className={cn(
                  "sticky left-0 z-10 whitespace-nowrap bg-bg px-2.5 py-1",
                  r.indent ? "pl-5 text-[11.5px] text-muted" : "text-ink",
                )}
              >
                {r.label}
              </td>
              {r.values.map((v, i) => (
                <td
                  key={i}
                  className={cn(
                    "num whitespace-nowrap px-2.5 py-1 text-right",
                    r.indent ? "text-muted" : "text-ink",
                    v !== null && v < 0 && "text-down",
                    highlightLast && i === r.values.length - 1 && "bg-surface/70",
                  )}
                >
                  {formatValue(v, r.format as FormatKind)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// --- Charts -----------------------------------------------------------------------

export const HIGHLIGHT = "#f5a623";
export const SERIES = CHART_COLORS.filter((c) => c !== HIGHLIGHT);
export const MUTED = "#9aa3ae";
export const GRID = "#1c2128";

/** Value axis text: one decimal, typographic minus. */
export const dec = (v: number, d = 1) => v.toFixed(d).replace("-", "−");

export const legend = { top: 0, left: 0, type: "scroll" as const };

/** Tooltip row with a colour dot. */
export function tipRow(marker: string, name: string, value: string): string {
  return `${marker}${name}<span style="float:right;margin-left:16px;font-family:IBM Plex Mono,monospace">${value}</span>`;
}
