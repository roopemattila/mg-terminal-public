// INSD: insider trades from Form 4 filings (formerly ui/views/insd.py).
import { useMemo } from "react";

import { usePanelTicker } from "../common";
import {
  ChartBox,
  Checkbox,
  Empty,
  FinBody,
  Note,
  QueryState,
  Stat,
  StatGrid,
  TableBox,
  dec,
  legend,
  param,
  setParam,
  type FinPanelProps,
} from "./ui";
import { useInsd, type InsdData } from "@/api/fin";
import { DataTable, type Column } from "@/components/DataTable";
import { CHART_DOWN, CHART_UP, EChart } from "@/components/EChart";
import { formatMoney } from "@/lib/format";
import { fmtDate } from "@/lib/utils";

const COLUMNS: Column[] = [
  { key: "date", label: "Date", format: "date", width: 96 },
  { key: "owner", label: "Person", flex: 2 },
  { key: "role", label: "Role", flex: 2 },
  { key: "label", label: "Trade" },
  { key: "shares", label: "Shares", format: "int" },
  { key: "price", label: "Price", format: "price" },
  { key: "value", label: "Value", format: "money" },
  { key: "plan", label: "10b5-1", width: 80 },
  { key: "shares_after", label: "Holding after", format: "int" },
];

/** Open-market purchases and sales by month in millions of dollars (ui/finance.insider_figure). */
function monthlyOption(monthly: InsdData["monthly"]) {
  return {
    legend,
    grid: { left: 8, right: 12, top: 30, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v: number) => `$${dec(Math.abs(v))}M`,
    },
    xAxis: { type: "category", data: monthly.map((m) => m.month) },
    yAxis: { type: "value", axisLabel: { formatter: (v: number) => `$${dec(v, 0)}M` } },
    series: [
      { type: "bar", name: "Purchases", stack: "a", itemStyle: { color: CHART_UP }, barMaxWidth: 30, data: monthly.map((m) => m.buys / 1e6) },
      { type: "bar", name: "Sales", stack: "a", itemStyle: { color: CHART_DOWN }, barMaxWidth: 30, data: monthly.map((m) => -m.sells / 1e6) },
    ],
  };
}

const money0 = (v: number) => (v ? formatMoney(v) : "0");

export function InsdPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const onlyMarket = param<boolean>(props.params, "onlyMarket", true);
  const query = useInsd(ticker);
  const option = useMemo(() => (query.data?.monthly.length ? monthlyOption(query.data.monthly) : null), [query.data]);
  const rows = useMemo(
    () =>
      (query.data?.trades ?? [])
        .filter((t) => !onlyMarket || t.open_market)
        .map((t) => ({ ...t, plan: t.plan_10b5_1 ? "yes" : "" })),
    [query.data, onlyMarket],
  );
  const toolbar = (
    <Checkbox checked={onlyMarket} onChange={(v) => setParam(props, { onlyMarket: v })} label="Open-market trades only (purchases and sales)" />
  );
  return (
    <FinBody toolbar={toolbar}>
      <QueryState query={query} rows={5}>
        {(d) =>
          !d.summary ? (
            <Empty>{d.message ?? "No Form 4 filings found."}</Empty>
          ) : (
            <>
              <StatGrid min={140}>
                <Stat label="Open-market purchases" value={money0(d.summary.bought)} sub={`${d.summary.buyers} people`} tone={d.summary.bought ? "text-up" : undefined} />
                <Stat label="Open-market sales" value={money0(d.summary.sold)} sub={`${d.summary.sellers} people`} tone={d.summary.sold ? "text-down" : undefined} />
                <Stat label="Net" value={money0(d.summary.net)} tone={d.summary.net > 0 ? "text-up" : d.summary.net < 0 ? "text-down" : undefined} />
                <Stat
                  label="Discretionary sales"
                  value={money0(d.summary.discretionary_sold)}
                  title="Sales not made under a pre-arranged 10b5-1 plan."
                />
              </StatGrid>
              {option && (
                <ChartBox share={34} min={180}>
                  <EChart option={option} />
                </ChartBox>
              )}
              <div className="mt-3">
                {rows.length ? (
                  <TableBox share={60} min={220}>
                    <DataTable rows={rows} columns={COLUMNS} />
                  </TableBox>
                ) : (
                  <Empty>No open-market trades in the period.</Empty>
                )}
              </div>
              <Note>
                The 60 latest Form 4 filings (from {fmtDate(d.oldest)}); 12-month figures cover only this period.
                10b5-1 = a pre-arranged sales plan, which says less than a discretionary trade. Source
                SEC EDGAR.
              </Note>
            </>
          )
        }
      </QueryState>
    </FinBody>
  );
}
