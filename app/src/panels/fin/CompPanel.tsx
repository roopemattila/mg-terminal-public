// COMP: price performance side by side with counterparties and correlations of
// excess returns (formerly ui/views/comp.py). Group, period and companies as panel parameters.
import { useMemo } from "react";

import { SectionLabel, usePanelTicker } from "../common";
import {
  ChartBox,
  Empty,
  FinBody,
  HIGHLIGHT,
  MUTED,
  Note,
  QueryState,
  SERIES,
  Segmented,
  Split,
  dec,
  legend,
  choice,
  param,
  setParam,
  type FinPanelProps,
} from "./ui";
import { COMP_PERIODS, useComp, type CompData, type CompGroup, type CompPeriod } from "@/api/fin";
import { DataTable, type Column } from "@/components/DataTable";
import { EChart } from "@/components/EChart";
import { cn } from "@/lib/utils";

const GROUPS: CompGroup[] = ["competitor", "supplier", "customer"];
const GROUP_LABEL: Record<CompGroup, string> = {
  competitor: "Competitors",
  supplier: "Suppliers",
  customer: "Customers",
};

function lineOption(data: CompData, highlight: string) {
  const others = data.series.filter((s) => s.ticker !== highlight);
  const own = data.series.find((s) => s.ticker === highlight);
  const series = others.map((s, i) => ({
    type: "line",
    name: s.ticker,
    showSymbol: false,
    lineStyle: { width: 1.4 },
    itemStyle: { color: SERIES[i % SERIES.length] },
    data: s.points,
  }));
  if (own) {
    series.push({
      type: "line",
      name: own.ticker,
      showSymbol: false,
      lineStyle: { width: 3 },
      itemStyle: { color: HIGHLIGHT },
      data: own.points,
      z: 5,
      markLine: {
        symbol: "none",
        silent: true,
        label: { show: false },
        data: [{ yAxis: 100, lineStyle: { color: MUTED, type: "dotted", width: 1 } }],
      },
    } as (typeof series)[number]);
  }
  return {
    legend,
    grid: { left: 8, right: 12, top: 30, bottom: 8, containLabel: true },
    tooltip: { trigger: "axis", valueFormatter: (v: number) => dec(v) },
    xAxis: { type: "time" },
    yAxis: { type: "value", position: "right", scale: true },
    series,
  };
}

function heatmapOption(corr: NonNullable<CompData["correlation"]>) {
  const n = corr.labels.length;
  const cells: [number, number, number | null][] = [];
  corr.matrix.forEach((row, y) => row.forEach((v, x) => cells.push([x, n - 1 - y, v === null ? null : Math.round(v * 100) / 100])));
  return {
    grid: { left: 8, right: 8, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      formatter: (p: { value: [number, number, number | null] }) =>
        `${corr.labels[n - 1 - p.value[1]]} / ${corr.labels[p.value[0]]}: ${p.value[2] === null ? "–" : dec(p.value[2], 2)}`,
    },
    xAxis: { type: "category", data: corr.labels, splitArea: { show: false }, axisLabel: { rotate: n > 6 ? 45 : 0 } },
    yAxis: { type: "category", data: [...corr.labels].reverse() },
    visualMap: {
      show: false,
      min: -1,
      max: 1,
      inRange: { color: ["#ea6a64", "#0a0c0f", "#65b2f1"] },
    },
    series: [
      {
        type: "heatmap",
        data: cells,
        label: { show: true, color: "#e4e7eb", fontSize: 10.5, formatter: (p: { value: [number, number, number | null] }) => (p.value[2] === null ? "" : dec(p.value[2], 2)) },
        itemStyle: { borderColor: "#0a0c0f", borderWidth: 1 },
      },
    ],
  };
}


