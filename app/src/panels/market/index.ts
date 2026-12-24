import type { PanelDef } from "../types";
import { CalendarPanel, EventsPanel } from "./CalendarPanels";
import { MarketPanel } from "./MarketPanel";
import { ScreenPanel } from "./ScreenPanel";
import { CompanySignalsPanel, SignalsPanel } from "./SignalsPanels";

// Market (phase 1C). Backend: src/mgterminal/api/routes_market.py.
export const marketPanels: PanelDef[] = [
  { id: "market", code: "mkt", title: "Market", description: "S&P 500 heat map, sectors, gainers and losers", group: "Market", scope: "market", component: MarketPanel },
  { id: "screen", code: "eqs", title: "Screening", description: "Filter companies by metrics", group: "Market", scope: "market", component: ScreenPanel },
  { id: "calendar", code: "cal", title: "Calendar", description: "Upcoming earnings releases and market events", group: "Market", scope: "market", component: CalendarPanel },
  { id: "events", code: "evts", title: "Upcoming events", description: "Company catalysts for 120 days: earnings, dividends, lock-ups, meeting", group: "Market", scope: "company", component: EventsPanel },
  { id: "signals", code: "sig", title: "Signals", description: "Signal backtest results", group: "Market", scope: "market", component: SignalsPanel },
  { id: "sigco", code: "sigc", title: "Recent signals", description: "Company signals for 90 days", group: "Market", scope: "company", component: CompanySignalsPanel },
];
