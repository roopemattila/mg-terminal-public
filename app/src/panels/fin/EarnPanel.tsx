// EARN: how the prices of suppliers, customers and competitors react
// to the company's earnings release (formerly ui/views/earn.py).
import { useMemo } from "react";

import { setPanelTicker, usePanelTicker } from "../common";
import { ChartBox, Empty, FinBody, MUTED, Note, QueryState, dec, type FinPanelProps } from "./ui";
import { useEarn, type EarnStat } from "@/api/fin";
import { DataTable, type Column } from "@/components/DataTable";
import { EChart } from "@/components/EChart";

const RELATION_COLORS: Record<string, string> = { supplier: "#2ebd85", customer: "#6aa8ff", competitor: "#f0883e" };

const COLUMNS: Column[] = [
  { key: "ticker", label: "Company", width: 90 },
  { key: "relation", label: "Relationship" },
  { key: "beta", label: "Beta", format: "num", tone: true },
  { key: "corr", label: "Correlation", format: "num" },
  { key: "same_sign", label: "Same direction", format: "pct" },
  { key: "mean_abs", label: "Avg move", format: "pct" },
  { key: "n", label: "Releases", format: "int" },
];

function betaOption(stats: EarnStat[]) {
  const shown = stats.filter((s) => s.beta !== null);
  return {
    grid: { left: 8, right: 12, top: 24, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (ps: { dataIndex: number }[]) => {
        const s = shown[ps[0].dataIndex];
        return `<b>${s.ticker}</b> (${s.relation})<br/>beta ${dec(s.beta ?? 0, 2)}<br/>correlation ${dec(
          s.corr ?? 0,
          2,
        )}<br/>${s.n} releases`;
      },
    },
    legend: {
      top: 0,
      left: 0,
      data: Object.keys(RELATION_COLORS).map((name) => ({ name, itemStyle: { color: RELATION_COLORS[name] } })),
      selectedMode: false,
    },
    xAxis: { type: "category", data: shown.map((s) => s.ticker), axisLabel: { rotate: shown.length > 14 ? 45 : 0 } },
    yAxis: { type: "value", name: "beta", axisLabel: { formatter: (v: number) => dec(v, 1) } },
    series: [
      {
        type: "bar",
        barMaxWidth: 28,
        data: shown.map((s) => ({ value: s.beta, itemStyle: { color: RELATION_COLORS[s.relation] ?? MUTED } })),
        markLine: { symbol: "none", silent: true, label: { show: false }, data: [{ yAxis: 0, lineStyle: { color: MUTED, type: "solid", width: 1 } }] },
      },
      // Empty series for the legend colour boxes.
      ...Object.keys(RELATION_COLORS).map((name) => ({ type: "bar", name, data: [], itemStyle: { color: RELATION_COLORS[name] } })),
    ],
  };
}

const EVENT_COLUMNS = (ticker: string): Column[] => [
  { key: "date", label: "Release", format: "date" },
  { key: "surprise", label: "EPS surprise", format: "pct", tone: true },
  { key: "car", label: `${ticker} excess return`, format: "pct", tone: true },
];

export function EarnPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const query = useEarn(ticker);
  const option = useMemo(() => (query.data?.stats.length ? betaOption(query.data.stats) : null), [query.data]);
  const eventColumns = useMemo(() => EVENT_COLUMNS(ticker), [ticker]);
  return (
    <FinBody>
      <p className="mb-3 text-[12px] leading-relaxed text-muted">
        How do the prices of suppliers, customers and competitors react when <b className="text-ink">{ticker}</b>{" "}
        reports earnings? The figures are excess returns: the market (SPY) move has been subtracted.
      </p>
      <QueryState query={query} rows={5}>
        {(d) =>
          d.message || !option ? (
            <Empty>{d.message ?? "Too few shared observations."}</Empty>
          ) : (
            <div className="space-y-4">
              <ChartBox share={42}>
                <EChart
                  option={option}
                  onClick={(p) => p.name && setPanelTicker(props.params, props.api, String(p.name))}
                />
              </ChartBox>
              <DataTable
                rows={d.stats}
                columns={COLUMNS}
                autoHeightLimit={60}
                onRowClick={(r) => setPanelTicker(props.params, props.api, r.ticker)}
              />
              <Note>
                Beta = when the selected company&apos;s excess return at a release is +1%, the counterparty&apos;s excess return averages beta %.
                Window: the reaction day and the next day; the reaction day is chosen by the release time (after the
                close -&gt; the next day). {d.n_events} releases, source Yahoo Finance.
              </Note>
              <details className="group rounded-md border border-border">
                <summary className="cursor-pointer select-none px-3 py-1.5 text-[12px] text-muted hover:text-ink">
                  Releases one by one
                </summary>
                <div className="border-t border-border">
                  <DataTable
                    rows={d.events.map((e) => ({ ...e, surprise: e.surprise_pct === null ? null : e.surprise_pct / 100 }))}
                    columns={eventColumns}
                    autoHeightLimit={40}
                  />
                </div>
              </details>
              <p className="text-[11px] text-faint">
                Avg move = the absolute value of the counterparty&apos;s move on release days. Click a company to switch the panel&apos;s
                company.
              </p>
            </div>
          )
        }
      </QueryState>
    </FinBody>
  );
}
