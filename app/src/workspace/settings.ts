// User settings (browser storage in Electron's userData folder).
import { useSyncExternalStore } from "react";

export interface Settings {
  defaultTicker: string;       // company for a new workspace and templates
  watchlistRefresh: number;    // seconds
  confirmClose: boolean;       // ask before Ctrl+W closes a panel
}

const KEY = "mgt-settings";
const DEFAULTS: Settings = { defaultTicker: "NVDA", watchlistRefresh: 60, confirmClose: false };

function read(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

let state: Settings = read();
const listeners = new Set<() => void>();

export const settings = {
  get: () => state,
  set(patch: Partial<Settings>) {
    state = { ...state, ...patch };
    try {
      localStorage.setItem(KEY, JSON.stringify(state));
    } catch {
      // storage blocked: the setting applies for this session
    }
    listeners.forEach((l) => l());
  },
  subscribe(l: () => void) {
    listeners.add(l);
    return () => {
      listeners.delete(l);
    };
  },
};

export const useSettings = () => useSyncExternalStore(settings.subscribe, settings.get);
