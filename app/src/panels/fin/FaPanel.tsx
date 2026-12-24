// FA: financials. Tabs as in the old Streamlit ui/views/fa.py: annual,
// quarterly, segments, debt and shareholder yield, P/E history, dividends.
import { useMemo } from "react";

import { usePanelTicker } from "../common";
import {
  ChartBox,
  Empty,
  FinBody,
  GRID,
  HIGHLIGHT,
  MUTED,
  Note,
  QueryState,
  Segmented,
  Split,
  Stat,
  StatGrid,
  StatementTable,
  dec,
  legend,
  choice,
  setParam,
  type FinPanelProps,
} from "./ui";
import { useFa, usePayouts, usePe, useSegments, type FaData, type SegmentAxis, type YearPoint } from "@/api/fin";
import { EChart } from "@/components/EChart";
import { DataTable, type Column } from "@/components/DataTable";
import { formatMultiple, formatPct, formatPrice } from "@/lib/format";
import { fmtDate } from "@/lib/utils";
import { SectionLabel } from "../common";

const TABS = ["annual", "quarterly", "segments", "debt", "pe", "dividends"] as const;
type Tab = (typeof TABS)[number];
const TAB_LABEL: Record<Tab, string> = {
  annual: "Annual",
  quarterly: "Quarterly",
  segments: "Segments",
  debt: "Debt and shareholder yield",
  pe: "P/E history",
  dividends: "Dividends and earnings",
};
// Tab values saved in workspaces by the Finnish version.
const LEGACY_TABS: Record<string, Tab> = {
  vuodet: "annual", neljannekset: "quarterly", segmentit: "segments", velka: "debt", osingot: "dividends",
};

interface BarSeries {
  key: keyof YearPoint;
  name: string;
  color: string;
}

/** Bars in billions by year; a series is left out if it has no values. */
function yearBars(years: YearPoint[], series: BarSeries[], stack = false) {
  const shown = series.filter((s) => years.some((y) => y[s.key] !== null));
  return {
    legend,
    grid: { left: 8, right: 12, top: 30, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v: number | null) => (v === null || v === undefined ? "–" : `${dec(v)}B`),
    },
    xAxis: { type: "category", data: years.map((y) => y.label) },
    yAxis: { type: "value", position: "right", axisLabel: { formatter: (v: number) => `${dec(v, 0)}B` } },
    series: shown.map((s) => ({
      type: "bar",
      name: s.name,
      stack: stack ? "a" : undefined,
      itemStyle: { color: s.color, borderRadius: stack ? 0 : [2, 2, 0, 0] },
      barMaxWidth: 34,
      data: years.map((y) => {
        const v = y[s.key] as number | null;
        return v === null ? (stack ? 0 : null) : v / 1e9;
      }),
    })),
  };
}

function Years({ data }: { data: FaData }) {
  const option = useMemo(
    () =>
      yearBars(data.years, [
        { key: "revenue", name: "Revenue", color: "#65b2f1" },
        { key: "operating_income", name: "Operating income", color: "#5ec386" },
        { key: "free_cash_flow", name: "Free cash flow", color: "#c38bff" },
      ]),
    [data.years],
  );
  if (!data.annual) {
    return (
      <Empty>
        SEC XBRL data has no annual figures (no 10-K filed yet). See the Quarterly tab.
      </Empty>
    );
  }
  return (
    <>
      <ChartBox share={42}>
        <EChart option={option} />
      </ChartBox>
      <div className="mt-3">
        <StatementTable table={data.annual} />
      </div>
      <Note>
        Source: SEC XBRL (10-K). In dollars, by fiscal year. EPS is left out on purpose:
        stock splits make SEC's older years incomparable.
      </Note>
    </>
  );
}

function Quarters({ data }: { data: FaData }) {
  if (!data.quarterly) return <Empty>No quarterly figures found.</Empty>;
  const ttm = data.quarterly.columns[data.quarterly.columns.length - 1] === "TTM";
  return (
    <>
      <StatementTable table={data.quarterly} highlightLast={ttm} />
      <Note>
        Individual quarters derived from year-to-date figures (Q4 = fiscal year - Q1..Q3). Column =
        the month the quarter ended. TTM = sum of the four latest quarters.
      </Note>
    </>
  );
}

