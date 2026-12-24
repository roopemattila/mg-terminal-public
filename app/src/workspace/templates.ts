// Ready workspace templates. A template is described as columns: each column is a list
// of groups, and a group is a list of panels (stacked as tabs). A panel type
// that is not in the registry is skipped, so a template also works while unfinished.
import type { DockviewApi, IDockviewPanel } from "dockview-react";

import type { LinkColor, PanelParams } from "./links";
import { links } from "./links";
import { PANEL_BY_ID } from "./panelTypes";

type Group = string[];
type Column = { width?: number; groups: { height?: number; panels: Group }[] };

export interface Template {
  id: string;
  title: string;
  description: string;
  columns: Column[];
}

export const TEMPLATES: Template[] = [
  {
    id: "research",
    title: "Research",
    description: "One company in depth: price, figures, supply chain, valuation",
    columns: [
      {
        groups: [
          { panels: ["chart"] },
          { height: 420, panels: ["network", "shock"] },
        ],
      },
      {
        width: 560,
        groups: [
          { panels: ["metrics", "fa", "rv"] },
          { height: 360, panels: ["news", "filings", "events"] },
        ],
      },
    ],
  },
  {
    id: "earnings",
    title: "Earnings season",
    description: "Earnings releases, chain earnings season and reactions",
    columns: [
      { width: 420, groups: [{ panels: ["calendar"] }, { panels: ["watch"] }] },
      {
        groups: [
          { panels: ["chart"] },
          { height: 380, panels: ["season", "earn", "chainev"] },
        ],
      },
      { width: 460, groups: [{ panels: ["metrics"] }, { panels: ["news", "filings"] }] },
    ],
  },
  {
    id: "market",
    title: "Market",
    description: "Heat map, screening, signals and watchlist",
    columns: [
      { groups: [{ panels: ["market"] }, { height: 360, panels: ["screen", "signals", "crit", "conc"] }] },
      { width: 480, groups: [{ panels: ["watch"] }, { panels: ["chart"] }] },
    ],
  },
];

let counter = 0;
const newId = (type: string) => `${type}-${Date.now().toString(36)}-${(counter++).toString(36)}`;

/** Build the template in an empty workspace. All panels are linked to the red group. */
export function applyTemplate(api: DockviewApi, template: Template, ticker: string, link: LinkColor = "red") {
  api.clear();
  links.setGroup(link, ticker);
  const params: PanelParams = { link, ticker };
  let previousColumnFirst: IDockviewPanel | null = null;
  let firstPanel: IDockviewPanel | null = null;

  for (const column of template.columns) {
    let columnFirst: IDockviewPanel | null = null;
    let groupAbove: IDockviewPanel | null = null;
    for (const group of column.groups) {
      const types = group.panels.filter((t) => PANEL_BY_ID[t]);
      let groupFirst: IDockviewPanel | null = null;
      for (const type of types) {
        const def = PANEL_BY_ID[type];
        const position = groupFirst
          ? { referencePanel: groupFirst.id, direction: "within" as const }
          : groupAbove
            ? { referencePanel: groupAbove.id, direction: "below" as const }
            : previousColumnFirst
              ? { direction: "right" as const } // to the right of the whole workspace: a full-height column
              : undefined;
        const panel: IDockviewPanel = api.addPanel({
          id: newId(type),
          component: type,
          title: def.title,
          params,
          ...(position ? { position } : {}),
          ...(!groupFirst && groupAbove && group.height ? { initialHeight: group.height } : {}),
          ...(!groupFirst && !groupAbove && previousColumnFirst && column.width ? { initialWidth: column.width } : {}),
        });
        groupFirst ??= panel;
        columnFirst ??= panel;
        firstPanel ??= panel;
      }
      if (groupFirst) {
        groupFirst.api.setActive();
        groupAbove = groupFirst;
      }
    }
    if (columnFirst) previousColumnFirst = columnFirst;
  }
  firstPanel?.api.setActive();
}
