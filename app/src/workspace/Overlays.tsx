import { useEffect, useState, type ReactNode } from "react";
import { X } from "lucide-react";

import { PANEL_TYPES } from "./panelTypes";
import { settings, useSettings } from "./settings";
import { getDockApi } from "./actions";

/** Keyboard shortcuts. CommandBar handles the command line letters. */
export const KEYS: [string, string][] = [
  ["A-Z or /", "Command line: ticker, company name or panel code"],
  ["Ctrl K", "Command line"],
  ["Ctrl W", "Close the active panel"],
  ["Ctrl M", "Maximize the active group / restore"],
  ["Ctrl Tab", "Next panel"],
  ["Ctrl Shift Tab", "Previous panel"],
  ["Ctrl ,", "Settings"],
  ["?", "This help"],
  ["Esc", "Close the window"],
];

function Modal({ title, onClose, children, width = 560 }: { title: string; onClose: () => void; children: ReactNode; width?: number }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[1000] grid place-items-center bg-black/60" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        className="max-h-[80vh] overflow-hidden rounded-xl border border-border-strong bg-surface shadow-[0_24px_70px_rgba(0,0,0,0.65)]"
        style={{ width, maxWidth: "calc(100vw - 32px)" }}
      >
        <div className="flex items-center justify-between border-b border-border px-4 py-3">
          <h2 className="text-[13px] font-semibold">{title}</h2>
          <button type="button" onClick={onClose} className="grid size-6 place-items-center rounded text-faint hover:bg-surface-2 hover:text-ink">
            <X size={14} />
          </button>
        </div>
        <div className="max-h-[calc(80vh-48px)] overflow-y-auto p-4">{children}</div>
      </div>
    </div>
  );
}

export function HelpOverlay({ onClose }: { onClose: () => void }) {
  const groups = [...new Set(PANEL_TYPES.map((p) => p.group))];
  return (
    <Modal title="Keyboard shortcuts and panels" onClose={onClose} width={680}>
      <div className="grid grid-cols-2 gap-6">
        <section>
          <h3 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-faint">Keys</h3>
          {KEYS.map(([k, v]) => (
            <div key={k} className="flex items-center gap-3 border-t border-border py-1.5 text-[12px] text-muted first:border-t-0">
              <kbd className="num min-w-[92px] text-[11px] text-ink">{k}</kbd>
              {v}
            </div>
          ))}
          <p className="mt-3 text-[11.5px] leading-relaxed text-faint">
            Command line: <span className="num text-muted">nvda</span> switches the active panel&apos;s company,{" "}
            <span className="num text-muted">nvda fa</span> opens a new panel. The colour dot on a tab switches the
            link group: panels of the same colour follow the same company.
          </p>
        </section>
        <section>
          <h3 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-faint">Panels (code)</h3>
          {groups.map((g) => (
            <div key={g} className="mb-2">
              <div className="mb-1 text-[11px] font-medium text-muted">{g}</div>
              {PANEL_TYPES.filter((p) => p.group === g).map((p) => (
                <div key={p.id} className="flex gap-3 py-0.5 text-[12px] text-muted">
                  <span className="num w-12 font-semibold uppercase text-ink">{p.code}</span>
                  {p.title}
                </div>
              ))}
            </div>
          ))}
        </section>
      </div>
    </Modal>
  );
}

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const s = useSettings();
  const [ticker, setTicker] = useState(s.defaultTicker);
  const row = "flex items-center justify-between gap-6 border-t border-border py-3 first:border-t-0";
  return (
    <Modal title="Settings" onClose={onClose}>
      <div className={row}>
        <div>
          <div className="text-[12.5px] text-ink">Default company</div>
          <div className="text-[11px] text-faint">Workspace templates and the default layout open for this company</div>
        </div>
        <input
          value={ticker}
          onChange={(e) => setTicker(e.target.value.toUpperCase())}
          onBlur={() => ticker.trim() && settings.set({ defaultTicker: ticker.trim() })}
          className="num h-8 w-24 rounded-md border border-border-strong bg-bg px-2 text-[12px] uppercase text-ink outline-none focus:border-accent"
        />
      </div>
      <div className={row}>
        <div>
          <div className="text-[12.5px] text-ink">Watchlist refresh interval</div>
          <div className="text-[11px] text-faint">Prices are fetched from Yahoo; a shorter interval adds more load</div>
        </div>
        <select
          value={s.watchlistRefresh}
          onChange={(e) => settings.set({ watchlistRefresh: Number(e.target.value) })}
          className="h-8 rounded-md border border-border-strong bg-bg px-2 text-[12px] text-ink outline-none"
        >
          {[30, 60, 120, 300].map((v) => (
            <option key={v} value={v}>
              {v < 60 ? `${v} s` : `${v / 60} min`}
            </option>
          ))}
        </select>
      </div>
      <div className={row}>
        <div>
          <div className="text-[12.5px] text-ink">Confirm closing a panel</div>
          <div className="text-[11px] text-faint">Ask before Ctrl+W closes a panel</div>
        </div>
        <input
          type="checkbox"
          checked={s.confirmClose}
          onChange={(e) => settings.set({ confirmClose: e.target.checked })}
          className="size-4 accent-[var(--color-accent)]"
        />
      </div>
      <div className="mt-2 border-t border-border pt-3 text-[11px] leading-relaxed text-faint">
        MG Terminal - data: SEC EDGAR (10-K, XBRL, 8-K, Form 4, 13F), Yahoo Finance, TradingView. The workspace is saved
        automatically.
      </div>
    </Modal>
  );
}

/** Global keyboard shortcuts (panel management). */
export function useWorkspaceShortcuts(open: { help: () => void; settings: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const api = getDockApi();
      const ctrl = e.ctrlKey || e.metaKey;
      const typing = (() => {
        const el = document.activeElement as HTMLElement | null;
        return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
      })();
      if (e.key === "?" && !ctrl && !typing) {
        e.preventDefault();
        open.help();
      } else if (ctrl && e.key === ",") {
        e.preventDefault();
        open.settings();
      } else if (ctrl && e.key.toLowerCase() === "w" && api?.activePanel) {
        e.preventDefault();
        if (!settings.get().confirmClose || window.confirm(`Close panel ${api.activePanel.title}?`)) {
          api.activePanel.api.close();
        }
      } else if (ctrl && e.key.toLowerCase() === "m" && api?.activePanel) {
        e.preventDefault();
        if (api.hasMaximizedGroup()) api.exitMaximizedGroup();
        else api.maximizeGroup(api.activePanel);
      } else if (ctrl && e.key === "Tab" && api) {
        e.preventDefault();
        const panels = api.panels;
        if (!panels.length) return;
        const i = Math.max(0, panels.findIndex((p) => p.id === api.activePanel?.id));
        const next = panels[(i + (e.shiftKey ? -1 : 1) + panels.length) % panels.length];
        next.api.setActive();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open]);
}
