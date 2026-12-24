// Matches the API contract in docs/app/plan.md.

export interface Company {
  ticker: string;
  name: string;
  cik: number | null;
  id: string;
}

export interface QuoteField {
  key: string;
  label: string;
  value: number | null;
  text: string;
}

export interface Header {
  ticker: string;
  name: string;
  exchange: string | null;
  sic_description: string | null;
  fiscal_year: number | null;
  tv_symbol: string;
  quote: QuoteField[];
  errors?: string[];
}

export interface MetricItem {
  label: string;
  text: string;
  delta: string | null;
}

export interface Metrics {
  metrics: MetricItem[];
  events: MetricItem[];
  errors?: string[];
}

export interface NewsItem {
  title: string;
  url: string;
  publisher: string;
  published: number | null;
}

export interface Filing {
  date: string;
  form: string;
  labels: string[];
  important: boolean;
  url: string;
}

export interface NetworkView {
  html: string | null;  // null = no relationships with these filters
  nodes: number;
  direct: number;
}

export interface QuoteRow {
  ticker: string;
  name: string;
  known: boolean;
  price: number | null;
  change: number | null;
  market_cap: number | null;
  [key: string]: unknown;
}
