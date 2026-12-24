import { useState } from "react";
import type { IDockviewPanelProps } from "dockview-react";

import { useConcentration, useCritical, type ConcRow, type CriticalRow } from "@/api/chain";
import { DataTable, type Column } from "@/components/DataTable";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, setPanelTicker } from "../common";
import { Empty, Note, Stat, Stats } from "./ui";

const CRIT_COLUMNS: Column[] = [
  { key: "label", label: "Supplier", flex: 2, pinned: "left" },
  { key: "country", label: "Maa", width: 110 },
  { key: "self_reported", label: "Self-reported", format: "int", width: 130 },
  { key: "count", label: "Dependents", format: "int", width: 110 },
  { key: "dependents", label: "Supplier to", flex: 3 },
];

/** Opens the disruption simulation in a new panel: origin = supplier, company = the first dependent. */
async function openShock(row: CriticalRow) {
  if (!row.first_dependent) return;
  // Dynamic import: workspace/actions -> panelTypes -> registry -> this file (circular dependency).
  const { addPanel } = await import("@/workspace/actions");
  addPanel("shock", { link: null, ticker: row.first_dependent, origin: row.id, originFor: row.first_dependent });
}

/** Critical suppliers (formerly ui/views/crit.py). */
export function CritPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const { data, error, isPending } = useCritical();
  const [picked, setPicked] = useState<CriticalRow | null>(null);
  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={6} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : data.rows.length === 0 ? (
        <Empty>No suppliers on which at least two companies depend.</Empty>
      ) : (
        <div className="flex h-full min-h-[320px] flex-col gap-2">
          <p className="text-[11.5px] text-muted">
            Suppliers on which as many listed companies as possible depend: single points of failure in the chain.
            Select a row.
          </p>
          {picked && (
            <div className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-surface px-2.5 py-1.5 text-[11.5px]">
              <span className="font-semibold text-ink">{picked.label}</span>
              {picked.ticker && (
                <button
                  type="button"
                  onClick={() => setPanelTicker(params, api, picked.ticker!)}
                  className="rounded border border-accent/40 bg-accent/10 px-1.5 py-px text-[10.5px] text-accent hover:bg-accent/20"
                >
                  Open {picked.ticker}
                </button>
              )}
              {picked.first_dependent && (
                <button
                  type="button"
                  onClick={() => void openShock(picked)}
                  className="rounded border border-border-strong bg-surface-2 px-1.5 py-px text-[10.5px] text-ink hover:text-accent"
                >
                  Disruption simulation ({picked.first_dependent})
                </button>
              )}
            </div>
          )}
          <div className="min-h-[220px] flex-1">
            <DataTable<CriticalRow> rows={data.rows} columns={CRIT_COLUMNS} onRowClick={setPicked} />
          </div>
          <Note>
            Includes suppliers that at least two companies have named as their supplier themselves ({data.total});
            &quot;Dependents&quot; also includes those from the supplier&apos;s own customer list. Confidence at least 0.3.
          </Note>
        </div>
      )}
    </PanelBody>
  );
}

const CONC_COLUMNS: Column[] = [
  { key: "ticker", label: "Company", width: 80, pinned: "left" },
  { key: "name", label: "Name", flex: 2 },
  { key: "sector", label: "Sector", flex: 1 },
  { key: "pct_share", label: "Largest customer", format: "pct", width: 120 },
  { key: "who", label: "Description", flex: 1 },
  { key: "group", label: "Group", flex: 1 },
  { key: "evidence", label: "Sentence", flex: 3 },
];

/** Customer dependence (formerly ui/views/conc.py). */
export function ConcPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const { data, error, isPending } = useConcentration();
  const rows = (data?.rows ?? []).map((r) => ({ ...r, pct_share: r.pct === null ? null : r.pct / 100 }));
  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={6} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : !data.summary ? (
        <Empty>{data.note ?? "Customer shares have not been extracted."}</Empty>
      ) : (
        <div className="flex h-full min-h-[320px] flex-col gap-3">
          <Stats>
            <Stat label="Single large customer" value={data.summary.single} />
            <Stat label="Over 20% from one" value={data.summary.over_20} />
            <Stat label="No customers over 10%" value={data.summary.none_over_10} />
          </Stats>
          <div className="min-h-[220px] flex-1">
            <DataTable<ConcRow & { pct_share: number | null }>
              rows={rows}
              columns={CONC_COLUMNS}
              onRowClick={(r) => setPanelTicker(params, api, r.ticker)}
            />
          </div>
          <Note>
            Extracted from 10-K sentences such as &quot;one customer accounted for 24% of net revenue&quot;: most companies
            do not name the customer, but they state the share. Only each company&apos;s latest fiscal year. Click a row to open
            the company.
          </Note>
        </div>
      )}
    </PanelBody>
  );
}
