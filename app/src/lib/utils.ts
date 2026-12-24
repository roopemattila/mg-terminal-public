import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** ISO date without the time part: "2026-08-26". */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  return iso.slice(0, 10);
}

/** Local date and time: "2026-08-26 14:05". */
export function fmtDateTime(epochSeconds: number | null | undefined): string {
  if (!epochSeconds) return "";
  const t = new Date(epochSeconds * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())} ${pad(t.getHours())}:${pad(t.getMinutes())}`;
}
