import type { IDockviewPanelProps } from "dockview-react";
import { ExternalLink } from "lucide-react";

import { useCalendar, useCompanyEvents, type CatalystEvent } from "@/api/market";
import { DataTable, type Column } from "@/components/DataTable";
import { cn, fmtDate } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, SourceErrors, setPanelTicker, usePanelTicker } from "../common";
import { Note, Segmented, Toolbar } from "./shared";

const PERIODS = [7, 14, 30, 60] as const;
type Period = (typeof PERIODS)[number];

const CALENDAR_COLUMNS: Column[] = [
  { key: "date", label: "Date", format: "date", width: 92 },
  { key: "ticker", label: "Company", width: 72 },
  { key: "name", label: "Name", flex: 1.6 },
  { key: "type_label", label: "Event", width: 150 },
  { key: "detail", label: "Detail", flex: 2 },
  { key: "certainty", label: "Certainty", width: 96 },
];

/** Upcoming earnings releases and market events for the whole market. */
export function CalendarPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const days = ((params.days as number | undefined) ?? 30) as Period;
  const { data, error, isPending } = useCalendar(days);
  const rows = (data?.events ?? []).map((e) => ({ ...e, ticker: e.ticker ?? "market", name: e.name ?? e.label }));

  return (
    <div className="flex h-full w-full flex-col bg-bg">
      <Toolbar>
        <Segmented
          options={PERIODS}
          value={days}
          onChange={(d) => api.updateParameters({ ...params, days: d })}
          label={(d) => `${d} pv`}
        />
        {data && (
          <span className="num text-[11px] text-faint">
            {data.counts.earnings} earnings · {data.counts.market} market events
            {data.counts.first ? ` · first ${fmtDate(data.counts.first)}` : ""}
          </span>
        )}
      </Toolbar>
      <div className="min-h-[120px] flex-1">
        {isPending ? (
          <div className="p-3">
            <Loading rows={6} />
          </div>
        ) : error ? (
          <div className="p-3">
            <ErrorNote error={error} />
          </div>
        ) : rows.length === 0 ? (
          <p className="p-3 text-[12px] text-faint">No events in the period.</p>
        ) : (
          <DataTable
            rows={rows}
            columns={CALENDAR_COLUMNS}
            onRowClick={(row) => row.ticker !== "market" && setPanelTicker(params, api, row.ticker)}
          />
        )}
      </div>
      <div className="shrink-0 px-3 pb-2">
        <Note>
          {data && !data.earnings_available
            ? "No earnings release data. Run: python scripts/backtest_yahoo.py. "
            : "Earnings dates are Yahoo data: 'confirmed' = Yahoo has a time of day, the company can still move the release. "}
          Includes S&P 500 companies plus options expirations and index rebalances. Company-specific lock-ups,
          annual meetings and deadlines: the Upcoming events panel (evts).
        </Note>
      </div>
    </div>
  );
}

function EventRow({ e }: { e: CatalystEvent }) {
  return (
    <li
      className={cn(
        "grid grid-cols-[76px_1fr] gap-x-3 border-l-2 py-2 pl-2.5 pr-1",
        e.hot ? "border-accent" : "border-transparent",
      )}
    >
      <div className="num pt-px text-[11.5px] text-muted">{fmtDate(e.date)}</div>
      <div className="min-w-0">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className={cn("text-[12.5px] font-medium", e.hot ? "text-accent" : "text-ink")}>{e.label}</span>
          <span className="text-[10.5px] text-faint">
            {e.type_label} · {e.certainty}
          </span>
          {e.url && (
            <a href={e.url} target="_blank" rel="noreferrer" className="text-faint hover:text-link" title="Source">
              <ExternalLink size={11} />
            </a>
          )}
        </div>
        {e.detail && <div className="mt-0.5 text-[11.5px] leading-snug text-muted">{e.detail}</div>}
      </div>
    </li>
  );
}

/** The company's catalysts for 120 days: own earnings, dividends, lock-ups, annual meeting, deadline, chain, market. */
export function EventsPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useCompanyEvents(ticker);
  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={6} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : data.events.length === 0 ? (
        <p className="text-[12px] text-faint">No known events.</p>
      ) : (
        <>
          <ul className="divide-y divide-border">
            {data.events.map((e, i) => (
              <EventRow key={`${e.date}-${e.type}-${e.ticker}-${i}`} e={e} />
            ))}
          </ul>
          <Note>
            Highlighted are those with the clearest price impact: earnings releases and the end of IPO lock-up
            periods (supply shock). The filing deadline is the statutory maximum, a large company usually reports
            earlier. Chain earnings and market events 45 days. Sources: Yahoo Finance, SEC EDGAR.
          </Note>
        </>
      )}
      <SourceErrors errors={data?.errors} />
    </PanelBody>
  );
}