function Content({ data, ticker }: { data: CompData; ticker: string }) {
  const line = useMemo(() => lineOption(data, ticker), [data, ticker]);
  const heat = useMemo(() => (data.correlation ? heatmapOption(data.correlation) : null), [data.correlation]);
  const returnColumns: Column[] = useMemo(
    () => [
      { key: "ticker", label: "Company" },
      { key: "return", label: `Return ${data.period}`, format: "pct", tone: true },
    ],
    [data.period],
  );
  const lagColumns: Column[] = useMemo(
    () => [
      { key: "ticker", label: "Company" },
      { key: "same_day", label: "Same day", format: "num" },
      { key: "leads", label: `${ticker} leads`, format: "num" },
      { key: "lags", label: `${ticker} lags`, format: "num" },
    ],
    [ticker],
  );
  if (!data.series.length) return <Empty>{data.message ?? "No prices available."}</Empty>;
  return (
    <div className="space-y-5">
      <section>
        <Split wide="3fr 1fr">
          <ChartBox share={52}>
            <EChart option={line} />
          </ChartBox>
          <DataTable rows={data.returns} columns={returnColumns} autoHeightLimit={30} />
        </Split>
        <Note>
          {data.message ? `${data.message} ` : ""}Prices indexed: the first close of the period = 100. Source: Yahoo
          Finance.
        </Note>
      </section>
      {data.series.length >= 2 && (
        <section>
          <SectionLabel>Correlations</SectionLabel>
          {heat ? (
            <Split wide="3fr 2fr">
              <ChartBox share={50} min={240}>
                <EChart option={heat} />
              </ChartBox>
              <div>
                <DataTable rows={data.lead_lag} columns={lagColumns} autoHeightLimit={30} />
                <Note>
                  Correlations of excess returns (market subtracted). &quot;Leads&quot; = the selected company&apos;s move yesterday vs the other&apos;s
                  today. In efficient markets lagged correlations are near zero; a difference over 0.1 shows
                  that information travels slowly through the chain.
                </Note>
              </div>
            </Split>
          ) : (
            <Empty>{data.correlation_message ?? "No prices available."}</Empty>
          )}
        </section>
      )}
    </div>
  );
}

export function CompPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const group = param<CompGroup>(props.params, "group", "competitor");
  // Periods saved in workspaces by the Finnish version are mapped to the new values.
  const period = choice<CompPeriod>(props.params, "period", COMP_PERIODS, "1Y", { "3 kk": "3M", "6 kk": "6M", "1 v": "1Y", "5 v": "5Y" });
  const tickers = param<string[] | null>(props.params, "tickers", null);
  const query = useComp(ticker, group, period, tickers);
  const chosen = query.data?.chosen ?? [];

  const toggle = (t: string) => {
    const next = chosen.includes(t) ? chosen.filter((x) => x !== t) : [...chosen, t];
    setParam(props, { tickers: next });
  };

  const toolbar = (
    <>
      <Segmented options={GROUPS} value={group} onChange={(g) => setParam(props, { group: g, tickers: null })} label={(g) => GROUP_LABEL[g]} />
      <Segmented options={COMP_PERIODS} value={period} onChange={(p) => setParam(props, { period: p })} />
      {query.isFetching && !query.isPending && <span className="text-[11px] text-faint">updating...</span>}
    </>
  );

  return (
    <FinBody toolbar={toolbar}>
      <QueryState query={query} rows={5}>
        {(d) =>
          d.candidates.length === 0 ? (
            <Empty>{d.message}</Empty>
          ) : (
            <>
              <div className="mb-3 flex max-h-[76px] flex-wrap gap-1 overflow-y-auto" title="Most mentioned first">
                {d.candidates.map((c) => (
                  <button
                    key={c.ticker}
                    type="button"
                    title={`${c.name} · ${c.mentions} mentions`}
                    onClick={() => toggle(c.ticker)}
                    className={cn(
                      "num rounded border px-1.5 py-0.5 text-[11px] transition",
                      chosen.includes(c.ticker)
                        ? "border-link/60 bg-link/10 text-link"
                        : "border-border text-muted hover:border-border-strong hover:text-ink",
                    )}
                  >
                    {c.ticker}
                  </button>
                ))}
              </div>
              <Content data={d} ticker={ticker} />
            </>
          )
        }
      </QueryState>
    </FinBody>
  );
}
