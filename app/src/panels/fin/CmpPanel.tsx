// CMP: comparison of two companies (formerly ui/views/cmp.py). The compared company is the panel
// parameter "other"; by default the most mentioned competitor.
import { useMemo, useState } from "react";

import { SectionLabel, setPanelTicker, usePanelTicker } from "../common";
import {
  ChartBox,
  FinBody,
  HIGHLIGHT,
  MUTED,
  Note,
  QueryState,
  Split,
  Stat,
  ToolLabel,
  dec,
  legend,
  param,
  setParam,
  type FinPanelProps,
} from "./ui";
import { useCmp, type CmpData } from "@/api/fin";
import { useCompanies } from "@/api/hooks";
import { EChart } from "@/components/EChart";
import { formatValue } from "@/lib/format";
import { cn } from "@/lib/utils";

const OTHER = "#6aa8ff";

function marginOption(d: CmpData) {
  const labels = [...new Set(d.margins.flatMap((m) => m.points.map((p) => p[0])))].sort();
  return {
    legend,
    grid: { left: 8, right: 12, top: 30, bottom: 8, containLabel: true },
    tooltip: { trigger: "axis", valueFormatter: (v: number | null) => (v === null || v === undefined ? "–" : `${dec(v)} %`) },
    xAxis: { type: "category", data: labels },
    yAxis: { type: "value", position: "right", axisLabel: { formatter: (v: number) => `${dec(v, 0)} %` } },
    series: d.margins.map((m, i) => {
      const byLabel = new Map(m.points.map((p) => [p[0], p[1]]));
      return {
        type: "line",
        name: m.ticker,
        symbolSize: 6,
        connectNulls: true,
        lineStyle: { width: 2 },
        itemStyle: { color: i === 0 ? HIGHLIGHT : OTHER },
        data: labels.map((l) => {
          const v = byLabel.get(l);
          return v === null || v === undefined ? null : v * 100;
        }),
      };
    }),
  };
}

function priceOption(d: CmpData) {
  return {
    legend,
    grid: { left: 8, right: 12, top: 30, bottom: 8, containLabel: true },
    tooltip: { trigger: "axis", valueFormatter: (v: number) => dec(v) },
    xAxis: { type: "time" },
    yAxis: { type: "value", position: "right", scale: true },
    series: d.prices.map((p) => ({
      type: "line",
      name: p.ticker,
      showSymbol: false,
      lineStyle: { width: p.ticker === d.tickers[0] ? 2.5 : 1.6 },
      itemStyle: { color: p.ticker === d.tickers[0] ? HIGHLIGHT : OTHER },
      data: p.points,
      markLine:
        p.ticker === d.tickers[0]
          ? { symbol: "none", silent: true, label: { show: false }, data: [{ yAxis: 100, lineStyle: { color: MUTED, type: "dotted", width: 1 } }] }
          : undefined,
    })),
  };
}

function Content({ d, onPick }: { d: CmpData; onPick: (ticker: string) => void }) {
  const margins = useMemo(() => marginOption(d), [d]);
  const prices = useMemo(() => priceOption(d), [d]);
  return (
    <div className="space-y-5">
      <div className="overflow-x-auto rounded-md border border-border">
        <table className="w-full border-collapse text-[12px]">
          <thead>
            <tr className="bg-surface">
              <th className="px-2.5 py-1.5 text-left" />
              {d.tickers.map((t, i) => (
                <th key={t} className={cn("num px-2.5 py-1.5 text-right text-[12px] font-semibold", i === 0 ? "text-accent" : "text-link")} title={d.names[i]}>
                  {t}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.metrics.map((m) => (
              <tr key={m.key} className="border-t border-grid hover:bg-surface/60">
                <td className="whitespace-nowrap px-2.5 py-1 text-ink">{m.label}</td>
                {m.values.map((v, i) => (
                  <td key={i} className={cn("num px-2.5 py-1 text-right text-ink", v !== null && v < 0 && "text-down")}>
                    {formatValue(v, m.format)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Split wide="1fr 1fr">
        <section>
          <SectionLabel>Operating margin by year</SectionLabel>
          <ChartBox share={40} min={200}>
            <EChart option={margins} />
          </ChartBox>
        </section>
        <section>
          <SectionLabel>Price performance (1Y, index 100)</SectionLabel>
          {d.prices.length ? (
            <ChartBox share={40} min={200}>
              <EChart option={prices} />
            </ChartBox>
          ) : (
            <Note>No prices available.</Note>
          )}
        </section>
      </Split>
      <section>
        <SectionLabel>Shared suppliers</SectionLabel>
        {d.shared_suppliers.length ? (
          <div className="flex flex-wrap gap-1">
            {d.shared_suppliers.map((s) =>
              s.ticker ? (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => onPick(s.ticker!)}
                  className="rounded border border-border px-1.5 py-0.5 text-[11.5px] text-ink hover:border-border-strong hover:text-link"
                  title="Switch the panel's company"
                >
                  <span className="num text-link">{s.ticker}</span> · {s.name}
                </button>
              ) : (
                <span key={s.id} className="rounded border border-border px-1.5 py-0.5 text-[11.5px] text-muted">
                  {s.name}
                </span>
              ),
            )}
          </div>
        ) : (
          <p className="text-[12px] text-muted">No shared suppliers.</p>
        )}
      </section>
      {d.reaction && d.reaction.beta !== null && (
        <div className="max-w-[420px]">
          <Stat
            label={`${d.tickers[1]} reaction to ${d.tickers[0]} earnings releases (beta)`}
            value={dec(d.reaction.beta, 2)}
            sub={`correlation ${d.reaction.corr === null ? "–" : dec(d.reaction.corr, 2)}, ${d.reaction.n} releases`}
          />
        </div>
      )}
    </div>
  );
}

export function CmpPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const saved = param<string | null>(props.params, "other", null);
  // A linked group can switch the panel's company to the very one being compared: then the default.
  const other = saved && saved !== ticker ? saved : null;
  const query = useCmp(ticker, other);
  const companies = useCompanies();
  const [draft, setDraft] = useState("");
  const shownOther = query.data?.tickers[1] ?? other ?? "";
  const known = useMemo(() => new Set((companies.data ?? []).map((c) => c.ticker)), [companies.data]);

  const pick = (value: string) => {
    const t = value.trim().toUpperCase();
    if (t && t !== ticker && known.has(t)) {
      setParam(props, { other: t });
      setDraft("");
    }
  };

  const toolbar = (
    <>
      <ToolLabel>Compare with</ToolLabel>
      <input
        list={`cmp-companies-${props.api.id}`}
        value={draft}
        placeholder={shownOther || "ticker"}
        onChange={(e) => {
          setDraft(e.target.value);
          if (known.has(e.target.value.trim().toUpperCase())) pick(e.target.value);
        }}
        onKeyDown={(e) => e.key === "Enter" && pick(draft)}
        className="num w-36 rounded border border-border bg-surface px-2 py-0.5 text-[12px] text-ink placeholder:text-link focus:border-accent focus:outline-none"
      />
      <datalist id={`cmp-companies-${props.api.id}`}>
        {(companies.data ?? []).map((c) => (
          <option key={c.ticker} value={c.ticker}>
            {c.name}
          </option>
        ))}
      </datalist>
      {query.isFetching && !query.isPending && <span className="text-[11px] text-faint">updating...</span>}
    </>
  );

  return (
    <FinBody toolbar={toolbar}>
      <QueryState query={query} rows={6}>
        {(d) => <Content d={d} onPick={(t) => setPanelTicker(props.params, props.api, t)} />}
      </QueryState>
    </FinBody>
  );
}
