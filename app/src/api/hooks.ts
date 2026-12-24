import { useQuery, type QueryClient } from "@tanstack/react-query";

import { apiGet } from "./client";
import type { Company, Filing, Header, Metrics, NetworkView, NewsItem, QuoteRow } from "./types";

const MIN = 60_000;

export const keys = {
  companies: ["companies"] as const,
  header: (t: string) => ["header", t] as const,
  metrics: (t: string) => ["metrics", t] as const,
  news: (t: string) => ["news", t] as const,
  filings: (t: string) => ["filings", t] as const,
  network: (t: string, radius: number) => ["network", t, radius] as const,
};

export function useCompanies() {
  return useQuery({
    queryKey: keys.companies,
    queryFn: () => apiGet<Company[]>("/api/companies"),
    staleTime: Infinity,
  });
}

export function useHeader(ticker: string | null) {
  return useQuery({
    queryKey: keys.header(ticker ?? ""),
    queryFn: () => apiGet<Header>(`/api/company/${encodeURIComponent(ticker!)}/header`),
    enabled: !!ticker,
    staleTime: 2 * MIN,
  });
}

export function useMetrics(ticker: string | null) {
  return useQuery({
    queryKey: keys.metrics(ticker ?? ""),
    queryFn: () => apiGet<Metrics>(`/api/company/${encodeURIComponent(ticker!)}/metrics`),
    enabled: !!ticker,
    staleTime: 10 * MIN,
  });
}

export function useNews(ticker: string | null) {
  return useQuery({
    queryKey: keys.news(ticker ?? ""),
    queryFn: () => apiGet<NewsItem[]>(`/api/company/${encodeURIComponent(ticker!)}/news`),
    enabled: !!ticker,
    staleTime: 15 * MIN,
  });
}

export function useFilings(ticker: string | null) {
  return useQuery({
    queryKey: keys.filings(ticker ?? ""),
    queryFn: () => apiGet<Filing[]>(`/api/company/${encodeURIComponent(ticker!)}/filings`),
    enabled: !!ticker,
    staleTime: 15 * MIN,
  });
}

export function useNetwork(ticker: string | null, radius: number) {
  return useQuery({
    queryKey: keys.network(ticker ?? "", radius),
    queryFn: () =>
      apiGet<NetworkView>(`/api/company/${encodeURIComponent(ticker!)}/network`, { radius }),
    enabled: !!ticker,
    staleTime: 30 * MIN,
  });
}

/** Prefetch: when a company is selected, its header and metrics are fetched right away in the background. */
export function prefetchCompany(client: QueryClient, ticker: string) {
  void client.prefetchQuery({
    queryKey: keys.header(ticker),
    queryFn: () => apiGet<Header>(`/api/company/${encodeURIComponent(ticker)}/header`),
    staleTime: 2 * MIN,
  });
  void client.prefetchQuery({
    queryKey: keys.metrics(ticker),
    queryFn: () => apiGet<Metrics>(`/api/company/${encodeURIComponent(ticker)}/metrics`),
    staleTime: 10 * MIN,
  });
}

/** Watchlist: prices for several companies, refreshed every `refreshSeconds`. */
export function useQuotes(tickers: string[], refreshSeconds: number) {
  const key = tickers.join(",");
  return useQuery({
    queryKey: ["quotes", key],
    queryFn: () => apiGet<{ rows: QuoteRow[]; errors: string[] }>("/api/quotes", { tickers: key }),
    enabled: tickers.length > 0,
    refetchInterval: refreshSeconds * 1000,
    staleTime: 30_000,
  });
}

export type ReviewQueue = { counts: Record<string, number>; pending: string[]; review: string[]; recent: string[] };

/** The automatic filing reading queue (the top bar badge). */
export function useReviewQueue() {
  return useQuery({
    queryKey: ["review-queue"],
    queryFn: () => apiGet<ReviewQueue>("/api/review/queue"),
    staleTime: 5 * MIN,
    refetchInterval: 15 * MIN,
  });
}

export type AlertItem = { id: string; kind: string; ticker: string; date: string; title: string; url: string | null };

/** Alerts for watched companies (8-K, insider purchases, new filings). */
export function useAlerts(tickers: string[]) {
  const key = [...new Set(tickers)].sort().slice(0, 40);
  return useQuery({
    queryKey: ["alerts", key.join(",")],
    queryFn: () => apiGet<{ alerts: AlertItem[]; tickers: number }>(`/api/alerts?tickers=${encodeURIComponent(key.join(","))}`),
    enabled: key.length > 0,
    staleTime: 15 * MIN,
    refetchInterval: 15 * MIN,
  });
}
