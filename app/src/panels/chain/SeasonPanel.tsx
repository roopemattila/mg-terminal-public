import type { IDockviewPanelProps } from "dockview-react";
import { ExternalLink } from "lucide-react";

import { useChainEvents, useSeason, type SeasonMember } from "@/api/chain";
import { DataTable, type Column } from "@/components/DataTable";
import { formatPct } from "@/lib/format";
import { cn, fmtDate } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, SourceErrors, setPanelTicker, usePanelTicker } from "../common";
import { Empty, Note, Stat, Stats } from "./ui";

const surprise = (v: number | null, bad: boolean) =>
  v === null ? "–" : bad ? "unreliable" : `${v > 0 ? "+" : ""}${v.toFixed(1)}%`;

const COLUMNS: Column[] = [
  { key: "mark", label: "", width: 44 },
  { key: "ticker", label: "Company", width: 90 },
  { key: "relation", label: "Relationship", width: 100 },
  { key: "last_report", label: "Latest", format: "date", width: 110 },
  { key: "surprise_text", label: "EPS surprise", width: 110 },
  { key: "reaction", label: "Price reaction", format: "pct", tone: true, width: 120 },
  { key: "next_report", label: "Next", format: "date", width: 110 },
];

/** Chain earnings season (formerly ui/views/chain.py render_chain_season). */
export function SeasonPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useSeason(ticker);
  const rows = (data?.members ?? []).map((m) => ({
    ...m,
    mark: m.reported ? "✓" : "",
    surprise_text: surprise(m.eps_surprise_pct, m.surprise_unreliable),
  }));

  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={5} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : !data.summary ? (
        <Empty>There are no listed counterparties in the network.</Empty>
      ) : (
        <div className="flex h-full min-h-[320px] flex-col gap-3">
          <Stats>
            <Stat
              label={`Reported after ${data.ticker}`}
              value={`${data.summary.reported_count} / ${data.summary.member_count}`}
            />
            <Stat label="EPS surprise (median)" value={surprise(data.summary.median_surprise, data.summary.median_unreliable)} />
            <Stat label="Price reaction (mean)" value={formatPct(data.summary.mean_reaction)} />
            <Stat label="Beat expectations" value={formatPct(data.summary.positive_share)} />
          </Stats>
          <p className="text-[11.5px] text-muted">
            {data.ticker} last reported {fmtDate(data.focal?.last)}, next {fmtDate(data.focal?.next)}. Those who reported
            after it are information that is public before the company&apos;s own earnings.
          </p>
          <div className="min-h-[200px] flex-1">
            <DataTable<SeasonMember & { mark: string; surprise_text: string }>
              rows={rows}
              columns={COLUMNS}
              onRowClick={(r) => setPanelTicker(params, api, r.ticker)}
            />
          </div>
          <Note>
            {"✓"} = reported after the company&apos;s previous release. Price reaction = excess return (market subtracted)
            on the reaction day and the next. A surprise over 100% is marked unreliable. Source: Yahoo Finance.
          </Note>
          <SourceErrors errors={data.errors} />
        </div>
      )}
    </PanelBody>
  );
}

/** Chain events for 90 days (formerly ui/views/chain.py render_chain_events). */
export function ChainEventsPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useChainEvents(ticker);
  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={6} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : data.members === 0 ? (
        <Empty>No listed counterparties.</Empty>
      ) : data.events.length === 0 ? (
        <Empty>No material 8-K events at counterparties in {data.days} days.</Empty>
      ) : (
        <>
          <ul className="divide-y divide-border">
            {data.events.map((e) => (
              <li key={e.url + e.ticker} className="flex items-start justify-between gap-3 py-2 first:pt-0">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setPanelTicker(params, api, e.ticker)}
                      className="num text-[12.5px] font-semibold text-ink hover:text-accent"
                    >
                      {e.ticker}
                    </button>
                    <span className="text-[11px] text-faint">{e.relation}</span>
                    {e.labels.map((l) => (
                      <span
                        key={l}
                        className={cn(
                          "rounded border px-1.5 py-px text-[10.5px] font-medium",
                          e.important ? "border-accent/35 bg-accent/10 text-accent" : "border-border bg-surface-2 text-muted",
                        )}
                      >
                        {l}
                      </span>
                    ))}
                  </div>
                  <div className="num mt-0.5 text-[11px] text-faint">
                    {fmtDate(e.date)} · {e.form}
                  </div>
                </div>
                <a href={e.url} target="_blank" rel="noreferrer" className="flex shrink-0 items-center gap-1 text-[11.5px] text-link hover:underline">
                  Open <ExternalLink size={11} />
                </a>
              </li>
            ))}
          </ul>
          <Note>
            Material 8-K events of suppliers, customers and competitors ({data.members} listed companies). Source: SEC
            EDGAR.
          </Note>
          <SourceErrors errors={data.errors} />
        </>
      )}
    </PanelBody>
  );
}
