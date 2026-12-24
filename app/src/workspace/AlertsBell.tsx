import { useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react";

import { useAlerts } from "@/api/hooks";
import { cn, fmtDate } from "@/lib/utils";
import { DEFAULT_LIST } from "@/panels/core/WatchlistPanel";
import { getDockApi, setActiveTicker } from "./actions";
import { useLinks } from "./links";

const SEEN_KEY = "mgt.alerts.seen";

function loadSeen(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(SEEN_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

/** Watched: companies on all open watchlists and the red group's company. */
function watchedTickers(red: string): string[] {
  const panels = getDockApi()?.panels ?? [];
  const lists = panels
    .filter((p) => p.api.component === "watch")
    .flatMap((p) => ((p.params as { tickers?: string[] } | undefined)?.tickers ?? DEFAULT_LIST));
  return [...lists, red].filter(Boolean);
}

/** Top bar bell: recent 8-Ks, insider purchases and newly read filings. */
export function AlertsBell() {
  const state = useLinks();
  const { data } = useAlerts(watchedTickers(state.groups.red));
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(loadSeen);
  const box = useRef<HTMLDivElement>(null);
  const alerts = data?.alerts ?? [];
  const unseen = alerts.filter((a) => !seen.has(a.id)).length;

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const markSeen = () => {
    const next = new Set([...seen, ...alerts.map((a) => a.id)]);
    setSeen(next);
    try {
      localStorage.setItem(SEEN_KEY, JSON.stringify([...next].slice(-500)));
    } catch {
      /* browser storage blocked: the marking lasts only for the session */
    }
  };

  return (
    <div ref={box} className="no-drag relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        title={`Alerts (${data?.tickers ?? 0} watched companies)`}
        className="relative grid size-7 place-items-center rounded-md border border-border bg-surface text-muted hover:border-border-strong hover:text-ink"
      >
        <Bell size={14} />
        {unseen > 0 && (
          <span className="num absolute -right-1 -top-1 grid min-w-4 place-items-center rounded-full bg-accent px-1 text-[9.5px] font-bold text-black">
            {unseen}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 top-9 z-[900] w-[380px] overflow-hidden rounded-lg border border-border-strong bg-surface shadow-[0_16px_48px_rgba(0,0,0,0.55)]">
          <div className="flex items-center justify-between border-b border-border px-3 py-2">
            <span className="text-[11.5px] font-semibold uppercase tracking-[0.08em] text-muted">Alerts</span>
            {unseen > 0 && (
              <button type="button" onClick={markSeen} className="text-[11.5px] text-link hover:underline">
                Mark as read
              </button>
            )}
          </div>
          {alerts.length === 0 ? (
            <p className="px-3 py-3 text-[12px] text-faint">No new events for watched companies.</p>
          ) : (
            <ul className="max-h-[420px] divide-y divide-border overflow-auto">
              {alerts.map((a) => (
                <li key={a.id} className={cn("px-3 py-2", !seen.has(a.id) && "bg-accent/5")}>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => { setActiveTicker(a.ticker); setOpen(false); }}
                      className="num text-[12px] font-semibold text-ink hover:text-accent">
                      {a.ticker}
                    </button>
                    <span className="rounded border border-border bg-surface-2 px-1.5 py-px text-[10.5px] text-muted">{a.kind}</span>
                    <span className="num ml-auto text-[11px] text-faint">{fmtDate(a.date)}</span>
                  </div>
                  <div className="mt-0.5 text-[11.5px] text-muted">
                    {a.url ? (
                      <a href={a.url} target="_blank" rel="noreferrer" className="hover:text-link hover:underline">{a.title}</a>
                    ) : (
                      a.title
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
