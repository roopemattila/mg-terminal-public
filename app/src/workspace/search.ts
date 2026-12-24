import type { Company } from "@/api/types";

const LIMIT = 8;

export function rankCompanies(companies: Company[], q: string): Company[] {
  const scored: [number, Company][] = [];
  for (const c of companies) {
    const t = c.ticker.toLowerCase();
    const n = c.name.toLowerCase();
    let s = -1;
    if (t === q) s = 0;
    else if (t.startsWith(q)) s = 1 + t.length / 100;
    else if (n.startsWith(q)) s = 2;
    else if (n.includes(q)) s = 3;
    if (s >= 0) scored.push([s, c]);
  }
  scored.sort((a, b) => a[0] - b[0] || a[1].ticker.localeCompare(b[1].ticker));
  return scored.slice(0, LIMIT).map(([, c]) => c);
}
