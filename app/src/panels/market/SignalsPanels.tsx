import { useMemo } from "react";
import type { IDockviewPanelProps } from "dockview-react";

import { useCompanySignals, useSignals, type SignalEntry } from "@/api/market";
import { DataTable, type Column } from "@/components/DataTable";
import { CHART_DOWN, CHART_UP, EChart } from "@/components/EChart";
import { formatNumber, formatPct, toneClass } from "@/lib/format";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, SectionLabel, usePanelTicker } from "../common";
import { Note, Segmented, Stat, StatGrid, Toolbar } from "./shared";
import { signedPct } from "./util";

const HORIZONS = [5, 21, 63] as const;
type Horizon = (typeof HORIZONS)[number];

function tText(t: number | null): string | undefined {
  return t === null ? undefined : `t = ${formatNumber(t, 1)}`;
}

function verdictTone(verdict: string): string {
  if (verdict === "strong") return "text-up";
  if (verdict === "significant") return "text-accent";
  return "text-muted";
}

function GroupChart({ entry }: { entry: SignalEntry }) {
  const option = useMemo(
    () => ({
      grid: { left: 8, right: 12, top: 12, bottom: 8, containLabel: true },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (ps: { dataIndex: number }[]) => {
          const g = entry.groups[ps[0].dataIndex];
          return `<b>${g.group}</b><br/>${signedPct(g.mean, 2)}<br/>n = ${formatNumber(g.n)}, ${tText(g.t_stat) ?? ""}, hit ${formatPct(g.hit_rate, 0)}`;
        },
      },
      xAxis: {
        type: "category",
        data: entry.groups.map((g) => g.group),
        axisLabel: { interval: 0, hideOverlap: true, fontSize: 10 },
      },
      yAxis: { type: "value", axisLabel: { formatter: (v: number) => `${formatNumber(v, 1)} %` } },
      series: [
        {
          type: "bar",
          barMaxWidth: 36,
          data: entry.groups.map((g) => ({
            value: (g.mean ?? 0) * 100,
            itemStyle: { color: (g.mean ?? 0) >= 0 ? CHART_UP : CHART_DOWN },
          })),
          markLine: { silent: true, symbol: "none", lineStyle: { color: "#5d6779" }, data: [{ yAxis: 0 }], label: { show: false } },
        },
      ],
    }),
    [entry],
  );
  return <EChart option={option} className="h-[200px] w-full" />;
}

function SignalBlock({ entry }: { entry: SignalEntry }) {
  return (
    <div className="space-y-2 rounded-lg border border-border bg-surface/40 p-2.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-[12.5px] font-medium text-ink">{entry.label}</span>
        {entry.group && <span className="text-[10.5px] text-faint">headline: {entry.group}</span>}
      </div>
      <StatGrid min={120}>
        <Stat label="Excess return (mean)" value={signedPct(entry.mean, 2)} tone={toneClass(entry.mean)} />
        <Stat label="Hit rate" value={formatPct(entry.hit_rate)} />
        <Stat label="Observations" value={formatNumber(entry.n)} />
        <Stat label="Result" value={entry.verdict} tone={verdictTone(entry.verdict)} sub={tText(entry.t_stat)} />
      </StatGrid>
      {entry.groups.length > 1 && <GroupChart entry={entry} />}
    </div>
  );
}

/** Signal backtests: headline figures, group chart and conclusion per signal. */
export function SignalsPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const horizon = ((params.horizon as number | undefined) ?? 21) as Horizon;
  const { data, error, isPending } = useSignals(horizon);

  return (
    <div className="flex h-full w-full flex-col bg-bg">
      <Toolbar>
        <Segmented
          options={HORIZONS}
          value={horizon}
          onChange={(h) => api.updateParameters({ ...params, horizon: h })}
          label={(h) => `${h} pv`}
        />
        <span className="text-[11px] text-faint">Excess return over SPY, trading days</span>
      </Toolbar>
      <div className="min-h-0 flex-1 overflow-auto p-3">
        {isPending ? (
          <Loading rows={6} />
        ) : error ? (
          <ErrorNote error={error} />
        ) : !data.available ? (
          <p className="text-[12px] text-faint">
            No backtest results yet. Run: python scripts/backtest_yahoo.py and python
            scripts/backtest_sec.py
          </p>
        ) : (
          <div className="space-y-5">
            <p className="text-[12px] leading-relaxed text-muted">{data.intro}</p>
            {data.sections.map((s) => (
              <section key={s.name} className="space-y-2">
                <SectionLabel>{s.title}</SectionLabel>
                <p className="text-[11.5px] text-faint">{s.explanation}</p>
                {s.conclusion && (
                  <p className="rounded-md border border-border bg-surface px-3 py-2 text-[12px] leading-relaxed text-ink">
                    <span className="font-semibold text-accent">Conclusion: </span>
                    {s.conclusion}
                  </p>
                )}
                {s.signals.map((e) => (
                  <SignalBlock key={e.signal ?? e.label} entry={e} />
                ))}
              </section>
            ))}
            <Note>{data.note}</Note>
          </div>
        )}
      </div>
    </div>
  );
}

const COMPANY_COLUMNS: Column[] = [
  { key: "date", label: "Date", format: "date", width: 92 },
  { key: "signal", label: "Signaali", flex: 1.4 },
  { key: "kind", label: "Type", flex: 1.2 },
  { key: "direction", label: "Direction", width: 110 },
  { key: "value", label: "Value", format: "num", width: 84 },
];

/** The company's recent signals (90 days) from the backtest events. */
export function CompanySignalsPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useCompanySignals(ticker);
  return (
    <PanelBody pad={false}>
      {isPending ? (
        <div className="p-3">
          <Loading rows={4} />
        </div>
      ) : error ? (
        <div className="p-3">
          <ErrorNote error={error} />
        </div>
      ) : data.rows.length === 0 ? (
        <p className="p-3 text-[12px] text-faint">No signals in {data.days} days.</p>
      ) : (
        <div className="flex h-full flex-col">
          <div className="min-h-[120px] flex-1">
            <DataTable rows={data.rows} columns={COMPANY_COLUMNS} />
          </div>
          <p className="shrink-0 px-3 py-2 text-[11px] text-faint">
            Historical accuracy of the signals: the Signals panel (sig).
          </p>
        </div>
      )}
    </PanelBody>
  );
}
