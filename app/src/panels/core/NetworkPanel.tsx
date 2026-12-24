import type { IDockviewPanelProps } from "dockview-react";

import { useNetwork } from "@/api/hooks";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, usePanelTicker } from "../common";

/**
 * The supply chain network. The backend returns the same vis.js page as the
 * old Streamlit version (sector layout, roles, click panel), so the picture
 * stays the same. A frame without the same origin: the page cannot reach the app.
 */
export function NetworkPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const radius = (params.radius as number | undefined) ?? 1;
  const { data, error, isPending, isFetching } = useNetwork(ticker, radius);

  const setRadius = (r: number) => api.updateParameters({ ...params, radius: r });

  return (
    <div className="flex h-full w-full flex-col bg-bg">
      <div className="flex h-9 shrink-0 items-center justify-between gap-3 border-b border-border px-3">
        <div className="flex items-center gap-1 rounded-md border border-border bg-surface p-0.5">
          {[1, 2].map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => setRadius(r)}
              className={cn(
                "num rounded px-2 py-0.5 text-[11px] transition",
                r === radius ? "bg-surface-2 text-accent shadow-[inset_0_0_0_1px_var(--color-border-strong)]" : "text-muted hover:text-ink",
              )}
            >
              {r} step{r > 1 ? "s" : ""}
            </button>
          ))}
        </div>
        <div className="num text-[11px] text-faint">
          {data ? `${data.nodes} companies · ${data.direct} direct` : ""}
          {isFetching && !isPending ? " · updating..." : ""}
        </div>
      </div>
      <div className="min-h-0 flex-1">
        {isPending ? (
          <div className="p-3">
            <Loading rows={3} />
          </div>
        ) : error ? (
          <div className="p-3">
            <ErrorNote error={error} />
          </div>
        ) : data.html === null ? (
          <p className="p-3 text-[12px] text-faint">The company has no relationships with these filters.</p>
        ) : (
          <iframe
            title={`Supply chain ${ticker}`}
            srcDoc={data.html}
            sandbox="allow-scripts"
            className="block h-full w-full border-0 bg-bg"
          />
        )}
      </div>
    </div>
  );
}
