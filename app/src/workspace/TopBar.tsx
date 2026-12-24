import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { Download, FileText, HelpCircle, LayoutGrid, LayoutTemplate, Loader2, Plus, RotateCcw, Save, Search, Settings, Trash2 } from "lucide-react";

import { useHeader, useReviewQueue } from "@/api/hooks";
import { cn } from "@/lib/utils";
import { AlertsBell } from "./AlertsBell";
import { activeParams, addPanel, defaultLayout, getDockApi, namedWorkspaces } from "./actions";
import { resolveTicker, useLinks, type PanelParams } from "./links";
import { PANEL_TYPES } from "./panelTypes";
import { settings } from "./settings";
import { applyTemplate, TEMPLATES } from "./templates";

/** The active panel's company: ticker, name and quote line. */
function QuoteStrip({ ticker }: { ticker: string }) {
  const { data } = useHeader(ticker);
  const change = data?.quote.find((q) => q.key === "day_change")?.value ?? null;
  return (
    <div className="flex min-w-0 items-center gap-4 overflow-hidden">
      <div className="min-w-0 shrink-0">
        <div className="flex items-baseline gap-2">
          <span className="num text-[15px] font-semibold tracking-tight">{ticker}</span>
          {data?.exchange && (
            <span className="num rounded border border-accent/35 bg-accent/10 px-1 text-[9.5px] font-semibold tracking-wider text-accent">
              {data.exchange.split(",")[0].trim()}
            </span>
          )}
        </div>
        <div className="max-w-[220px] truncate text-[11px] text-muted">{data?.name ?? ""}</div>
      </div>
      <div className="flex min-w-0 items-stretch overflow-hidden">
        {(data?.quote ?? []).map((q, i) => (
          <div key={q.key} className={cn("flex shrink-0 flex-col justify-center px-3", i > 0 && "border-l border-border")}>
            <span
              className={cn(
                "num whitespace-nowrap text-[13px] font-medium",
                q.key === "day_change" && change !== null && (change >= 0 ? "text-up" : "text-down"),
                i === 0 && "text-[15px] font-semibold",
              )}
            >
              {q.text}
            </span>
            <span className="whitespace-nowrap text-[9px] uppercase tracking-[0.1em] text-faint">{q.label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function Menu({ label, icon, children, width = 280 }: { label: string; icon: ReactNode; children: (close: () => void) => ReactNode; width?: number }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);
  return (
    <div ref={ref} className="no-drag relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className={cn(
          "flex h-7 items-center gap-1.5 whitespace-nowrap rounded-md border px-2.5 text-[12px] transition",
          open ? "border-border-strong bg-surface-2 text-ink" : "border-border bg-surface text-muted hover:border-border-strong hover:text-ink",
        )}
      >
        {icon} {label}
      </button>
      {open && (
        <div
          className="absolute right-0 top-8 z-50 max-h-[70vh] overflow-y-auto rounded-lg border border-border-strong bg-surface py-1 shadow-[0_16px_48px_rgba(0,0,0,0.55)]"
          style={{ width }}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

const itemClass = "flex w-full items-center gap-3 px-3 py-1.5 text-left text-[12.5px] text-muted hover:bg-surface-2 hover:text-ink";
const headClass = "px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-faint";

function WorkspaceMenu() {
  const named = useSyncExternalStore(namedWorkspaces.subscribe, namedWorkspaces.snapshot);
  const [name, setName] = useState("");
  return (
    <Menu label="Workspace" icon={<LayoutTemplate size={13} />} width={300}>
      {(close) => (
        <>
          <div className={headClass}>Templates</div>
          {TEMPLATES.map((t) => (
            <button
              key={t.id}
              type="button"
              className={itemClass}
              onClick={() => {
                close();
                const api = getDockApi();
                if (api) applyTemplate(api, t, settings.get().defaultTicker);
              }}
            >
              <LayoutTemplate size={13} className="shrink-0 text-faint" />
              <span className="flex-1">
                <span className="block text-ink">{t.title}</span>
                <span className="block text-[11px] text-faint">{t.description}</span>
              </span>
            </button>
          ))}
          <div className="my-1 border-t border-border" />
          <div className={headClass}>Saved</div>
          {named.length === 0 && <div className="px-3 py-1 text-[11.5px] text-faint">No saved workspaces</div>}
          {named.map((w) => (
            <div key={w.name} className="group/w flex items-center">
              <button
                type="button"
                className={itemClass}
                onClick={() => {
                  close();
                  namedWorkspaces.load(w.name);
                }}
              >
                <LayoutGrid size={13} className="shrink-0 text-faint" />
                <span className="flex-1 truncate">{w.name}</span>
              </button>
              <button
                type="button"
                onClick={() => namedWorkspaces.remove(w.name)}
                className="mr-2 grid size-6 shrink-0 place-items-center rounded text-faint opacity-0 hover:bg-surface-2 hover:text-down group-hover/w:opacity-100"
                title="Delete"
              >
                <Trash2 size={12} />
              </button>
            </div>
          ))}
          <form
            className="flex items-center gap-2 px-3 py-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!name.trim()) return;
              namedWorkspaces.save(name.trim());
              setName("");
            }}
          >
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Save current as"
              className="h-7 min-w-0 flex-1 rounded-md border border-border bg-bg px-2 text-[12px] text-ink outline-none placeholder:text-faint focus:border-accent"
            />
            <button type="submit" className="grid size-7 place-items-center rounded-md border border-border text-muted hover:text-ink" title="Save">
              <Save size={13} />
            </button>
          </form>
          <div className="my-1 border-t border-border" />
          <button
            type="button"
            className={itemClass}
            onClick={() => {
              close();
              const api = getDockApi();
              if (api) defaultLayout(api);
            }}
          >
            <RotateCcw size={13} className="text-faint" /> Restore default layout
          </button>
        </>
      )}
    </Menu>
  );
}

function PanelMenu({ ticker }: { ticker: string }) {
  const groups = [...new Set(PANEL_TYPES.map((p) => p.group))];
  return (
    <Menu label="Panel" icon={<Plus size={13} />} width={290}>
      {(close) =>
        groups.map((g) => (
          <div key={g}>
            <div className={headClass}>{g}</div>
            {PANEL_TYPES.filter((p) => p.group === g).map((p) => (
              <button
                key={p.id}
                type="button"
                className={itemClass}
                onClick={() => {
                  close();
                  const active = activeParams();
                  addPanel(p.id, { link: active?.link ?? "red", ticker });
                }}
              >
                <LayoutGrid size={13} className="shrink-0 text-faint" />
                <span className="flex-1 truncate">{p.title}</span>
                <span className="num text-[10px] uppercase text-faint">{p.code}</span>
              </button>
            ))}
          </div>
        ))
      }
    </Menu>
  );
}

/** New filings: queued to read or to review (scripts/auto_update.ps1). */
function ReviewBadge() {
  const { data } = useReviewQueue();
  if (!data || (data.pending.length === 0 && data.review.length === 0)) return null;
  const parts = [
    data.pending.length ? `${data.pending.length} to read` : "",
    data.review.length ? `${data.review.length} to review` : "",
  ].filter(Boolean);
  const title = [
    data.pending.length ? `To read: ${data.pending.join(", ")}` : "",
    data.review.length ? `The checker rejected a row: ${data.review.join(", ")}` : "",
    "Automatic reading: scripts/auto_update.ps1",
  ].filter(Boolean).join("\n");
  return (
    <span title={title} className="no-drag flex h-7 items-center gap-1.5 whitespace-nowrap rounded-md border border-border px-2.5 text-[12px] text-muted">
      <FileText size={13} />
      Filings: {parts.join(", ")}
    </span>
  );
}

export function TopBar({
  onSearch,
  onHelp,
  onSettings,
  update = "idle",
  onUpdate,
}: {
  onSearch: () => void;
  onHelp: () => void;
  onSettings: () => void;
  update?: "idle" | "available" | "applying";
  onUpdate?: () => void;
}) {
  const state = useLinks();
  const panel = getDockApi()?.getPanel(state.activePanelId ?? "");
  const params = (panel?.params as PanelParams | undefined) ?? null;
  const ticker = params ? resolveTicker(params, state) : state.groups.red;

  return (
    <header className="drag flex h-[38px] shrink-0 items-center gap-4 border-b border-border bg-bg pl-3 pr-[150px]">
      <div className="flex shrink-0 items-center gap-2">
        <div className="num grid size-6 place-items-center rounded-md bg-accent text-[10px] font-bold text-black">MG</div>
        <span className="num text-[11.5px] font-semibold tracking-[0.12em] text-ink">MG TERMINAL</span>
      </div>
      <div className="h-5 w-px shrink-0 bg-border" />
      <QuoteStrip ticker={ticker} />
      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        <ReviewBadge />
        <AlertsBell />
        {update !== "idle" && (
          <button
            type="button"
            onClick={onUpdate}
            disabled={update === "applying"}
            title="New version in the project folder: reload the UI and restart the backend. The workspace is kept."
            className="no-drag flex h-7 items-center gap-1.5 whitespace-nowrap rounded-md border border-accent/50 bg-accent/15 px-2.5 text-[12px] font-medium text-accent transition hover:bg-accent/25 disabled:opacity-70"
          >
            {update === "applying" ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}
            {update === "applying" ? "Updating…" : "Update available"}
          </button>
        )}
        <button
          type="button"
          onClick={onSearch}
          className="no-drag flex h-7 w-56 items-center gap-2 whitespace-nowrap rounded-md border border-border bg-surface px-2.5 text-[12px] text-faint transition hover:border-border-strong hover:text-muted"
        >
          <Search size={13} />
          Search company or panel
          <kbd className="num ml-auto whitespace-nowrap rounded border border-border-strong px-1 text-[10px]">Ctrl K</kbd>
        </button>
        <PanelMenu ticker={ticker} />
        <WorkspaceMenu />
        <button type="button" onClick={onSettings} title="Settings (Ctrl ,)" className="no-drag grid size-7 place-items-center rounded-md border border-border bg-surface text-muted hover:border-border-strong hover:text-ink">
          <Settings size={13} />
        </button>
        <button type="button" onClick={onHelp} title="Keyboard shortcuts (?)" className="no-drag grid size-7 place-items-center rounded-md border border-border bg-surface text-muted hover:border-border-strong hover:text-ink">
          <HelpCircle size={13} />
        </button>
      </div>
    </header>
  );
}
