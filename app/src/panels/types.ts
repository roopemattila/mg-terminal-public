import type { FunctionComponent } from "react";
import type { IDockviewPanelProps } from "dockview-react";

import type { PanelParams } from "@/workspace/links";

export type PanelGroup = "Company" | "Supply chain" | "Market";

export interface PanelDef {
  id: string;            // dockview component name, unique
  code: string;          // command line code ("nvda splc"), unique
  title: string;
  description: string;
  group: PanelGroup;
  /** "company" = shows one company; "market" = the whole market (a company is chosen by clicking). */
  scope: "company" | "market";
  component: FunctionComponent<IDockviewPanelProps<PanelParams>>;
}
