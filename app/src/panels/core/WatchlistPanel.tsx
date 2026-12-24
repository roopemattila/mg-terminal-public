import { useMemo, useState } from "react";
import type { IDockviewPanelProps } from "dockview-react";
import { Plus, X } from "lucide-react";

import { useCompanies, useQuotes } from "@/api/hooks";
import { formatMoney, formatPct, formatPrice, toneClass } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { rankCompanies } from "@/workspace/search";
import { useSettings } from "@/workspace/settings";
import { ErrorNote, PanelBody, SourceErrors, setPanelTicker, usePanelTicker } from "../common";

export const DEFAULT_LIST = ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "AVGO", "TSM"];

/**
 * Watchlist: your own companies with price and change. The list is in the panel's
 * parameters, so it is saved with the workspace. A row click switches the
 * link group's company (panels of the same colour follow).
 */
export function WatchlistPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const tickers = (params.tickers as string[] | undefined) ?? DEFAULT_LIST;
  const { watchlistRefresh } = useSettings();
  const active = usePanelTicker(params);
  const { data, error, isPending, dataUpdatedAt } = useQuotes(tickers, watchlistRefresh);
  const { data: companies = [] } = useCompanies();
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<"list" | "change">("list");

  const suggestions = useMemo(
    () => (query.trim() ? rankCompanies(companies, query.trim().toLowerCase()).filter((c) => !tickers.includes(c.ticker)) : []),
    [companies, query, tickers],
  );

  const save = (next: string[]) => api.updateParameters({ ...params, tickers: next });
  const add = (ticker: string) => {
    if (!tickers.includes(ticker)) save([...tickers, ticker]);
    setQuery("");
  };
  const remove = (ticker: string) => save(tickers.filter((t) => t !== ticker));

  const byTicker = new Map((data?.rows ?? []).map((r) => [r.ticker, r]));
  const rows = tickers.map((t) => byTicker.get(t) ?? { ticker: t, name: "", known: true, price: null, change: null, market_cap: null });
  if (sort === "change") rows.sort((a, b) => (b.change ?? -Infinity) - (a.change ?? -Infinity));
  const updated = dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "";

  return (
    <div className="flex h-full flex-col bg-bg">
      <div className="relative flex h-9 shrink-0 items-center gap-2 border-b border-border px-2.5">
        <Plus size={13} className="text-faint" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && suggestions[0]) add(suggestions[0].ticker);
            if (e.key === "Escape") setQuery("");
          }}
          placeholder="Add company to list"
          className="num h-full min-w-0 flex-1 bg-transparent text-[12px] text-ink outline-none placeholder:font-sans placeholder:text-faint"
        />
        <button
          type="button"
          onClick={() => setSort(sort === "list" ? "change" : "list")}
          className="shrink-0 rounded border border-border px-1.5 py-0.5 text-[10.5px] text-muted hover:text-ink"
          title="Sorting"
        >
          {sort === "list" ? "own order" : "change"}
        </button>
        {suggestions.length > 0 && (
          <div className="absolute left-2 right-2 top-9 z-20 overflow-hidden rounded-md border border-border-strong bg-surface shadow-[0_12px_32px_rgba(0,0,0,0.5)]">
            {suggestions.slice(0, 6).map((c) => (
              <button
                key={c.ticker}
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault();
                  add(c.ticker);
                }}
                className="flex w-full items-center gap-3 px-2.5 py-1.5 text-left text-[12px] text-muted hover:bg-surface-2 hover:text-ink"
              >
                <span className="num w-14 font-semibold text-ink">{c.ticker}</span>
                <span className="truncate">{c.name}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      <PanelBody pad={false}>
        {error ? (
          <div className="p-3">
            <ErrorNote error={error} />
          </div>
        ) : (
          <table className="w-full border-collapse text-[12px]">
            <thead className="sticky top-0 bg-surface text-[10px] uppercase tracking-[0.1em] text-faint">
              <tr>
                <th className="px-2.5 py-1.5 text-left font-semibold">Company</th>
                <th className="px-2 py-1.5 text-right font-semibold">Price</th>
                <th className="px-2 py-1.5 text-right font-semibold">Change</th>
                <th className="px-2 py-1.5 text-right font-semibold">Mkt cap</th>
                <th className="w-6" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr
                  key={r.ticker}
                  onClick={() => setPanelTicker(params, api, r.ticker)}
                  className={cn(
                    "group/row cursor-pointer border-b border-grid hover:bg-surface",
                    r.ticker === active && "bg-accent/[0.07]",
                  )}
                >
                  <td className="px-2.5 py-1.5">
                    <div className={cn("num font-semibold", r.ticker === active ? "text-accent" : "text-ink")}>{r.ticker}</div>
                    <div className="max-w-[180px] truncate text-[10.5px] text-faint">{r.name || (r.known ? "" : "not in database")}</div>
                  </td>
                  <td className="num px-2 py-1.5 text-right text-ink">{isPending ? "…" : formatPrice(r.price)}</td>
                  <td className={cn("num px-2 py-1.5 text-right", toneClass(r.change))}>
                    {r.change !== null && r.change > 0 ? "+" : ""}
                    {isPending ? "" : formatPct(r.change, 2)}
                  </td>
                  <td className="num px-2 py-1.5 text-right text-muted">{isPending ? "" : formatMoney(r.market_cap)}</td>
                  <td className="pr-1.5 text-right">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        remove(r.ticker);
                      }}
                      className="grid size-5 place-items-center rounded text-faint opacity-0 hover:bg-surface-2 hover:text-ink group-hover/row:opacity-100"
                      title="Remove from list"
                    >
                      <X size={11} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="px-2.5 py-2 text-[10.5px] text-faint">
          {updated && `Updated ${updated}, refreshes every ${watchlistRefresh} s. `}Click a row: linked panels switch company.
        </div>
        <div className="px-2.5">
          <SourceErrors errors={data?.errors} />
        </div>
      </PanelBody>
    </div>
  );
}
