// DCF calculator (formerly ui/views/dcf.py). Inputs from the backend, calculation in the browser
// (dcf.ts = ui/finance.dcf_value). Assumptions as panel parameters.
import { useMemo, type ReactNode } from "react";

import { SectionLabel, usePanelTicker } from "../common";
import { Empty, FinBody, Note, QueryState, Stat, StatGrid, param, setParam, type FinPanelProps } from "./ui";
import { DISCOUNT_STEPS, TERMINAL_STEPS, dcfValue } from "./dcf";
import { useDcfInputs, type DcfInputs } from "@/api/fin";
import { formatMoney, formatPct, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

interface Assumptions {
  growth: number; // %/v
  years: number;
  terminal: number; // %
  discount: number; // %
}

const DEFAULTS: Assumptions = { growth: 10, years: 5, terminal: 2.5, discount: 9 };

const pctText = (v: number, d = 1) => `${v.toFixed(d)}%`;

function Slider({ label, value, min, max, step, onChange, text }: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  text: string;
}) {
  return (
    <label className="block min-w-0 rounded-lg border border-border bg-surface px-3 py-2">
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate text-[10px] font-semibold uppercase tracking-[0.1em] text-faint">{label}</span>
        <span className="num text-[13px] text-accent">{text}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="mt-1.5 w-full accent-[var(--color-accent)]"
      />
      <div className="num flex justify-between text-[10px] text-faint">
        <span>{min}</span>
        <span>{max}</span>
      </div>
    </label>
  );
}

function Calculator({ d, a, set }: { d: DcfInputs; a: Assumptions; set: (patch: Partial<Assumptions>) => void }) {
  const fcf = d.fcf!;
  const shares = d.shares!;
  const price = d.price!;
  const netDebt = d.net_debt ?? 0;
  const g = a.growth / 100;
  const t = a.terminal / 100;
  const r = a.discount / 100;
  const result = dcfValue(fcf, g, a.years, t, r, netDebt, shares);
  const grid = useMemo(
    () =>
      DISCOUNT_STEPS.map((dr) =>
        TERMINAL_STEPS.map((dt) => dcfValue(fcf, g, a.years, t + dt, r + dr, netDebt, shares)?.perShare ?? null),
      ),
    [fcf, g, a.years, t, r, netDebt, shares],
  );

  let body: ReactNode;
  if (!result) {
    body = <Empty>The discount rate must be greater than long-term growth.</Empty>;
  } else {
    const upside = result.perShare / price - 1;
    body = (
      <>
        <StatGrid min={170}>
          <Stat
            label="Value / share"
            value={formatPrice(result.perShare)}
            sub={`${upside >= 0 ? "+" : ""}${formatPct(upside)} vs price`}
            tone={upside >= 0 ? "text-up" : "text-down"}
          />
          <Stat label="Price" value={formatPrice(price)} />
          <Stat
            label="Terminal value share"
            value={formatPct(result.terminalShare)}
            title="How much of the value comes from perpetual growth after the forecast period. The larger it is, the more sensitive the calculation is to the assumptions."
          />
          <Stat label="Enterprise value" value={formatMoney(result.enterprise)} sub={`equity ${formatMoney(result.equity)}`} />
        </StatGrid>
        <SectionLabel>Sensitivity: value / share</SectionLabel>
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full border-collapse text-[12px]">
            <thead>
              <tr className="bg-surface">
                <th className="px-2.5 py-1.5 text-left text-[10.5px] font-medium text-faint">r \ g</th>
                {TERMINAL_STEPS.map((dt) => (
                  <th
                    key={dt}
                    className={cn("num px-2.5 py-1.5 text-right text-[11px] font-medium", dt === 0 ? "text-accent" : "text-muted")}
                  >
                    g {pctText((t + dt) * 100)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {DISCOUNT_STEPS.map((dr, i) => (
                <tr key={dr} className="border-t border-grid">
                  <td className={cn("num whitespace-nowrap px-2.5 py-1 text-[11px]", dr === 0 ? "text-accent" : "text-muted")}>
                    r {pctText((r + dr) * 100, 2)}
                  </td>
                  {grid[i].map((v, j) => (
                    <td
                      key={j}
                      className={cn(
                        "num px-2.5 py-1 text-right",
                        v === null ? "text-faint" : v >= price ? "text-up" : "text-down",
                        dr === 0 && TERMINAL_STEPS[j] === 0 && "bg-accent/10 font-semibold",
                      )}
                    >
                      {formatPrice(v)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Note>
          Green = above the current price, red = below. Two-stage DCF on free cash flow. A tool for trying out
          assumptions, not an estimate of the stock&apos;s value: the result depends entirely on the assumptions you choose.
        </Note>
      </>
    );
  }

  return (
    <>
      {d.net_debt_missing && (
        <p className="mb-2 rounded-md border border-accent/40 bg-accent/10 px-3 py-1.5 text-[11.5px] text-accent">
          Net debt was not available from SEC data; the calculation assumes 0. Check debt and cash in the Financials panel
          before drawing conclusions.
        </p>
      )}
      <p className="mb-3 text-[12px] text-muted">
        Starting point: trailing 12-month free cash flow <b className="num text-ink">${formatMoney(fcf)}</b>, net debt{" "}
        <b className="num text-ink">${formatMoney(netDebt)}</b>, shares{" "}
        <span className="num text-ink">{(shares / 1e9).toFixed(2)}B</span>.
      </p>
      <div className="mb-3 grid gap-2" style={{ gridTemplateColumns: "repeat(auto-fill,minmax(170px,1fr))" }}>
        <Slider label="Growth yrs 1-5 (%/yr)" value={a.growth} min={-10} max={50} step={0.5} text={pctText(a.growth)} onChange={(v) => set({ growth: v })} />
        <Slider label="Growth years" value={a.years} min={3} max={10} step={1} text={String(a.years)} onChange={(v) => set({ years: v })} />
        <Slider label="Long-term growth" value={a.terminal} min={0} max={4} step={0.1} text={pctText(a.terminal)} onChange={(v) => set({ terminal: v })} />
        <Slider label="Discount rate" value={a.discount} min={6} max={15} step={0.25} text={pctText(a.discount, 2)} onChange={(v) => set({ discount: v })} />
      </div>
      {body}
    </>
  );
}

export function DcfPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const query = useDcfInputs(ticker);
  const a: Assumptions = {
    growth: param(props.params, "growth", DEFAULTS.growth),
    years: param(props.params, "years", DEFAULTS.years),
    terminal: param(props.params, "terminal", DEFAULTS.terminal),
    discount: param(props.params, "discount", DEFAULTS.discount),
  };
  return (
    <FinBody>
      <QueryState query={query} rows={4}>
        {(d) =>
          d.message || d.fcf === null || d.shares === null || d.price === null ? (
            <Empty>{d.message ?? "DCF requires positive free cash flow (TTM) and a market cap."}</Empty>
          ) : (
            <Calculator d={d} a={a} set={(patch) => setParam(props, patch)} />
          )
        }
      </QueryState>
    </FinBody>
  );
}
