// Data for the company figure panels (phase 1, group A). Backend: src/mgterminal/api/routes_fin.py
// and services/fin.py. Raw values as numbers; formatting with lib/format.ts.
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { apiGet } from "./client";

const MIN = 60_000;

type Kind = "money" | "pct" | "multiple";
type Point = [string, number];

interface WithErrors {
  errors?: string[];
}

export interface StatementRow {
  key: string;
  label: string;
  indent: boolean;
  format: Kind;
  values: (number | null)[];
}

export interface Statement {
  columns: string[];
  rows: StatementRow[];
}

export interface YearPoint {
  label: string;
  revenue: number | null;
  operating_income: number | null;
  free_cash_flow: number | null;
  net_debt: number | null;
  ebitda: number | null;
  dividends_paid: number | null;
  buybacks: number | null;
}

export interface FaData extends WithErrors {
  annual: Statement | null;
  quarterly: Statement | null;
  leverage: Statement | null;
  payouts: Statement | null;
  years: YearPoint[];
  shareholder_yield: number | null;
}

export interface SegmentItem {
  label: string;
  revenue: number | null;
  previous: number | null;
  share: number | null;
  growth: number | null;
  operating_income: number | null;
}

export interface SegmentAxis {
  axis: string;
  title: string;
  color: string;
  coverage: number | null;
  items: SegmentItem[];
}

export interface SegmentsData extends WithErrors {
  axes: SegmentAxis[];
  fiscal_end: string | null;
  message: string | null;
}

export interface PeData extends WithErrors {
  series: Point[];
  now: number | null;
  mean: number | null;
  std: number | null;
  z: number | null;
  message: string | null;
}

export interface PayoutsData extends WithErrors {
  dividends: { year: number; amount: number }[];
  last_dividend: { amount: number; date: string } | null;
  earnings: { date: string; eps_estimate: number | null; eps_actual: number | null; surprise_pct: number | null }[];
}

export interface ValRow {
  kind: "self" | "median" | "peer";
  ticker: string;
  name: string;
  mentions: number | null;
  market_cap: number | null;
  pe: number | null;
  ev_sales: number | null;
  fcf_yield: number | null;
  revenue_growth: number | null;
  gross_margin: number | null;
  operating_margin: number | null;
  net_margin: number | null;
  [key: string]: unknown;
}

export interface RvData extends WithErrors {
  rows: ValRow[];
  max_mentions: number;
  note: string | null;
  message: string | null;
}

export type CompGroup = "competitor" | "supplier" | "customer";
export const COMP_PERIODS = ["3M", "6M", "1Y", "5Y"] as const;
export type CompPeriod = (typeof COMP_PERIODS)[number];

export interface CompData extends WithErrors {
  group: CompGroup;
  period: CompPeriod;
  candidates: { ticker: string; name: string; mentions: number }[];
  chosen: string[];
  series: { ticker: string; points: Point[] }[];
  returns: { ticker: string; return: number | null }[];
  correlation: { labels: string[]; matrix: (number | null)[][] } | null;
  correlation_message?: string;
  lead_lag: { ticker: string; same_day: number | null; leads: number | null; lags: number | null }[];
  message: string | null;
}

export interface EarnStat {
  ticker: string;
  relation: string;
  beta: number | null;
  corr: number | null;
  same_sign: number | null;
  mean_abs: number | null;
  n: number;
  [key: string]: unknown;
}

export interface EarnData extends WithErrors {
  stats: EarnStat[];
  events: { date: string; surprise_pct: number | null; car: number | null }[];
  n_events: number;
  message: string | null;
}

export interface InsiderTrade {
  date: string | null;
  owner: string;
  role: string;
  code: string;
  label: string;
  shares: number | null;
  price: number | null;
  value: number | null;
  plan_10b5_1: boolean;
  shares_after: number | null;
  open_market: boolean;
  url: string | null;
  [key: string]: unknown;
}

export interface InsdData extends WithErrors {
  summary: {
    bought: number;
    sold: number;
    net: number;
    buyers: number;
    sellers: number;
    discretionary_sold: number;
    since: string;
  } | null;
  oldest: string | null;
  monthly: { month: string; buys: number; sells: number }[];
  trades: InsiderTrade[];
  message?: string | null;
}

export interface HolderRow {
  rank: number;
  manager: string;
  value: number | null;
  shares: number | null;
  share_of_shares: number | null;
  share_of_institutions: number | null;
  [key: string]: unknown;
}

export interface HdsData extends WithErrors {
  summary: { holders: number; total_value: number; share_of_cap: number | null } | null;
  period: string | null;
  rows: HolderRow[];
  message: string | null;
}

export interface CmpData extends WithErrors {
  tickers: [string, string];
  names: [string, string];
  metrics: { label: string; key: string; format: Kind; values: (number | null)[] }[];
  margins: { ticker: string; points: [string, number | null][] }[];
  prices: { ticker: string; points: Point[] }[];
  shared_suppliers: { id: string; ticker: string | null; name: string }[];
  reaction: { beta: number | null; corr: number | null; n: number } | null;
}

export interface DcfInputs extends WithErrors {
  fcf: number | null;
  price: number | null;
  market_cap: number | null;
  shares: number | null;
  net_debt: number | null;
  net_debt_missing: boolean;
  message: string | null;
}

const path = (ticker: string, name: string) => `/api/company/${encodeURIComponent(ticker)}/${name}`;

function useCompanyQuery<T>(ticker: string | null, name: string, staleMin: number,
                            params?: Record<string, string | number | undefined>) {
  return useQuery({
    queryKey: ["fin", name, ticker ?? "", params ?? {}],
    queryFn: () => apiGet<T>(path(ticker!, name), params),
    enabled: !!ticker,
    staleTime: staleMin * MIN,
    // A settings change (period, filter) shows the old data while loading;
    // a company switch does not, so one company's figures are not shown under another's name.
    placeholderData: (prev, prevQuery) =>
      prevQuery?.queryKey[2] === (ticker ?? "") ? keepPreviousData(prev) : undefined,
  });
}

export const useFa = (t: string | null) => useCompanyQuery<FaData>(t, "fa", 30);
export const useSegments = (t: string | null, enabled = true) =>
  useCompanyQuery<SegmentsData>(enabled ? t : null, "fa/segments", 120);
export const usePe = (t: string | null, enabled = true) => useCompanyQuery<PeData>(enabled ? t : null, "fa/pe", 30);
export const usePayouts = (t: string | null, enabled = true) =>
  useCompanyQuery<PayoutsData>(enabled ? t : null, "fa/payouts", 60);

export const useRv = (t: string | null, minMentions: number, sameSic: boolean) =>
  useCompanyQuery<RvData>(t, "rv", 15, { min_mentions: minMentions, same_sic: String(sameSic) });

export const useComp = (t: string | null, group: CompGroup, period: CompPeriod, tickers: string[] | null) =>
  useCompanyQuery<CompData>(t, "comp", 15, {
    group,
    period,
    tickers: tickers === null ? undefined : tickers.join(","),
  });

export const useEarn = (t: string | null) => useCompanyQuery<EarnData>(t, "earn", 60);
export const useInsd = (t: string | null) => useCompanyQuery<InsdData>(t, "insd", 60);
export const useHds = (t: string | null) => useCompanyQuery<HdsData>(t, "hds", 60);
export const useCmp = (t: string | null, other: string | null) =>
  useCompanyQuery<CmpData>(t, "cmp", 15, { other: other ?? undefined });
export const useDcfInputs = (t: string | null) => useCompanyQuery<DcfInputs>(t, "dcf", 15);
