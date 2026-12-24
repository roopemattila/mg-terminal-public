// Workspace actions used by the command line and the top bar: adding a panel,
// switching the active panel's company, saving and the default layout.
import type { DockviewApi } from "dockview-react";

import { bridge } from "@/api/client";
import { links, type LinkColor, type PanelParams } from "./links";
import { PANEL_BY_ID } from "./panelTypes";
import { settings } from "./settings";

let api: DockviewApi | null = null;
export const setDockApi = (next: DockviewApi | null) => {
  api = next;
};
export const getDockApi = () => api;

const SAVE_KEY = "mgt-workspace";
const VERSION = 1;

interface Snapshot {
  layout: unknown;
  groups: Record<LinkColor, string>;
}

interface SavedWorkspace extends Snapshot {
  version: number;
  /** User-named workspaces (the Workspace menu). */
  named?: Record<string, Snapshot & { saved: string }>;
}

let named: NonNullable<SavedWorkspace["named"]> = {};
const namedListeners = new Set<() => void>();
// A stable list for useSyncExternalStore: a new array only after a change.
let namedList: { name: string; saved: string }[] = [];
const emitNamed = () => {
  namedList = Object.entries(named).map(([name, w]) => ({ name, saved: w.saved }));
  namedListeners.forEach((l) => l());
};

export const namedWorkspaces = {
  snapshot: () => namedList,
  subscribe(l: () => void) {
    namedListeners.add(l);
    return () => {
      namedListeners.delete(l);
    };
  },
  save(name: string) {
    if (!api) return;
    named = { ...named, [name]: { layout: api.toJSON(), groups: links.get().groups, saved: new Date().toISOString() } };
    emitNamed();
    scheduleSave();
  },
  load(name: string) {
    const w = named[name];
    if (!api || !w) return;
    links.setGroups(w.groups);
    api.fromJSON(w.layout as Parameters<DockviewApi["fromJSON"]>[0]);
  },
  remove(name: string) {
    const { [name]: _, ...rest } = named;
    named = rest;
    emitNamed();
    scheduleSave();
  },
};

let counter = 0;
const newId = (type: string) => `${type}-${Date.now().toString(36)}-${(counter++).toString(36)}`;

export function addPanel(type: string, params: PanelParams, nearId?: string | null) {
  if (!api) return;
  const near = nearId ? api.getPanel(nearId) : api.activePanel;
  const panel = api.addPanel({
    id: newId(type),
    component: type,
    title: PANEL_BY_ID[type]?.title ?? type,
    params,
    ...(near ? { position: { referencePanel: near.id, direction: "right" as const } } : {}),
  });
  panel.api.setActive();
}

/** Command line "nvda": the company of the active panel (or its group) changes. */
export function setActiveTicker(ticker: string) {
  const panel = api?.activePanel;
  if (!panel) {
    links.setGroup("red", ticker);
    return;
  }
  const params = panel.params as PanelParams;
  if (params.link) links.setGroup(params.link, ticker);
  else panel.api.updateParameters({ ...params, ticker });
}

export function activeParams(): PanelParams | null {
  return (api?.activePanel?.params as PanelParams | undefined) ?? null;
}

export function defaultLayout(target: DockviewApi) {
  target.clear();
  const ticker = settings.get().defaultTicker;
  links.setGroup("red", ticker);
  const red: PanelParams = { link: "red", ticker };
  const chart = target.addPanel({ id: newId("chart"), component: "chart", title: "Price", params: red });
  const metrics = target.addPanel({
    id: newId("metrics"),
    component: "metrics",
    title: "Key metrics",
    params: red,
    position: { referencePanel: chart.id, direction: "right" },
    initialWidth: 520,
  });
  const news = target.addPanel({
    id: newId("news"),
    component: "news",
    title: "News",
    params: red,
    position: { referencePanel: metrics.id, direction: "below" },
  });
  target.addPanel({
    id: newId("filings"),
    component: "filings",
    title: "Filings",
    params: red,
    position: { referencePanel: news.id, direction: "within" },
  });
  target.addPanel({
    id: newId("network"),
    component: "network",
    title: "Supply chain",
    params: red,
    position: { referencePanel: chart.id, direction: "below" },
    initialHeight: 420,
  });
  chart.api.setActive();
}

export async function loadSaved(): Promise<SavedWorkspace | null> {
  try {
    const raw = bridge ? await bridge.loadWorkspace() : JSON.parse(localStorage.getItem(SAVE_KEY) ?? "null");
    const saved = raw as SavedWorkspace | null;
    if (!saved || saved.version !== VERSION) return null;
    named = saved.named ?? {};
    emitNamed();
    return saved;
  } catch {
    return null;
  }
}

let timer: ReturnType<typeof setTimeout> | undefined;
export function scheduleSave() {
  clearTimeout(timer);
  timer = setTimeout(() => {
    if (!api) return;
    const data: SavedWorkspace = { version: VERSION, layout: api.toJSON(), groups: links.get().groups, named };
    if (bridge) void bridge.saveWorkspace(data);
    else {
      try {
        localStorage.setItem(SAVE_KEY, JSON.stringify(data));
      } catch {
        // browser storage blocked: the layout is not saved, the app still works
      }
    }
  }, 400);
}
