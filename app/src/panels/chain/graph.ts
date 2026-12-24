// Pure helpers for the network graph: backend structure -> vis-network nodes and edges,
// panel settings from parameters. Tests: graph.test.ts.
import type { GraphEdge, GraphQuery, GraphView, ThemeEdge, ThemeNode } from "@/api/chain";
import type { PanelParams } from "@/workspace/links";

// Palette the same as ui/theme.py (and styles.css).
export const BG = "#0a0c0f";
export const SURFACE = "#0f1216";
export const SURFACE_2 = "#13171c";
export const BORDER = "#1c2128";
export const INK = "#e4e7eb";
export const MUTED = "#9aa3ae";
export const LINK = "#6aa8ff";
export const FONT = "IBM Plex Sans, Segoe UI, sans-serif";

// The same colours as analyze/graph.py RELATION_COLORS; the backend also returns them
// in the response (colors), this is used before the data has arrived.
export const RELATION_COLORS: Record<string, string> = {
  supplier: "#66c189",
  customer: "#65b2f1",
  competitor: "#eb9070",
  subsidiary: "#b699eb",
  investment: "#e38ab5",
  owner: "#d79f4c",
};

export const RELATION_LABEL: Record<string, string> = {
  supplier: "supplier",
  customer: "customer",
  competitor: "competitor",
  subsidiary: "subsidiary",
  investment: "investee",
  owner: "owner",
};

export const ALL_TYPES = Object.keys(RELATION_COLORS);
export const DEFAULT_TYPES = ALL_TYPES.filter((t) => t !== "subsidiary");
export const CONFIDENCE_STEPS = [0, 0.3, 0.5, 0.7, 0.9];

/** Panel settings from parameters with defaults (saved in the workspace). */
export function graphQuery(params: PanelParams): GraphQuery {
  const radius = Number(params.radius);
  const conf = Number(params.minConfidence);
  return {
    radius: radius >= 1 && radius <= 3 ? radius : 1,
    minConfidence: Number.isFinite(conf) && params.minConfidence !== undefined ? conf : 0.3,
    types: Array.isArray(params.types) ? (params.types as string[]).filter((t) => t in RELATION_COLORS) : DEFAULT_TYPES,
    radial: params.radial === undefined ? true : Boolean(params.radial),
    grouped: params.grouped === undefined ? true : Boolean(params.grouped),
  };
}

export function toggleType(types: string[], type: string): string[] {
  return types.includes(type) ? types.filter((t) => t !== type) : ALL_TYPES.filter((t) => t === type || types.includes(t));
}

export interface VisNode {
  id: string;
  label: string;
  [key: string]: unknown;
}

export interface VisEdge {
  id: string;
  from: string;
  to: string;
  [key: string]: unknown;
}

/**
 * Backend nodes for vis-network. `title` is left out (own tooltip in React),
 * block headings are added as text nodes as in the old Streamlit view.
 */
const SECTOR_LABEL: Record<string, string> = {
  supplier: "SUPPLIERS",
  customer: "CUSTOMERS",
  competitor: "COMPETITORS",
  subsidiary: "SUBSIDIARIES",
  investment: "INVESTMENTS",
  owner: "OWNERS",
};

export function visNodes(view: GraphView): VisNode[] {
  const nodes: VisNode[] = view.nodes.map((n) => {
    const center = n.id === view.center;
    // A dark card with a border in the role colour; the centre in amber. The backend's
    // border colour indicates the role, so it is kept.
    const border = center ? "#f5a623" : n.color.border;
    const background = center ? "#2a2112" : SURFACE_2;
    return {
      id: n.id,
      label: n.label.replace(/\s+·\s+\w+$/, ""),
      shape: "box",
      shapeProperties: { borderRadius: 6 },
      margin: center ? { top: 10, bottom: 10, left: 14, right: 14 } : { top: 6, bottom: 6, left: 9, right: 9 },
      color: {
        background,
        border,
        highlight: { background: SURFACE, border: INK },
        hover: { background: SURFACE, border: INK },
      },
      font: {
        ...n.font,
        face: FONT,
        color: n.listed || center ? INK : MUTED,
        size: center ? 18 : Math.max(11, Math.min(15, n.font.size)),
        bold: center ? { color: INK } : undefined,
      },
      borderWidth: center ? 2 : 1.5,
      ...(n.x !== undefined && n.y !== undefined ? { x: n.x, y: n.y, physics: false } : {}),
    };
  });
  for (const l of view.labels) {
    nodes.push({
      id: l.id,
      label: SECTOR_LABEL[l.category] ?? l.label,
      shape: "text",
      x: l.x,
      y: l.y,
      physics: false,
      fixed: true,
      chosen: false,
      font: { color: l.color, size: 13, face: FONT, strokeWidth: 0, bold: { color: l.color } },
    });
  }
  return nodes;
}

export function visEdges(view: GraphView): VisEdge[] {
  return view.edges.map((e) => ({
    id: e.id,
    from: e.from,
    to: e.to,
    color: { color: e.color, highlight: e.color, hover: e.color, opacity: 0.45 },
    width: Math.max(1, e.width * 0.8),
    hoverWidth: 1.5,
    selectionWidth: 2,
    arrows: { to: { ...e.arrows.to, scaleFactor: 0.55 } },
  }));
}

export const isLabelNode = (id: string) => id.startsWith("__label__");

/** Edge tooltip: the header and the first quote shortened (all on click). */
export function edgeHint(edge: GraphEdge, limit = 260): string {
  const first = edge.evidence[0]?.text ?? "";
  const quote = first.length > limit ? first.slice(0, limit - 1).trimEnd() + "…" : first;
  const more = edge.evidence.length > 1 ? `\n(+${edge.evidence.length - 1} more, click)` : "";
  return quote ? `${edge.header}\n\n${quote}${more}` : edge.header;
}

// --- Theme network (the same drawing as the old Streamlit theme_network_html) -----------------

export const THEME_OPTIONS = {
  physics: {
    solver: "forceAtlas2Based",
    forceAtlas2Based: { gravitationalConstant: -60, springLength: 140 },
    stabilization: { iterations: 200 },
  },
  interaction: { hover: true, tooltipDelay: 120 },
  edges: { smooth: { enabled: true, type: "continuous", roundness: 0.5 } },
  nodes: { shape: "box", shapeProperties: { borderRadius: 4 }, margin: { top: 6, bottom: 6, left: 9, right: 9 } },
};

export function themeNodes(nodes: ThemeNode[]): VisNode[] {
  return nodes.map((n) => ({
    id: n.id,
    label: n.label,
    shape: "box",
    color: {
      background: SURFACE_2,
      border: LINK,
      highlight: { background: SURFACE_2, border: INK },
      hover: { background: SURFACE_2, border: INK },
    },
    font: { color: INK, size: Math.round(12 + 10 * n.scale), face: FONT },
    borderWidth: Math.round(1 + 3 * n.scale),
  }));
}

export function themeEdges(edges: ThemeEdge[]): VisEdge[] {
  return edges.map((e) => {
    const competitor = e.type === "competitor";
    return {
      id: e.id,
      from: e.from,
      to: e.to,
      color: { color: e.color, highlight: e.color, hover: e.color, opacity: 0.85 },
      width: competitor ? 1 : 1.5 + Math.min(e.count, 4) * 0.5,
      dashes: competitor,
      arrows: { to: { enabled: !competitor, scaleFactor: 0.7 } },
    };
  });
}
