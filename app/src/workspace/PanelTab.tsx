import type { IDockviewPanelHeaderProps } from "dockview-react";
import { X } from "lucide-react";

import { cn } from "@/lib/utils";
import { LINK_LABEL, nextLink, resolveTicker, useLinks, type PanelParams } from "./links";
import { PANEL_BY_ID } from "./panelTypes";

const DOT: Record<string, string> = {
  red: "bg-group-red",
  blue: "bg-group-blue",
  green: "bg-group-green",
  amber: "bg-group-amber",
};

/** Panel tab: link colour (a click switches it), title, company, close. */
export function PanelTab({ api, params }: IDockviewPanelHeaderProps<PanelParams>) {
  const state = useLinks();
  const ticker = resolveTicker(params, state);
  const type = PANEL_BY_ID[api.component];

  const cycleLink = (e: React.MouseEvent) => {
    e.stopPropagation();
    const link = nextLink(params.link);
    // Linked -> unlinked: the panel keeps its current company.
    api.updateParameters({ ...params, link, ticker });
  };

  return (
    <div className="group/tab flex h-full items-center gap-2 pl-2.5 pr-1.5 select-none">
      <button
        type="button"
        onMouseDown={(e) => e.stopPropagation()}
        onClick={cycleLink}
        title={params.link ? `Link: ${LINK_LABEL[params.link]} (click to change)` : "Not linked (click to link)"}
        className={cn(
          "size-2.5 shrink-0 rounded-full ring-1 ring-inset transition",
          params.link ? cn(DOT[params.link], "ring-black/20") : "bg-transparent ring-faint",
        )}
      />
      <span className="text-[12px] font-medium">{type?.title ?? api.title}</span>
      <span className="num text-[11px] text-muted">{ticker}</span>
      <button
        type="button"
        onMouseDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          api.close();
        }}
        className="ml-0.5 grid size-5 place-items-center rounded text-faint opacity-0 transition group-hover/tab:opacity-100 hover:bg-surface-2 hover:text-ink"
        title="Close panel"
      >
        <X size={12} />
      </button>
    </div>
  );
}
