// Data for the market panels (phase 1, group C). Backend: src/mgterminal/api/routes_market.py.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { apiGet } from "./client";

const MIN = 60_000;

export interface PricesAge {
  stamp: number | null;
  text: string | null;
}

export interface MarketCompany {
  ticker: string;
  name: string | null;
  sector: string | null;
  market_cap: number | null;
  day_change: number | null;
  price: number | null;
  [key: string]: unknown;
}

export interface TreemapCompany {
  ticker: string;
  name: string | null;
  value: number;
  change: number;
}

export interface TreemapSector {
  name: string;
  value: number;
  change: number;
  children: TreemapCompany[];
}

export interface SectorRow {
  sector: string;
  market_cap: number;
  day_change: number;
  weight: number;
  companies: number;
  advancers: number;
  decliners: number;
  best: string;
  best_change: number;
  worst: string;
  worst_change: number;
  [key: string]: unknown;
}

export interface MarketView {
  available: boolean;
  prices: PricesAge;
  missing_shares: number;
  refreshed: boolean;
  summary: {
    index_change: number | null;
    advancers: number;
    decliners: number;
    total_market_cap: number;
    companies: number;
  } | null;
  treemap: TreemapSector[];
  sectors: SectorRow[];
  gainers: MarketCompany[];
  losers: MarketCompany[];
  errors: string[];
}

export interface ScreenField {
  key: string;
  label: string;
  direction: "min" | "max";
  unit: string;
}

export interface ScreenRow extends MarketCompany {
  pe: number | null;
  ev_sales: number | null;
  fcf_yield: number | null;
  revenue_growth: number | null;
  operating_margin: number | null;
}

export interface ScreenView {
  available: boolean;
  prices: PricesAge;
  fields: ScreenField[];
  missing_shares: number;
  total: number;
  count: number;
  sectors: string[];
  rows: ScreenRow[];
  errors: string[];
}

export interface CatalystEvent {
  date: string;
  ticker: string | null;
  name: string | null;
  type: string;
  type_label: string;
  label: string;
  detail: string;
  certainty: string;
  source: string;
  url: string | null;
  hot: boolean;
  [key: string]: unknown;
}

export interface CalendarView {
  days: number;
  earnings_available: boolean;
  counts: { earnings: number; market: number; first: string | null };
  events: CatalystEvent[];
}

export interface CompanyEvents {
  ticker: string;
  horizon_days: number;
  events: CatalystEvent[];
  errors: string[];
}

export interface SignalGroup {
  group: string;
  mean: number | null;
  n: number | null;
  t_stat: number | null;
  hit_rate: number | null;
}

export interface SignalEntry {
  signal: string | null;
  label: string;
  group: string | null;
  mean: number | null;
  hit_rate: number | null;
  n: number | null;
  t_stat: number | null;
  verdict: string;
  groups: SignalGroup[];
}

export interface SignalSection {
  name: string;
  title: string;
  explanation: string;
  conclusion: string | null;
  signals: SignalEntry[];
}

export interface SignalsView {
  horizon: number;
  horizons: number[];
  available: boolean;
  intro: string;
  note: string;
  sections: SignalSection[];
}

export interface CompanySignal {
  date: string;
  signal: string;
  source: string;
  kind: string | null;
  direction: string;
  value: number | null;
  [key: string]: unknown;
}

export interface CompanySignals {
  ticker: string;
  days: number;
  rows: CompanySignal[];
}

export type ScreenParams = Record<string, string | number | undefined>;

const t = (ticker: string) => encodeURIComponent(ticker);

export function useMarket() {
  return useQuery({
    queryKey: ["market", "market"],
    queryFn: () => apiGet<MarketView>("/api/market/market"),
    staleTime: 5 * MIN,
  });
}

/** "Refresh prices": one batch fetch in the background, then the map and screening again. */
export function useRefreshPrices() {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const refresh = async () => {
    setBusy(true);
    try {
      const fresh = await apiGet<MarketView>("/api/market/market", { force: 1 });
      client.setQueryData(["market", "market"], fresh);
      await client.invalidateQueries({ queryKey: ["market", "screen"] });
    } finally {
      setBusy(false);
    }
  };
  return { refresh, busy };
}

export function useScreen(params: ScreenParams) {
  return useQuery({
    queryKey: ["market", "screen", params],
    queryFn: () => apiGet<ScreenView>("/api/market/screen", params),
    staleTime: 5 * MIN,
    placeholderData: (prev) => prev,
  });
}

export function useCalendar(days: number) {
  return useQuery({
    queryKey: ["market", "calendar", days],
    queryFn: () => apiGet<CalendarView>("/api/market/calendar", { days }),
    staleTime: 30 * MIN,
  });
}

export function useSignals(horizon: number) {
  return useQuery({
    queryKey: ["market", "signals", horizon],
    queryFn: () => apiGet<SignalsView>("/api/market/signals", { horizon }),
    staleTime: 60 * MIN,
  });
}

export function useCompanyEvents(ticker: string | null) {
  return useQuery({
    queryKey: ["company-events", ticker ?? ""],
    queryFn: () => apiGet<CompanyEvents>(`/api/company/${t(ticker!)}/events`),
    enabled: !!ticker,
    staleTime: 30 * MIN,
  });
}

export function useCompanySignals(ticker: string | null) {
  return useQuery({
    queryKey: ["company-signals", ticker ?? ""],
    queryFn: () => apiGet<CompanySignals>(`/api/company/${t(ticker!)}/signals`),
    enabled: !!ticker,
    staleTime: 30 * MIN,
  });
}
