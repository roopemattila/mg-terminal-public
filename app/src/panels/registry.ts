// All panel types. The groups (core, fin, chain, market) are developed in their own
// folders, so parallel work does not touch the same file.
import { chainPanels } from "./chain";
import { corePanels } from "./core";
import { finPanels } from "./fin";
import { marketPanels } from "./market";
import type { PanelDef } from "./types";

function merge(...groups: PanelDef[][]): PanelDef[] {
  const out = new Map<string, PanelDef>();
  for (const def of groups.flat()) out.set(def.id, def); // a later one replaces (e.g. own network)
  return [...out.values()];
}

export const PANELS: PanelDef[] = merge(corePanels, finPanels, chainPanels, marketPanels);
export const PANEL_COMPONENTS = Object.fromEntries(PANELS.map((p) => [p.id, p.component]));
