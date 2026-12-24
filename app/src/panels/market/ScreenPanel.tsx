import { useEffect, useMemo, useState } from "react";
import type { IDockviewPanelProps } from "dockview-react";

import { useScreen, type ScreenParams, type ScreenRow } from "@/api/market";
import { DataTable, type Column } from "@/components/DataTable";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, SourceErrors, setPanelTicker } from "../common";
import { Note } from "./shared";
import { parseFilter } from "./util";

const COLUMNS: Column[] = [
  { key: "ticker", label: "Company", width: 72, pinned: "left" },
  { key: "name", label: "Name", flex: 2 },
  { key: "sector", label: "Sector", flex: 1.4 },
  { key: "market_cap", label: "Market cap", format: "money", width: 110 },
  { key: "pe", label: "P/E", format: "multiple", width: 76 },
  { key: "ev_sales", label: "EV/LV", format: "multiple", width: 80 },
  { key: "fcf_yield", label: "FCF yield", format: "pct", width: 92 },
  { key: "revenue_growth", label: "Growth", format: "pct", tone: true, width: 82 },
  { key: "operating_margin", label: "Op. margin", format: "pct", width: 104 },
  { key: "day_change", label: "Day", format: "pct", tone: true, width: 76 },
];

// Fields and labels come from the backend (SCREEN_FIELDS); these are shown before the first response.
// Labels before the API responds (the same as analyze/screen.py SCREEN_FIELDS).
const FIELD_LABELS: Record<string, string> = {
  market_cap: "Market cap at least ($B)",
  revenue_growth: "Revenue growth at least (%)",
  operating_margin: "Operating margin at least (%)",
  pe: "P/E at most",
  ev_sales: "EV/sales at most",
  fcf_yield: "FCF yield at least (%)",
};
const FIELD_KEYS = Object.keys(FIELD_LABELS);

type Filters = Record<string, string>;

function FilterInput({
  label,
  value,
  onCommit,
}: {
  label: string;
  value: string;
  onCommit: (v: string) => void;
}) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return (
    <label className="flex min-w-0 flex-col gap-1">
      <span className="truncate text-[10px] font-semibold uppercase tracking-[0.06em] text-faint" title={label}>
        {label}
      </span>
      <input
        inputMode="decimal"
        value={text}
        placeholder="–"
        onChange={(e) => setText(e.target.value)}
        onBlur={() => text !== value && onCommit(text)}
        onKeyDown={(e) => e.key === "Enter" && onCommit(text)}
        className={cn(
          "num h-7 w-full rounded-md border bg-surface px-2 text-[12px] text-ink outline-none transition focus:border-accent",
          parseFilter(text) === undefined && text.trim() ? "border-down" : "border-border",
        )}
      />
    </label>
  );
}

/** Screening: filters are saved in the panel parameters, a row click switches the company. */
export function ScreenPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const filters = (params.filters as Filters | undefined) ?? {};
  const sectors = (params.sectors as string[] | undefined) ?? [];
  const sp500 = (params.sp500 as boolean | undefined) ?? true;

  const query = useMemo<ScreenParams>(() => {
    const out: ScreenParams = { sp500_only: sp500 ? "true" : "false" };
    if (sectors.length) out.sectors = sectors.join(",");
    for (const key of FIELD_KEYS) out[key] = parseFilter(filters[key] ?? "");
    return out;
  }, [filters, sectors, sp500]);
  const { data, error, isPending, isFetching } = useScreen(query);

  const update = (patch: Record<string, unknown>) => api.updateParameters({ ...params, ...patch });
  const toggleSector = (s: string) =>
    update({ sectors: sectors.includes(s) ? sectors.filter((x) => x !== s) : [...sectors, s] });
  const active = Object.values(filters).some((v) => parseFilter(v) !== undefined) || sectors.length > 0;

  const fields = data?.fields ?? FIELD_KEYS.map((key) => ({ key, label: FIELD_LABELS[key], direction: "min", unit: "" }));
  const sectorOptions = data?.sectors ?? [];

  return (
    <div className="flex h-full w-full flex-col bg-bg">
      <div className="shrink-0 space-y-2 border-b border-border p-3">
        <div className="grid gap-2" style={{ gridTemplateColumns: "repeat(auto-fill,minmax(130px,1fr))" }}>
          {fields.map((f) => (
            <FilterInput
              key={f.key}
              label={f.label}
              value={filters[f.key] ?? ""}
              onCommit={(v) => update({ filters: { ...filters, [f.key]: v } })}
            />
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <label className="mr-2 flex cursor-pointer items-center gap-1.5 text-[11px] text-muted">
            <input
              type="checkbox"
              checked={sp500}
              onChange={(e) => update({ sp500: e.target.checked, sectors: [] })}
              className="accent-[var(--color-accent)]"
            />
            S&P 500 only
          </label>
          {sectorOptions.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => toggleSector(s)}
              className={cn(
                "rounded-full border px-2 py-0.5 text-[10.5px] transition",
                sectors.includes(s)
                  ? "border-accent bg-accent/10 text-accent"
                  : "border-border text-muted hover:text-ink",
              )}
            >
              {s}
            </button>
          ))}
          {active && (
            <button
              type="button"
              onClick={() => update({ filters: {}, sectors: [] })}
              className="ml-auto text-[10.5px] text-link hover:underline"
            >
              Clear conditions
            </button>
          )}
        </div>
        <div className="num text-[11px] text-faint">
          {data ? `${data.count} companies match (${data.total} in total)` : ""}
          {isFetching && !isPending ? " · fetching..." : ""}
        </div>
      </div>
      <div className="min-h-[160px] flex-1">
        {isPending ? (
          <div className="p-3">
            <Loading rows={6} />
          </div>
        ) : error ? (
          <div className="p-3">
            <ErrorNote error={error} />
          </div>
        ) : !data.available ? (
          <p className="p-3 text-[12px] text-faint">
            Market data has not been built. Run: python scripts/build_market_data.py
          </p>
        ) : (
          <DataTable<ScreenRow>
            rows={data.rows}
            columns={COLUMNS}
            onRowClick={(row) => setPanelTicker(params, api, row.ticker)}
          />
        )}
      </div>
      <div className="shrink-0 px-3 pb-2">
        <Note>
          Empty field = no condition. Valuation from trailing 12-month figures (TTM), growth and margins from the latest
          fiscal year. A missing figure fails the condition. Sources: SEC XBRL and Yahoo Finance.
        </Note>
        <SourceErrors errors={data?.errors} />
      </div>
    </div>
  );
}
