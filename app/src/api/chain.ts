// Data for the supply chain panels (phase 1, chain group). Backend:
// src/mgterminal/api/routes_chain.py + services/chain.py.
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { apiGet } from "./client";

const MIN = 60_000;

// --- Network graph ------------------------------------------------------------------

export interface GraphNode {
  id: string;
  label: string;
  title: string;
  shape: string;
  color: { background: string; border: string };
  font: { color: string; size: number };
  borderWidth: number;
  x?: number;
  y?: number;
  physics?: boolean;
  real_id: string;
  name: string;
  ticker: string | null;
  listed: boolean;
  role: string | null;
  step: number;
  revenue: number | null;
  /** A competitor's segment for the board view (services/chain.competitor_segment). */
  segment?: string;
  note?: string | null;  // e.g. "Private, no SEC filings"
}

export interface Evidence {
  text: string;
  source: string;
}

export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  color: string;
  title: string;
  width: number;
  arrows: { to: { enabled: boolean; scaleFactor: number } };
  type: string;
  share_pct: number | null;
  confidence: number;
  header: string;
  evidence: Evidence[];
}

export interface SectorLabel {
  id: string;
  category: string;
  label: string;
  x: number;
  y: number;
  color: string;
}

export interface NodeRelation {
  type: string;
  direction: "in" | "out";
  other: string;
  share_pct: number | null;
  evidence: string;
  source: string;
}

export interface NodeDetail {
  name: string;
  ticker: string;
  listed: boolean;
  step: number;
  relations: NodeRelation[];
}

export interface GraphView {
  center: string;
  colors: Record<string, string>;
  options: Record<string, unknown>;
  group_by_type: boolean;
  nodes: GraphNode[];
  edges: GraphEdge[];
  labels: SectorLabel[];
  details: Record<string, NodeDetail>;
  count: number;
  direct: number;
}

export interface GraphQuery {
  radius: number;
  minConfidence: number;
  types: string[];
  radial: boolean;
  grouped: boolean;
}

export function useGraph(ticker: string | null, q: GraphQuery) {
  const types = [...q.types].sort().join(",");
  return useQuery({
    queryKey: ["chain-graph", ticker ?? "", q.radius, q.minConfidence, types, q.radial, q.grouped],
    queryFn: () =>
      apiGet<GraphView>(`/api/company/${encodeURIComponent(ticker!)}/graph`, {
        radius: q.radius,
        min_confidence: q.minConfidence,
        types,
        radial: String(q.radial),
        group_by_type: String(q.grouped),
      }),
    enabled: !!ticker,
    staleTime: 30 * MIN,
    placeholderData: keepPreviousData,
  });
}

// --- Disruption simulation -----------------------------------------------------------

export interface ShockOption {
  id: string;
  ticker: string | null;
  name: string;
  label: string;
}

export interface ShockImpact {
  company_id: string;
  ticker: string | null;
  name: string;
  label: string;
  direction: "upstream" | "downstream";
  step: number;
  loss: number | null;
  dollars: number | null;
  via: string;
  via_label: string;
  evidence: string;
  [key: string]: unknown;
}

export interface ShockView {
  origin: string;
  depth: number;
  options: ShockOption[];
  impacts: ShockImpact[];
  summary: { count: number; quantified: number; lost: number | null };
}

export function useShock(ticker: string | null, origin: string | undefined, depth: number) {
  return useQuery({
    queryKey: ["chain-shock", ticker ?? "", origin ?? "", depth],
    queryFn: () =>
      apiGet<ShockView>(`/api/company/${encodeURIComponent(ticker!)}/shock`, { origin, depth }),
    enabled: !!ticker,
    staleTime: 30 * MIN,
    placeholderData: keepPreviousData,
  });
}

// --- Chain earnings season and events -------------------------------------------------

export interface SeasonMember {
  reported: boolean;
  ticker: string;
  relation: string;
  last_report: string | null;
  eps_surprise_pct: number | null;
  surprise_unreliable: boolean;
  reaction: number | null;
  reaction_days: number;
  next_report: string | null;
  [key: string]: unknown;
}

export interface SeasonView {
  ticker: string;
  focal: { last: string | null; next: string | null } | null;
  summary: {
    reported_count: number;
    member_count: number;
    median_surprise: number | null;
    median_unreliable: boolean;
    mean_reaction: number | null;
    positive_share: number | null;
  } | null;
  members: SeasonMember[];
  errors: string[];
}

