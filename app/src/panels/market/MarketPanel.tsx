import { useMemo } from "react";
import type { IDockviewPanelProps } from "dockview-react";
import { RefreshCw } from "lucide-react";

import { useMarket, useRefreshPrices, type MarketCompany, type MarketView } from "@/api/market";
import { DataTable, type Column } from "@/components/DataTable";
import { EChart } from "@/components/EChart";
import { formatMoney, toneClass } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, SectionLabel, SourceErrors, setPanelTicker } from "../common";
import { Note, Stat, StatGrid, Toolbar } from "./shared";
import { changeColor, signedPct } from "./util";

const MOVER_COLUMNS: Column[] = [
  { key: "ticker", label: "Company", width: 72 },
  { key: "name", label: "Name", flex: 2 },
  { key: "day_change", label: "Change", format: "pct", tone: true, width: 84 },
  { key: "market_cap", label: "Market cap", format: "money", width: 108 },
];

const SECTOR_COLUMNS: Column[] = [
  { key: "sector", label: "Sector", flex: 2 },
  { key: "day_change", label: "Change", format: "pct", tone: true, width: 84 },
  { key: "weight", label: "Weight", format: "pct", width: 76 },
  { key: "market_cap", label: "Market cap", format: "money", width: 108 },
  { key: "advancers", label: "Up", format: "int", width: 68 },
  { key: "decliners", label: "Down", format: "int", width: 68 },
  { key: "best", label: "Best", width: 72 },
  { key: "worst", label: "Worst", width: 76 },
];

function treemapOption(data: MarketView) {
  return {
    tooltip: {
      formatter: (p: { data?: { ticker?: string; fullName?: string; change?: number; value?: number }; name: string }) => {
        const d = p.data ?? {};
        const title = d.ticker ? `<b>${d.ticker}</b> ${d.fullName ?? ""}` : `<b>${p.name}</b>`;
        return `${title}<br/>${signedPct(d.change, 2)} · ${formatMoney(d.value)}`;
      },
    },
    series: [
      {
        type: "treemap",
        roam: false,
        nodeClick: false,
        breadcrumb: { show: false },
        width: "100%",
        height: "100%",
        top: 0,
        left: 0,
        squareRatio: 0.6,
        label: {
          show: true,
          color: "#e4e7eb",
          fontSize: 11,
          lineHeight: 13,
          overflow: "truncate",
          formatter: (p: { name: string; data?: { change?: number } }) => `${p.name}\n${signedPct(p.data?.change)}`,
        },
        upperLabel: { show: true, height: 18, color: "#c4cad6", fontSize: 10.5, fontWeight: 600 },
        levels: [
          { itemStyle: { borderColor: "#0a0c0f", borderWidth: 0, gapWidth: 2 }, upperLabel: { show: false } },
          { itemStyle: { borderColor: "#0a0c0f", borderWidth: 2, gapWidth: 1 } },
          { itemStyle: { borderColor: "#0a0c0f", borderWidth: 1, gapWidth: 0 } },
        ],
        data: data.treemap.map((s) => ({
          name: s.name,
          value: s.value,
          change: s.change,
          itemStyle: { color: "#0f1216" },
          children: s.children.map((c) => ({
            name: c.ticker,
            ticker: c.ticker,
            fullName: c.name,
            value: c.value,
            change: c.change,
            itemStyle: { color: changeColor(c.change) },
          })),
        })),
      },
    ],
  };
}

/** S&P 500 heat map: size = market cap, colour = day change. A click switches the company. */
export function MarketPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const { data, error, isPending } = useMarket();
  const { refresh, busy } = useRefreshPrices();
  const option = useMemo(() => (data?.available ? treemapOption(data) : null), [data]);
  const open = (row: MarketCompany) => setPanelTicker(params, api, row.ticker);

  return (
    <div className="flex h-full w-full flex-col bg-bg">
      <Toolbar>
        <span className="truncate text-[11px] text-faint">{data?.prices.text ?? "Prices from the disk cache"}</span>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={busy}
          className="flex items-center gap-1.5 rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] text-muted transition hover:text-ink disabled:opacity-50"
        >
          <RefreshCw size={12} className={cn(busy && "animate-spin")} />
          {busy ? "Fetching..." : "Refresh prices"}
        </button>
      </Toolbar>
      <div className="min-h-0 flex-1 overflow-auto">
        {isPending ? (
          <div className="p-3">
            <Loading rows={5} />
          </div>
        ) : error ? (
          <div className="p-3">
            <ErrorNote error={error} />
          </div>
        ) : !data.available || !data.summary ? (
          <p className="p-3 text-[12px] text-faint">
            Market data has not been built. Run: python scripts/build_market_data.py
          </p>
        ) : (
          <div className="flex min-h-full flex-col gap-3 p-3">
            <StatGrid>
              <Stat
                label="S&P 500 (weighted)"
                value={signedPct(data.summary.index_change, 2)}
                tone={toneClass(data.summary.index_change)}
              />
              <Stat label="Advancers / decliners" value={`${data.summary.advancers} / ${data.summary.decliners}`} />
              <Stat label="Total market cap" value={formatMoney(data.summary.total_market_cap)} />
            </StatGrid>
            {/* The chart is absolutely positioned: a flex child's percentage height became 0 px (empty map). */}
            <div className="relative min-h-[300px] flex-1 overflow-hidden rounded-md border border-border">
              {option && (
                <EChart
                  className="absolute inset-0"
                  option={option}
                  onClick={(p) => {
                    const ticker = (p.data as { ticker?: string } | undefined)?.ticker;
                    if (ticker) setPanelTicker(params, api, ticker);
                  }}
                />
              )}
            </div>
            <section>
              <SectionLabel>Sectors</SectionLabel>
              <DataTable rows={data.sectors} columns={SECTOR_COLUMNS} autoHeightLimit={20} />
            </section>
            <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(300px,1fr))" }}>
              <section className="min-w-0">
                <SectionLabel>Top gainers</SectionLabel>
                <DataTable rows={data.gainers} columns={MOVER_COLUMNS} onRowClick={open} autoHeightLimit={20} />
              </section>
              <section className="min-w-0">
                <SectionLabel>Top losers</SectionLabel>
                <DataTable rows={data.losers} columns={MOVER_COLUMNS} onRowClick={open} autoHeightLimit={20} />
              </section>
            </div>
            <Note>
              Latest close vs previous. Sector GICS. Market cap = price x share count (Yahoo, missing ones from the SEC
              cover page).
              {data.missing_shares > 0 && ` ${data.missing_shares} companies lack a share count (not on the map).`} Sources
              Yahoo Finance ja SEC.
            </Note>
            <SourceErrors errors={data.errors} />
          </div>
        )}
      </div>
    </div>
  );
}
