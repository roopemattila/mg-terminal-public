// Connection to the Python backend. In Electron the address and token come from preload
// (window.mgt); in browser development the default is 127.0.0.1:8765 without a token.

export interface MgtBridge {
  apiBase: string;
  token: string;
  loadWorkspace: () => Promise<unknown>;
  saveWorkspace: (data: unknown) => Promise<boolean>;
  /** In the installed app: the project's build, Python or database changed. */
  onUpdateAvailable?: (callback: () => void) => () => void;
  applyUpdate?: () => Promise<boolean>;
}

declare global {
  interface Window {
    mgt?: MgtBridge;
  }
}

export const bridge: MgtBridge | undefined = window.mgt;
const API_BASE: string = bridge?.apiBase ?? import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8765";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function apiGet<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const url = new URL(API_BASE + path);
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined) url.searchParams.set(k, String(v));
  }
  const headers: Record<string, string> = {};
  if (bridge?.token) headers["X-MGT-Token"] = bridge.token;
  const res = await fetch(url, { headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      // not a JSON response
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}
