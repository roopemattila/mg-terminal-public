// Pure helpers for the market panels (testable without React).
import { formatPct } from "@/lib/format";

const RED = [0xda, 0x36, 0x33];
const MID = [0x30, 0x36, 0x3d];
const GREEN = [0x2e, 0xa0, 0x43];

/** Day change colour for the heat map: -3% red, 0 grey, +3% green (as in the old Streamlit view). */
export function changeColor(change: number | null | undefined, limit = 0.03): string {
  if (typeof change !== "number" || !Number.isFinite(change)) return "#1a202b";
  const x = Math.max(-1, Math.min(1, change / limit));
  const to = x >= 0 ? GREEN : RED;
  const a = Math.abs(x);
  const mix = MID.map((m, i) => Math.round(m + (to[i] - m) * a));
  return "#" + mix.map((v) => v.toString(16).padStart(2, "0")).join("");
}

/** Signed percentage: "+1.2%", "-0.4%". */
export function signedPct(value: number | null | undefined, decimals = 1): string {
  const text = formatPct(value, decimals);
  return typeof value === "number" && value > 0 ? `+${text}` : text;
}

/** Filter value from parameters: empty/invalid = no condition. Commas are thousands separators. */
export function parseFilter(text: string): number | undefined {
  const cleaned = text.trim().replace(/[\s,]/g, "");
  if (!cleaned) return undefined;
  const value = Number(cleaned);
  return Number.isFinite(value) ? value : undefined;
}
