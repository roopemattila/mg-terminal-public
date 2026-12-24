import type { PanelDef } from "../types";
import { ChangesPanel } from "./ChangesPanel";
import { GraphPanel } from "./GraphPanel";
import { ConcPanel, CritPanel } from "./MarketTables";
import { ChainEventsPanel, SeasonPanel } from "./SeasonPanel";
import { ShockPanel } from "./ShockPanel";
import { ThemesPanel } from "./ThemesPanel";

// Supply chains (phase 1B). "network" replaces the core panel (same id), so
// saved workspaces open with the new network graph.
export const chainPanels: PanelDef[] = [
  { id: "network", code: "splc", title: "Supply chain", description: "Suppliers, customers, competitors as a network", group: "Supply chain", scope: "company", component: GraphPanel },
  { id: "shock", code: "shock", title: "Disruption simulation", description: "Who suffers if the company stops", group: "Supply chain", scope: "company", component: ShockPanel },
  { id: "season", code: "ces", title: "Chain earnings season", description: "Counterparty earnings releases and reactions", group: "Supply chain", scope: "company", component: SeasonPanel },
  { id: "changes", code: "chg", title: "Changes", description: "New and removed counterparties vs the previous 10-K", group: "Supply chain", scope: "company", component: ChangesPanel },
  { id: "chainev", code: "cev", title: "Chain events", description: "Material 8-Ks of counterparties (90 days)", group: "Supply chain", scope: "company", component: ChainEventsPanel },
  { id: "themes", code: "thm", title: "Themes", description: "Theme network and theme index", group: "Supply chain", scope: "market", component: ThemesPanel },
  { id: "crit", code: "crit", title: "Critical suppliers", description: "Suppliers many companies depend on", group: "Supply chain", scope: "market", component: CritPanel },
  { id: "conc", code: "conc", title: "Customer dependence", description: "The largest customer's share of revenue", group: "Supply chain", scope: "market", component: ConcPanel },
];