export function useSeason(ticker: string | null) {
  return useQuery({
    queryKey: ["chain-season", ticker ?? ""],
    queryFn: () => apiGet<SeasonView>(`/api/company/${encodeURIComponent(ticker!)}/season`),
    enabled: !!ticker,
    staleTime: 30 * MIN,
  });
}

export interface ChainEvent {
  ticker: string;
  relation: string;
  date: string;
  form: string | null;
  labels: string[];
  url: string;
  important: boolean;
}

export interface ChainEventsView {
  events: ChainEvent[];
  members: number;
  days: number;
  errors: string[];
}

export function useChainEvents(ticker: string | null) {
  return useQuery({
    queryKey: ["chain-events", ticker ?? ""],
    queryFn: () => apiGet<ChainEventsView>(`/api/company/${encodeURIComponent(ticker!)}/chainev`),
    enabled: !!ticker,
    staleTime: 30 * MIN,
  });
}

// --- Changes from year to year -------------------------------------------------------

export interface ChangeItem {
  target: string;
  ticker: string | null;
  type: string;
  type_label: string;
  share_pct: number | null;
  evidence: string;
}

export interface ChangesView {
  ticker: string;
  years: number[];
  latest_year?: number;
  previous_year?: number;
  added: ChangeItem[];
  removed: ChangeItem[];
  kept: number;
  note?: string;
}

export function useChanges(ticker: string | null) {
  return useQuery({
    queryKey: ["chain-changes", ticker ?? ""],
    queryFn: () => apiGet<ChangesView>(`/api/company/${encodeURIComponent(ticker!)}/changes`),
    enabled: !!ticker,
    staleTime: 30 * MIN,
  });
}

// --- Themes -------------------------------------------------------------------------

export interface ThemeNode {
  id: string;
  label: string;
  ticker: string | null;
  name: string;
  role: string;
  market_cap: number | null;
  scale: number;
}

export interface ThemeEdge {
  id: string;
  from: string;
  to: string;
  type: string;
  color: string;
  count: number;
  evidence: string;
}

export interface ThemeMember {
  id: string;
  ticker: string | null;
  name: string;
  role: string;
  market_cap: number | null;
  return_1y: number | null;
  [key: string]: unknown;
}

export interface ThemeView {
  name: string;
  description: string;
  themes: string[];
  competitors: boolean;
  summary: {
    members: number;
    market_cap: number | null;
    return_cap: number | null;
    return_equal: number | null;
    edges: number;
    commercial: number;
  };
  nodes: ThemeNode[];
  edges: ThemeEdge[];
  index: Record<string, [string, number][]>;
  hubs: { id: string; label: string; degree: number }[];
  lonely: string[];
  members: ThemeMember[];
  upcoming: { ticker: string; date: string }[];
}

export function useTheme(name: string | undefined, competitors: boolean | undefined) {
  return useQuery({
    queryKey: ["chain-theme", name ?? "", competitors ?? "auto"],
    queryFn: () =>
      apiGet<{ theme: ThemeView | null; errors: string[] }>("/api/market/theme", {
        name,
        competitors: competitors === undefined ? undefined : String(competitors),
      }),
    staleTime: 15 * MIN,
    placeholderData: keepPreviousData,
  });
}

// --- Critical suppliers and customer dependence ------------------------------------

export interface CriticalRow {
  id: string;
  ticker: string | null;
  name: string;
  label: string;
  country: string | null;
  self_reported: number;
  count: number;
  dependents: string;
  first_dependent: string | null;
  [key: string]: unknown;
}

export function useCritical() {
  return useQuery({
    queryKey: ["chain-crit"],
    queryFn: () => apiGet<{ rows: CriticalRow[]; total: number }>("/api/market/crit"),
    staleTime: 30 * MIN,
  });
}

export interface ConcRow {
  ticker: string;
  name: string;
  sector: string;
  pct: number | null;
  who: string;
  group: string;
  fiscal_year: number | null;
  evidence: string;
  [key: string]: unknown;
}

export interface ConcView {
  rows: ConcRow[];
  summary: { single: number; over_20: number; none_over_10: number } | null;
  note?: string;
}

export function useConcentration() {
  return useQuery({
    queryKey: ["chain-conc"],
    queryFn: () => apiGet<ConcView>("/api/market/conc"),
    staleTime: 30 * MIN,
  });
}
