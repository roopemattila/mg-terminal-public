// Link groups (as in professional terminals): panels of the same colour follow the same
// company. An unlinked panel keeps its own ticker in its parameters.
import { useSyncExternalStore } from "react";

export const LINK_COLORS = ["red", "blue", "green", "amber"] as const;
export type LinkColor = (typeof LINK_COLORS)[number];

export const LINK_LABEL: Record<LinkColor, string> = {
  red: "Red",
  blue: "Blue",
  green: "Green",
  amber: "Amber",
};

export interface PanelParams {
  link: LinkColor | null;
  ticker: string;
  [key: string]: unknown;
}

export interface LinkState {
  groups: Record<LinkColor, string>;
  activePanelId: string | null;
}

let state: LinkState = {
  groups: { red: "NVDA", blue: "AAPL", green: "MSFT", amber: "AMZN" },
  activePanelId: null,
};
const listeners = new Set<() => void>();

function emit(next: LinkState) {
  state = next;
  listeners.forEach((l) => l());
}

export const links = {
  get: () => state,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  setGroup(color: LinkColor, ticker: string) {
    if (state.groups[color] === ticker) return;
    emit({ ...state, groups: { ...state.groups, [color]: ticker } });
  },
  setGroups(groups: Partial<Record<LinkColor, string>>) {
    emit({ ...state, groups: { ...state.groups, ...groups } });
  },
  setActivePanel(id: string | null) {
    if (state.activePanelId === id) return;
    emit({ ...state, activePanelId: id });
  },
};

export function useLinks(): LinkState {
  return useSyncExternalStore(links.subscribe, links.get);
}

/** The company shown by a panel: the group's company or the panel's own. */
export function resolveTicker(params: PanelParams, s: LinkState): string {
  return params.link ? s.groups[params.link] : params.ticker;
}

export function nextLink(current: LinkColor | null): LinkColor | null {
  if (current === null) return LINK_COLORS[0];
  const i = LINK_COLORS.indexOf(current);
  return i === LINK_COLORS.length - 1 ? null : LINK_COLORS[i + 1];
}
