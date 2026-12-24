// RV: relative valuation against the network's competitors (formerly ui/views/rv.py). Settings
// (minimum mentions, same industry) as panel parameters.
import { useMemo } from "react";

import { setPanelTicker, usePanelTicker } from "../common";
import {
  ChartBox,
  Checkbox,
  Empty,
  FinBody,
  HIGHLIGHT,
  Note,
  QueryState,
  ToolLabel,
  dec,
  param,
  setParam,
  type FinPanelProps,
} from "./ui";
import { useRv, type ValRow } from "@/api/fin";
import { DataTable, type Column } from "@/components/DataTable";
import { EChart } from "@/components/EChart";
import { formatMoney, formatMultiple, formatPct } from "@/lib/format";

const COLUMNS: Column[] = [
  { key: "ticker", label: "Company", width: 92, pinned: "left" },
  { key: "name", label: "Name", flex: 2 },
  { key: "market_cap", label: "Market cap", format: "money" },
  { key: "pe", label: "P/E", format: "multiple" },
  { key: "ev_sales", label: "EV/LV", format: "multiple" },
  { key: "fcf_yield", label: "FCF yield", format: "pct" },
  { key: "revenue_growth", label: "Growth", format: "pct", tone: true },
  { key: "gross_margin", label: "Bruttokate-%", format: "pct" },
  { key: "operating_margin", label: "Op. margin", format: "pct", tone: true },
  { key: "net_margin", label: "Nettomarg.", format: "pct", tone: true },
  { key: "mentions", label: "Mentions", format: "int", width: 96 },
];

/** EV/sales vs growth: a higher multiple should be explained by growth (ui/finance.valuation_scatter). */
function scatterOption(rows: ValRow[], highlight: string) {
  const points = rows.filter((r) => r.kind !== "median" && r.ev_sales !== null && r.revenue_growth !== null);
  const biggest = Math.max(...points.map((r) => r.market_cap ?? 0), 1);
  return {
    grid: { left: 12, right: 20, top: 24, bottom: 28, containLabel: true },
    tooltip: {
      trigger: "item",
      formatter: (p: { data: { row: ValRow } }) => {
        const r = p.data.row;
        return `<b>${r.ticker}</b> ${r.name}<br/>growth ${formatPct(r.revenue_growth)}<br/>EV/sales ${formatMultiple(
          r.ev_sales,
        )}<br/>market cap ${formatMoney(r.market_cap)}`;
      },
    },
    xAxis: {
      type: "value",
      name: "Revenue growth, %",
      nameLocation: "middle",
      nameGap: 24,
      scale: true,
      axisLabel: { formatter: (v: number) => `${dec(v, 0)} %` },
    },
    yAxis: {
      type: "value",
      name: "EV / sales",
      scale: true,
      axisLabel: { formatter: (v: number) => `${dec(v, 0)}x` },
    },
    series: [
      {
        type: "scatter",
        data: points.map((r) => ({
          value: [(r.revenue_growth as number) * 100, r.ev_sales],
          row: r,
          symbolSize: 12 + 38 * Math.sqrt((r.market_cap ?? 0) / biggest),
          itemStyle: { color: r.ticker === highlight ? HIGHLIGHT : "#6aa8ff", opacity: 0.85 },
          label: {
            show: true,
            position: "top",
            formatter: r.ticker,
            color: r.ticker === highlight ? HIGHLIGHT : "#c7cdd8",
            fontSize: 11,
          },
        })),
        emphasis: { scale: 1.1 },
      },
    ],
  };
}

export function RvPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const minMentions = param<number>(props.params, "minMentions", 1);
  const sameSic = param<boolean>(props.params, "sameSic", true);
  const query = useRv(ticker, minMentions, sameSic);
  const most = query.data?.max_mentions ?? 1;
  const option = useMemo(() => (query.data ? scatterOption(query.data.rows, ticker) : null), [query.data, ticker]);

  const toolbar = (
    <>
      {most > 1 && (
        <label className="flex items-center gap-2" title="In how many filings the competitor relationship must appear. A higher threshold drops passing mentions.">
          <ToolLabel>Min. mentions</ToolLabel>
          <input
            type="range"
            min={1}
            max={most}
            value={Math.min(minMentions, most)}
            onChange={(e) => setParam(props, { minMentions: Number(e.target.value) })}
            className="w-24 accent-[var(--color-accent)]"
          />
          <span className="num w-4 text-[12px] text-ink">{Math.min(minMentions, most)}</span>
        </label>
      )}
      <Checkbox
        checked={sameSic}
        onChange={(v) => setParam(props, { sameSic: v })}
        label="Same industry only"
        title="Limits the peer group to companies whose SEC industry code (SIC) has the same first two digits. If fewer than three remain, the whole group is shown expanded."
      />
      {query.isFetching && !query.isPending && <span className="text-[11px] text-faint">updating...</span>}
    </>
  );

  return (
    <FinBody toolbar={toolbar}>
      <QueryState query={query} rows={6}>
        {(d) =>
          d.message ? (
            <Empty>{d.message}</Empty>
          ) : (
            <>
              {option && (
                <ChartBox share={48}>
                  <EChart
                    option={option}
                    onClick={(p) => {
                      const row = (p.data as { row?: ValRow } | undefined)?.row;
                      if (row && row.kind === "peer") setPanelTicker(props.params, props.api, row.ticker);
                    }}
                  />
                </ChartBox>
              )}
              <div className="mt-3">
                <DataTable
                  rows={d.rows}
                  columns={COLUMNS}
                  autoHeightLimit={30}
                  onRowClick={(r) => r.kind === "peer" && setPanelTicker(props.params, props.api, r.ticker)}
                />
              </div>
              {d.note && <Note>{d.note} Click a competitor to switch the company.</Note>}
            </>
          )
        }
      </QueryState>
    </FinBody>
  );
}
