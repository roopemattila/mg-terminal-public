import type { PanelDef } from "../types";
import { CmpPanel } from "./CmpPanel";
import { CompPanel } from "./CompPanel";
import { DcfPanel } from "./DcfPanel";
import { EarnPanel } from "./EarnPanel";
import { FaPanel } from "./FaPanel";
import { HdsPanel } from "./HdsPanel";
import { InsdPanel } from "./InsdPanel";
import { RvPanel } from "./RvPanel";

// Company figures (phase 1A). Ported from the old Streamlit ui/views/{fa,rv,comp,earn,insd,hds,cmp,dcf}.py.
export const finPanels: PanelDef[] = [
  { id: "fa", code: "fa", title: "Financials", description: "Annual, quarterly, segments, debt, P/E history", group: "Company", scope: "company", component: FaPanel },
  { id: "rv", code: "rv", title: "Relative valuation", description: "Multiples and growth vs competitors", group: "Company", scope: "company", component: RvPanel },
  { id: "comp", code: "comp", title: "Price comparison", description: "Prices with counterparties, correlations", group: "Company", scope: "company", component: CompPanel },
  { id: "earn", code: "earn", title: "Earnings impact", description: "The chain's reaction to earnings releases", group: "Company", scope: "company", component: EarnPanel },
  { id: "insd", code: "insd", title: "Insider trades", description: "Form 4 purchases and sales", group: "Company", scope: "company", component: InsdPanel },
  { id: "hds", code: "hds", title: "Holders (13F)", description: "Institutional holders", group: "Company", scope: "company", component: HdsPanel },
  { id: "cmp", code: "cmp", title: "Compare", description: "Comparison of two companies", group: "Company", scope: "company", component: CmpPanel },
  { id: "dcf", code: "dcf", title: "DCF", description: "Cash flow calculator and sensitivity", group: "Company", scope: "company", component: DcfPanel },
];
