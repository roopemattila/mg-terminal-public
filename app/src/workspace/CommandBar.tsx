import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Command } from "cmdk";
import { useQueryClient } from "@tanstack/react-query";
import { Building2, LayoutPanelLeft, Search } from "lucide-react";

import { prefetchCompany, useCompanies } from "@/api/hooks";
import { links, resolveTicker } from "./links";
import { rankCompanies } from "./search";
import { PANEL_BY_CODE, PANEL_TYPES, type PanelType } from "./panelTypes";
import { activeParams, addPanel, setActiveTicker } from "./actions";

const isTyping = (el: Element | null) =>
  !!el && ((el as HTMLElement).isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));

let opener: ((initial: string) => void) | null = null;
/** The top bar search button and other openers. */
export const openCommandBar = (initial = "") => opener?.(initial);

/**
 * Command line: "nvda" switches the company of the active panel (or its link group),
 * "nvda splc" opens a new separate panel (others do not change), "splc" opens the panel for the current company.
 *
 * A letter, / or Ctrl+K opens it anywhere. Letters that arrive before the
 * field has focus are added to the search - otherwise a quick "aapl" was cut off
 * at the first letter.
 */
export function CommandBar() {
  const { data: companies = [] } = useCompanies();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const openRef = useRef(false);

  opener = (initial: string) => {
    openRef.current = true;
    setValue(initial);
    setOpen(true);
  };
  const onClose = () => {
    openRef.current = false;
    setOpen(false);
    setValue("");
  };

  useLayoutEffect(() => {
    if (open) input.current?.focus();
  }, [open]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const plain = !e.ctrlKey && !e.metaKey && !e.altKey;
      if (openRef.current) {
        if (document.activeElement !== input.current && plain && e.key.length === 1) {
          e.preventDefault();
          setValue((v) => v + e.key);
          input.current?.focus();
        }
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        opener?.("");
        return;
      }
      if (!plain || isTyping(document.activeElement)) return;
      if (e.key === "/") {
        e.preventDefault();
        opener?.("");
      } else if (/^[a-zA-Z]$/.test(e.key)) {
        e.preventDefault();
        opener?.(e.key);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  const [first, second] = value.trim().replace(/^\/+/, "").toLowerCase().split(/\s+/);
  const typeFromSecond: PanelType | undefined = second ? PANEL_BY_CODE[second] : undefined;
  const matches = useMemo(() => (first ? rankCompanies(companies, first) : []), [companies, first]);
  const panelMatches = useMemo(
    () =>
      first && !second
        ? PANEL_TYPES.filter((p) => p.code.startsWith(first) || p.title.toLowerCase().includes(first))
        : [],
    [first, second],
  );

  if (!open) return null;

  const currentTicker = () => {
    const params = activeParams();
    return params ? resolveTicker(params, links.get()) : links.get().groups.red;
  };

  const chooseCompany = (ticker: string) => {
    onClose();
    prefetchCompany(client, ticker);
    if (typeFromSecond) {
      // "spcx gp" opens a new panel for the company without changing others: a different company
      // means an unlinked panel (linking is set from the tab's dot).
      const params = activeParams();
      const sameTicker = params?.link ? links.get().groups[params.link] === ticker : false;
      addPanel(typeFromSecond.id, { link: sameTicker ? params!.link : null, ticker });
    } else setActiveTicker(ticker);
  };

  const choosePanel = (type: PanelType) => {
    onClose();
    const params = activeParams();
    addPanel(type.id, { link: params?.link ?? null, ticker: currentTicker() });
  };

  return (
    <div
      className="fixed inset-0 z-[1000] flex items-start justify-center bg-black/55 pt-[14vh]"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <Command
        shouldFilter={false}
        loop
        className="w-[600px] max-w-[calc(100vw-32px)] overflow-hidden rounded-xl border border-border-strong bg-surface shadow-[0_24px_70px_rgba(0,0,0,0.65)]"
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            onClose();
          }
        }}
      >
        <div className="flex items-center gap-2.5 border-b border-border px-4">
          <Search size={15} className="shrink-0 text-faint" />
          <Command.Input
            ref={input}
            value={value}
            onValueChange={setValue}
            placeholder="Ticker, company name or panel - e.g. nvda, apple, nvda splc"
            className="num h-12 w-full bg-transparent text-[15px] text-ink outline-none placeholder:font-sans placeholder:text-[13px] placeholder:text-faint"
          />
          <kbd className="num rounded border border-border-strong px-1.5 py-0.5 text-[10px] text-faint">ESC</kbd>
        </div>
        <Command.List className="max-h-[380px] overflow-y-auto p-1.5">
          {first && matches.length === 0 && panelMatches.length === 0 && (
            <div className="px-3 py-3 text-[12px] text-faint">No matches</div>
          )}
          {matches.length > 0 && (
            <Command.Group
              heading={typeFromSecond ? `Open ${typeFromSecond.title} panel` : "Companies"}
              className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.12em] [&_[cmdk-group-heading]]:text-faint"
            >
              {matches.map((c) => (
                <Command.Item
                  key={c.ticker}
                  value={`c:${c.ticker}`}
                  onSelect={() => chooseCompany(c.ticker)}
                  className="flex cursor-pointer items-center gap-3 rounded-md border-l-2 border-transparent px-2.5 py-2 text-[13px] text-muted data-[selected=true]:border-accent data-[selected=true]:bg-accent/10"
                >
                  <Building2 size={14} className="shrink-0 text-faint" />
                  <span className="num w-16 shrink-0 font-semibold text-ink">{c.ticker}</span>
                  <span className="truncate">{c.name}</span>
                  {typeFromSecond && (
                    <span className="ml-auto shrink-0 text-[10px] uppercase tracking-[0.1em] text-faint">
                      {typeFromSecond.code}
                    </span>
                  )}
                </Command.Item>
              ))}
            </Command.Group>
          )}
          {panelMatches.length > 0 && (
            <Command.Group
              heading="New panel for the current company"
              className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.12em] [&_[cmdk-group-heading]]:text-faint"
            >
              {panelMatches.map((p) => (
                <Command.Item
                  key={p.id}
                  value={`p:${p.id}`}
                  onSelect={() => choosePanel(p)}
                  className="flex cursor-pointer items-center gap-3 rounded-md border-l-2 border-transparent px-2.5 py-2 text-[13px] text-muted data-[selected=true]:border-accent data-[selected=true]:bg-accent/10"
                >
                  <LayoutPanelLeft size={14} className="shrink-0 text-faint" />
                  <span className="num w-16 shrink-0 font-semibold uppercase text-ink">{p.code}</span>
                  <span>{p.title}</span>
                  <span className="ml-auto truncate text-[11px] text-faint">{p.description}</span>
                </Command.Item>
              ))}
            </Command.Group>
          )}
          {!first && (
            <div className="space-y-1.5 px-3 py-3 text-[12px] text-faint">
              <div>
                <span className="num text-muted">nvda</span> switches the company of the active panel and its link group
              </div>
              <div>
                <span className="num text-muted">nvda splc</span> opens a new separate panel (others do not change):{" "}
                {PANEL_TYPES.map((p) => `${p.code} ${p.title.toLowerCase()}`).join(" · ")}
              </div>
            </div>
          )}
        </Command.List>
      </Command>
    </div>
  );
}
