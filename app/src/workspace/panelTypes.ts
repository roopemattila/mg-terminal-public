// Panel type information for the command line, menus and tabs.
// Source: panels/registry.ts.
import { PANELS } from "@/panels/registry";
import type { PanelDef } from "@/panels/types";

export type PanelType = PanelDef;

export const PANEL_TYPES: PanelType[] = PANELS;
export const PANEL_BY_ID: Record<string, PanelType> = Object.fromEntries(PANELS.map((p) => [p.id, p]));
export const PANEL_BY_CODE: Record<string, PanelType> = Object.fromEntries(PANELS.map((p) => [p.code, p]));