function Leverage({ data }: { data: FaData }) {
  const debt = useMemo(
    () =>
      yearBars(data.years, [
        { key: "net_debt", name: "Net debt", color: "#c38bff" },
        { key: "ebitda", name: "EBITDA", color: "#5ec386" },
      ]),
    [data.years],
  );
  const payout = useMemo(
    () =>
      yearBars(
        data.years,
        [
          { key: "dividends_paid", name: "Osingot", color: "#e0c35a" },
          { key: "buybacks", name: "Share buybacks", color: "#65b2f1" },
        ],
        true,
      ),
    [data.years],
  );
  if (!data.annual) return <Empty>No annual figures.</Empty>;
  return (
    <div className="space-y-5">
      <section>
        <SectionLabel>Leverage</SectionLabel>
        {data.leverage ? (
          <>
            <Split wide="2fr 3fr">
              <ChartBox share={38} min={190}>
                <EChart option={debt} />
              </ChartBox>
              <StatementTable table={data.leverage} />
            </Split>
            <Note>
              Total debt = long-term debt including current maturities + short-term borrowings; net debt subtracts
              cash and short-term investments. An estimate: companies report their debt in different ways. For banks the figures
              are not meaningful.
            </Note>
          </>
        ) : (
          <Empty>No debt data found.</Empty>
        )}
      </section>
      <section>
        <SectionLabel>Shareholder yield</SectionLabel>
        {data.payouts ? (
          <>
            {data.shareholder_yield !== null && (
              <div className="mb-3 max-w-[320px]">
                <Stat
                  label="To shareholders / market cap"
                  value={formatPct(data.shareholder_yield)}
                  sub="latest fiscal year"
                  title="Dividends + share buybacks - share issuance, relative to the current market cap."
                />
              </div>
            )}
            <Split wide="2fr 3fr">
              <ChartBox share={38} min={190}>
                <EChart option={payout} />
              </ChartBox>
              <StatementTable table={data.payouts} />
            </Split>
          </>
        ) : (
          <Empty>No dividend or buyback data found.</Empty>
        )}
      </section>
    </div>
  );
}

const SEGMENT_COLUMNS: Column[] = [
  { key: "label", label: "", flex: 2 },
  { key: "revenue", label: "Revenue", format: "money" },
  { key: "share", label: "Share", format: "pct" },
  { key: "growth", label: "Growth", format: "pct", tone: true },
  { key: "operating_income", label: "Operating income", format: "money" },
];

function SegmentBlock({ axis }: { axis: SegmentAxis }) {
  const option = useMemo(() => {
    const shown = axis.items.slice(0, 10).reverse();
    return {
      grid: { left: 8, right: 16, top: 8, bottom: 8, containLabel: true },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v: number) => `${dec(v)}B`,
      },
      xAxis: { type: "value", axisLabel: { formatter: (v: number) => `${dec(v, 0)}B` } },
      yAxis: {
        type: "category",
        data: shown.map((r) => r.label),
        axisLabel: { width: 140, overflow: "truncate", fontFamily: "IBM Plex Sans, sans-serif" },
      },
      series: [
        {
          type: "bar",
          name: "previous",
          barGap: "-100%",
          itemStyle: { color: GRID },
          data: shown.map((r) => (r.previous ?? 0) / 1e9),
        },
        {
          type: "bar",
          name: "latest",
          barWidth: "55%",
          itemStyle: { color: axis.color, borderRadius: [0, 2, 2, 0] },
          data: shown.map((r) => (r.revenue ?? 0) / 1e9),
        },
      ],
    };
  }, [axis]);
  const rows = axis.items as unknown as Record<string, unknown>[];
  return (
    <section>
      <SectionLabel>
        {axis.title}
        {axis.coverage !== null && (
          <span className="font-normal normal-case tracking-normal text-faint">
            {" "}
            · covers {formatPct(axis.coverage)} of revenue
          </span>
        )}
      </SectionLabel>
      <Split>
        <div className="w-full" style={{ height: 40 + 30 * Math.max(Math.min(axis.items.length, 10), 2) }}>
          <EChart option={option} />
        </div>
        <DataTable rows={rows} columns={SEGMENT_COLUMNS} autoHeightLimit={40} />
      </Split>
    </section>
  );
}

function Segments({ ticker }: { ticker: string }) {
  const query = useSegments(ticker);
  return (
    <QueryState query={query} rows={3}>
      {(d) =>
        d.axes.length === 0 ? (
          <Empty>{d.message ?? "No segment figures found in the filing."}</Empty>
        ) : (
          <div className="space-y-5">
            {d.axes.map((a) => (
              <SegmentBlock key={a.axis} axis={a} />
            ))}
            <Note>
              Fiscal year ended {fmtDate(d.fiscal_end)}. Faint bar = previous fiscal year. Total rows (e.g.
              Data Center = Compute + Networking) are removed so nothing is counted twice. Source: the 10-K's
              XBRL instance.
            </Note>
          </div>
        )
      }
    </QueryState>
  );
}

