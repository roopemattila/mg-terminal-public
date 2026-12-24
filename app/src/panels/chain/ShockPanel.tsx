import type { IDockviewPanelProps } from "dockview-react";

import { useShock, type ShockImpact } from "@/api/chain";
import { DataTable, type Column } from "@/components/DataTable";
import { formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, SectionLabel, setPanelTicker, usePanelTicker } from "../common";
import { Empty, Note, Stat, Stats } from "./ui";

const COLUMNS: Column[] = [
  { key: "label", label: "Company", flex: 2 },
  { key: "direction_label", label: "Direction", width: 150 },
  { key: "step", label: "Step", format: "int", width: 70 },
  { key: "loss", label: "Revenue loss", format: "pct", width: 120 },
  { key: "dollars", label: "≈ in dollars", format: "money", width: 110 },
  { key: "via_label", label: "Via", flex: 1 },
  { key: "evidence", label: "Evidence", flex: 3 },
];

/**
 * Disruption simulation (formerly ui/views/shock.py): who suffers if the company or its direct
 * counterparty stops. The stopping company and the steps are in the panel parameters;
 * the origin is tied to the company (originFor), so switching the company restores the default.
 */
export function ShockPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const depth = params.depth === 1 ? 1 : 2;
  const origin = params.originFor === ticker && typeof params.origin === "string" ? params.origin : undefined;
  const { data, error, isPending, isFetching } = useShock(ticker, origin, depth);

  const set = (patch: Record<string, unknown>) => api.updateParameters({ ...params, ...patch });
  const rows = (data?.impacts ?? []).map((i) => ({
    ...i,
    direction_label: i.direction === "upstream" ? "upstream (supplier)" : "downstream (customer)",
  }));

  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={5} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : (
        <div className="flex h-full min-h-[320px] flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex min-w-0 items-center gap-1.5 text-[11px] text-muted">
              Stopping company
              <select
                value={data.origin}
                onChange={(e) => set({ origin: e.target.value, originFor: ticker })}
                className="max-w-[260px] min-w-0 truncate rounded border border-border bg-surface px-1.5 py-0.5 text-[11.5px] text-ink outline-none"
              >
                {data.options.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex items-center gap-0.5 rounded-md border border-border bg-surface p-0.5">
              {[1, 2].map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => set({ depth: d })}
                  className={cn(
                    "num rounded px-2 py-0.5 text-[11px]",
                    d === depth ? "bg-surface-2 text-accent shadow-[inset_0_0_0_1px_var(--color-border-strong)]" : "text-muted hover:text-ink",
                  )}
                >
                  {d} step{d > 1 ? "s" : ""}
                </button>
              ))}
            </div>
            {isFetching && <span className="text-[11px] text-faint">updating...</span>}
          </div>
          {data.impacts.length === 0 ? (
            <Empty>The company has no supplier or customer relationships in the network.</Empty>
          ) : (
            <>
              <Stats>
                <Stat label="Companies in the chain" value={data.summary.count} />
                <Stat label="Impact quantifiable" value={data.summary.quantified} />
                <Stat label="Estimated revenue loss" value={data.summary.lost ? `$${formatMoney(data.summary.lost)}` : "–"} />
              </Stats>
              <SectionLabel>Upstream = suppliers lose a customer · downstream = customers lose a supplier</SectionLabel>
              <div className="min-h-[200px] flex-1">
                <DataTable<ShockImpact & { direction_label: string }>
                  rows={rows}
                  columns={COLUMNS}
                  onRowClick={(r) => r.ticker && setPanelTicker(params, api, r.ticker)}
                />
              </div>
              <Note>
                The loss is based on customer shares disclosed in filings and verified from the text; at the second
                step the shares are multiplied together. A company without a disclosed share is in the chain without a figure, so
                the estimate is a lower bound. Revenue from SEC XBRL. Click a listed company to open it.
              </Note>
            </>
          )}
        </div>
      )}
    </PanelBody>
  );
}
