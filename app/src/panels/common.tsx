import type { ReactNode } from "react";
import type { DockviewPanelApi } from "dockview-react";
import { AlertTriangle } from "lucide-react";

import { ApiError } from "@/api/client";
import { links, resolveTicker, useLinks, type PanelParams } from "@/workspace/links";

export function usePanelTicker(params: PanelParams): string {
  return resolveTicker(params, useLinks());
}

/**
 * Switch the panel's company (e.g. a click on the market map or in a table).
 * In a linked panel the whole group switches company, so company panels
 * of the same colour follow the click.
 */
export function setPanelTicker(params: PanelParams, api: DockviewPanelApi, ticker: string) {
  if (params.link) links.setGroup(params.link, ticker);
  else api.updateParameters({ ...params, ticker });
}

/** Panel content: a scrollable area with even padding. */
export function PanelBody({ children, pad = true }: { children: ReactNode; pad?: boolean }) {
  return <div className={`h-full w-full overflow-auto bg-bg ${pad ? "p-3" : ""}`}>{children}</div>;
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-9 animate-pulse rounded-md bg-surface" style={{ opacity: 1 - i * 0.15 }} />
      ))}
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  const text =
    error instanceof ApiError
      ? error.status === 404
        ? "Company not found."
        : `The backend responded with error ${error.status}: ${error.message}`
      : "Could not connect to the backend.";
  return (
    <div className="flex items-center gap-2 rounded-md border border-border bg-surface px-3 py-2 text-[12px] text-muted">
      <AlertTriangle size={14} className="text-accent" />
      {text}
    </div>
  );
}

export function SourceErrors({ errors }: { errors?: string[] }) {
  if (!errors?.length) return null;
  return <p className="mt-3 text-[11px] text-faint">{errors.join(" · ")}</p>;
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return (
    <div className="mb-2.5 text-[11.5px] font-semibold uppercase tracking-[0.08em] text-muted">{children}</div>
  );
}
