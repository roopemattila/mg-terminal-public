import type { PanelDef } from "../types";
import { ChartPanel } from "./ChartPanel";
import { FilingsPanel, NewsPanel } from "./FeedPanels";
import { MetricsPanel } from "./MetricsPanel";
import { NetworkPanel } from "./NetworkPanel";
import { WatchlistPanel } from "./WatchlistPanel";

// Phase 0. The supply chain panel's own network graph replaces NetworkPanel in phase 1 (chain group).
export const corePanels: PanelDef[] = [
  { id: "chart", code: "gp", title: "Price", description: "TradingView chart", group: "Company", scope: "company", component: ChartPanel },
  { id: "metrics", code: "des", title: "Key metrics", description: "Financials, earnings, dividend, analysts", group: "Company", scope: "company", component: MetricsPanel },
  { id: "news", code: "cn", title: "News", description: "Company news (Yahoo)", group: "Company", scope: "company", component: NewsPanel },
  { id: "filings", code: "8k", title: "Filings", description: "8-K filings (SEC)", group: "Company", scope: "company", component: FilingsPanel },
  { id: "watch", code: "w", title: "Watchlist", description: "Your companies and their prices", group: "Market", scope: "market", component: WatchlistPanel },
  { id: "network", code: "splc", title: "Supply chain", description: "Suppliers, customers, competitors", group: "Supply chain", scope: "company", component: NetworkPanel },
];
