// English number formatting, the same output as Python's ui/finance.py format_*.
// Tables need the raw value for sorting, so formatting is also done
// here. A missing value = "–".

const DASH = "–";
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** Python's f"{x:,.Nf}": comma as the thousands separator, dot as the decimal point. */
function grouped(value: number, decimals: number): string {
  const fixed = Math.abs(value).toFixed(decimals);
  const [int, dec] = fixed.split(".");
  const withCommas = int.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return (value < 0 ? "-" : "") + withCommas + (dec !== undefined ? "." + dec : "");
}

export function formatMoney(value: number | null | undefined): string {
  if (!isNum(value)) return DASH;
  const m = Math.abs(value);
  if (m >= 1e12) return `${grouped(value / 1e12, 2)}T`;
  if (m >= 1e9) return `${grouped(value / 1e9, 1)}B`;
  if (m >= 1e6) return `${grouped(value / 1e6, 0)}M`;
  return grouped(value, 0);
}

export function formatPct(value: number | null | undefined, decimals = 1): string {
  if (!isNum(value)) return DASH;
  return `${grouped(value * 100, decimals)}%`;
}

export function formatMultiple(value: number | null | undefined): string {
  if (!isNum(value)) return DASH;
  return `${grouped(value, 1)}x`;
}

export function formatPrice(value: number | null | undefined): string {
  if (!isNum(value)) return DASH;
  return `${value < 0 ? "-" : ""}$${grouped(Math.abs(value), 2)}`;
}

export function formatNumber(value: number | null | undefined, decimals = 0): string {
  if (!isNum(value)) return DASH;
  return grouped(value, decimals);
}

export type FormatKind = "money" | "pct" | "multiple" | "price" | "int" | "num" | "text" | "date";

export function formatValue(value: unknown, kind: FormatKind): string {
  if (value === null || value === undefined || value === "") return DASH;
  switch (kind) {
    case "money":
      return formatMoney(value as number);
    case "pct":
      return formatPct(value as number);
    case "multiple":
      return formatMultiple(value as number);
    case "price":
      return formatPrice(value as number);
    case "int":
      return formatNumber(value as number, 0);
    case "num":
      return formatNumber(value as number, 2);
    case "date":
      // ISO date without the time part, as Python's format_date.
      return String(value).slice(0, 10);
    default:
      return String(value);
  }
}

/** Positive green, negative red (Tailwind class). */
export function toneClass(value: number | null | undefined): string {
  if (!isNum(value) || value === 0) return "text-muted";
  return value > 0 ? "text-up" : "text-down";
}