function PeHistory({ ticker }: { ticker: string }) {
  const query = usePe(ticker);
  const option = useMemo(() => {
    const d = query.data;
    if (!d || d.mean === null) return null;
    const lines: [number, string, string][] = [[d.mean, "mean", "solid"]];
    if (d.std !== null) {
      lines.push([d.mean + d.std, "+1 std", "dashed"], [d.mean - d.std, "-1 std", "dashed"]);
    }
    return {
      grid: { left: 8, right: 12, top: 16, bottom: 8, containLabel: true },
      tooltip: { trigger: "axis", valueFormatter: (v: number) => formatMultiple(v) },
      xAxis: { type: "time" },
      yAxis: { type: "value", position: "right", scale: true, axisLabel: { formatter: (v: number) => `${dec(v, 0)}x` } },
      series: [
        {
          type: "line",
          name: "P/E",
          showSymbol: false,
          lineStyle: { width: 2, color: HIGHLIGHT },
          itemStyle: { color: HIGHLIGHT },
          data: d.series,
          markLine: {
            symbol: "none",
            silent: true,
            label: { color: MUTED, fontSize: 10.5, position: "insideStartTop", formatter: (p: { name: string; value: number }) => `${p.name} ${dec(p.value)}x` },
            data: lines.map(([y, name, type]) => ({ yAxis: y, name, lineStyle: { color: MUTED, type, width: 1 } })),
          },
        },
      ],
    };
  }, [query.data]);
  return (
    <QueryState query={query} rows={3}>
      {(d) =>
        d.message || !option ? (
          <Empty>{d.message ?? "The data needed for P/E history could not be fetched."}</Empty>
        ) : (
          <>
            <StatGrid>
              <Stat label="P/E nyt" value={formatMultiple(d.now)} />
              <Stat label="5Y mean" value={formatMultiple(d.mean)} />
              <Stat
                label="Deviation from mean"
                value={d.z === null ? "–" : `${d.z >= 0 ? "+" : ""}${d.z.toFixed(1)} std`}
                tone={d.z === null ? undefined : d.z > 1 ? "text-down" : d.z < -1 ? "text-up" : "text-ink"}
              />
            </StatGrid>
            <ChartBox share={55}>
              <EChart option={option} />
            </ChartBox>
            <Note>
              P/E = market cap / trailing 12-month net income at the time; a quarter's earnings are used 45 days after
              the period. The share count is assumed to be the current one, because SEC's old share counts are not split-adjusted:
              share buybacks distort old values by a few percent. Loss-making periods are missing.
            </Note>
          </>
        )
      }
    </QueryState>
  );
}

const EARNINGS_COLUMNS: Column[] = [
  { key: "date", label: "Release", format: "date" },
  { key: "eps_estimate", label: "EPS estimate", format: "num" },
  { key: "eps_actual", label: "EPS actual", format: "num" },
  { key: "surprise", label: "Surprise", format: "pct", tone: true },
];

function Payouts({ ticker }: { ticker: string }) {
  const query = usePayouts(ticker);
  const option = useMemo(() => {
    const d = query.data;
    if (!d?.dividends.length) return null;
    return {
      grid: { left: 8, right: 12, top: 16, bottom: 8, containLabel: true },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v: number) => formatPrice(v) },
      xAxis: { type: "category", data: d.dividends.map((x) => String(x.year)) },
      yAxis: { type: "value", position: "right", axisLabel: { formatter: (v: number) => `$${dec(v, 2)}` } },
      series: [
        {
          type: "bar",
          name: "Dividend / share",
          barMaxWidth: 34,
          itemStyle: { color: "#e0c35a", borderRadius: [2, 2, 0, 0] },
          data: d.dividends.map((x) => x.amount),
        },
      ],
    };
  }, [query.data]);
  return (
    <QueryState query={query} rows={3}>
      {(d) => (
        <Split wide="1fr 1fr">
          <section>
            <SectionLabel>Dividends by year</SectionLabel>
            {option ? (
              <>
                <ChartBox share={40} min={180}>
                  <EChart option={option} />
                </ChartBox>
                {d.last_dividend && (
                  <Note>
                    Latest dividend ${d.last_dividend.amount.toFixed(d.last_dividend.amount < 0.1 ? 3 : 2)}{" "}
                    ({fmtDate(d.last_dividend.date)}). Source: Yahoo Finance.
                  </Note>
                )}
              </>
            ) : (
              <Empty>The company pays no dividend.</Empty>
            )}
          </section>
          <section>
            <SectionLabel>Earnings releases</SectionLabel>
            {d.earnings.length ? (
              <>
                <DataTable
                  rows={d.earnings.map((e) => ({ ...e, surprise: e.surprise_pct === null ? null : e.surprise_pct / 100 }))}
                  columns={EARNINGS_COLUMNS}
                  autoHeightLimit={12}
                />
                <Note>EPS = earnings per share (adjusted). Source: Yahoo Finance.</Note>
              </>
            ) : (
              <Empty>No earnings releases found.</Empty>
            )}
          </section>
        </Split>
      )}
    </QueryState>
  );
}

export function FaPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const tab = choice<Tab>(props.params, "tab", TABS, "annual", LEGACY_TABS);
  const fa = useFa(ticker);
  const toolbar = (
    <Segmented options={TABS} value={tab} onChange={(t) => setParam(props, { tab: t })} label={(t) => TAB_LABEL[t]} />
  );
  return (
    <FinBody toolbar={toolbar}>
      {tab === "segments" ? (
        <Segments ticker={ticker} />
      ) : tab === "pe" ? (
        <PeHistory ticker={ticker} />
      ) : tab === "dividends" ? (
        <Payouts ticker={ticker} />
      ) : (
        <QueryState query={fa} rows={5}>
          {(d) => (tab === "annual" ? <Years data={d} /> : tab === "quarterly" ? <Quarters data={d} /> : <Leverage data={d} />)}
        </QueryState>
      )}
    </FinBody>
  );
}
