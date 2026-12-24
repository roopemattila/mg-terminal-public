// Supply chain board following the user's design mockup:
// a value chain diagram (suppliers + owners on the left, customers + investments
// on the right, the company in the middle, right-angled edges with rounded corners),
// competitors by segment below and a Details side panel. The diagram is drawn
// on a fixed 940 px canvas and scaled to the panel width.
import { useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";

import type { GraphEdge, GraphView } from "@/api/chain";

// --- Design tokens ---------------------------------------------------------------
const SANS = "'IBM Plex Sans', system-ui, sans-serif";
const MONO = "'IBM Plex Mono', monospace";
const C = {
  bg: "#0A0C0F",
  panel: "#0F1216",
  line: "#1C2128",
  card: "#12161B",
  cardSel: "#171D24",
  cardBorder: "#252B33",
  hoverBorder: "#4A535F",
  ink: "#E4E7EB",
  sub: "#9AA3AE",
  faint: "#6B7480",
  name: "#7D8692",
  value: "#C9CED4",
};
export const GROUP_COLOR = {
  sup: "oklch(0.74 0.12 155)",
  own: "oklch(0.74 0.12 75)",
  cus: "oklch(0.74 0.12 245)",
  inv: "oklch(0.74 0.12 350)",
  comp: "oklch(0.74 0.12 40)",
} as const;
export type Group = keyof typeof GROUP_COLOR;
export const GROUP_LABEL: Record<Group, string> = {
  sup: "Suppliers",
  own: "Owners",
  cus: "Customers",
  inv: "Investments",
  comp: "Competitors",
};
const ROLE_TO_GROUP: Record<string, Group> = {
  supplier: "sup",
  owner: "own",
  customer: "cus",
  investment: "inv",
  competitor: "comp",
};
const SEGMENT_ORDER = ["Semiconductors", "Cloud & software", "Networking & servers", "Other", "Private and foreign"];

// Diagram dimensions (design values, density "Normal").
const W = 940;
const NW = 184;
const NH = 40;
const G = 8;
const HH = 30;
const GG = 28;
const CH = 136;
const R = 8;

export interface BoardItem {
  id: string;   // node id (the same company can have several roles: different id, same rid)
  rid: string;  // company id
  t: string;    // ticker or short name
  n: string;    // name
  g: Group;
  listed: boolean;
  ticker: string | null;
  revenue: number | null;
  share: number | null;
  segment: string;
}

/** Direct counterparties by group, largest first (customer share before size). Pure. */
export function boardGroups(view: GraphView): Record<Group, BoardItem[]> {
  const share = new Map<string, number | null>();
  for (const e of view.edges) {
    const other = e.from === view.center ? e.to : e.to === view.center ? e.from : null;
    if (other && e.share_pct !== null) share.set(other, e.share_pct);
  }
  const out: Record<Group, BoardItem[]> = { sup: [], own: [], cus: [], inv: [], comp: [] };
  for (const n of view.nodes) {
    const g = n.role ? ROLE_TO_GROUP[n.role] : undefined;
    if (!g || n.id === view.center || n.step !== 1) continue;
    out[g].push({
      id: n.id,
      rid: n.real_id ?? n.id,
      t: n.ticker ?? shortName(prettyName(n.name)),
      n: n.ticker ? prettyName(n.name) : n.note ?? "not listed",
      g,
      listed: n.listed,
      ticker: n.ticker,
      revenue: n.revenue,
      share: share.get(n.id) ?? null,
      segment: n.segment ?? "Other",
    });
  }
  const weight = (i: BoardItem) => (i.share ?? 0) * 1e15 + (i.revenue ?? 0) + (i.listed ? 1 : 0);
  for (const list of Object.values(out)) list.sort((a, b) => weight(b) - weight(a));
  return out;
}

/** Right-angled edge with rounded corners (the design's elbow). */
export function elbow(x1: number, y1: number, xm: number, x2: number, y2: number): string {
  if (Math.abs(y2 - y1) < 0.5) return `M${x1} ${y1}H${x2}`;
  const r = Math.min(R, Math.abs(y2 - y1) / 2);
  const s = y2 > y1 ? 1 : -1;
  const a = xm > x1 ? 1 : -1;
  const b = x2 > xm ? 1 : -1;
  return `M${x1} ${y1}H${xm - a * r}Q${xm} ${y1} ${xm} ${y1 + s * r}V${y2 - s * r}Q${xm} ${y2} ${xm + b * r} ${y2}H${x2}`;
}

interface Props {
  view: GraphView;
  center: { ticker: string; name: string; meta: string };
  hidden: Group[];
  onToggle: (g: Group) => void;
  onOpen: (ticker: string) => void;
  /** Into the right end of the top bar (e.g. the Board/Network switch). */
  extra?: ReactNode;
}

export function BoardView({ view, center, hidden, onToggle, onOpen, extra }: Props) {
  const groups = useMemo(() => boardGroups(view), [view]);
  const [sel, setSel] = useState<string | null>(null);
  const [sources, setSources] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const fit = useRef<HTMLDivElement>(null);
  const [rootW, setRootW] = useState(1200);
  const [cw, setCw] = useState(W);

  useLayoutEffect(() => {
    const ro = new ResizeObserver(() => {
      if (root.current) setRootW(root.current.clientWidth);
      if (fit.current && fit.current.clientWidth > 0) setCw(fit.current.clientWidth);
    });
    if (root.current) ro.observe(root.current);
    if (fit.current) ro.observe(fit.current);
    return () => ro.disconnect();
  }, []);

  const vis = (g: Group) => !hidden.includes(g);
  const counts: Record<Group, number> = {
    sup: groups.sup.length,
    own: groups.own.length,
    cus: groups.cus.length,
    inv: groups.inv.length,
    comp: groups.comp.length,
  };

  // --- Diagram layout (the design's calculation) ---
  const layout = useMemo(() => {
    const col = (gs: Group[], x: number) => {
      let y = 0;
      const heads: { g: Group; x: number; y: number }[] = [];
      const nodes: (BoardItem & { x: number; y: number })[] = [];
      for (const g of gs) {
        if (!vis(g) || groups[g].length === 0) continue;
        heads.push({ g, x, y });
        y += HH;
        for (const d of groups[g]) {
          nodes.push({ ...d, x, y });
          y += NH + G;
        }
        y += GG - G;
      }
      return { heads, nodes, h: Math.max(0, y - GG) };
    };
    const L = col(["sup", "own"], 0);
    const Rt = col(["cus", "inv"], W - NW);
    const H = Math.max(L.h, Rt.h, CH + 40);
    const CX = (W - NW) / 2;
    const CY = Math.round((H - CH) / 2);
    const ports = (gs: Group[]) => {
      const v = gs.filter((g) => vis(g) && groups[g].length > 0);
      const o: Partial<Record<Group, number>> = {};
      v.forEach((g, i) => {
        o[g] = v.length === 1 ? CY + CH / 2 : CY + (CH * (i + 1)) / (v.length + 1);
      });
      return o;
    };
    const lp = ports(["sup", "own"]);
    const rp = ports(["cus", "inv"]);
    const trunk: Partial<Record<Group, number>> = { sup: CX - 96, own: CX - 56, cus: CX + NW + 56, inv: CX + NW + 96 };
    const edges = [
      ...L.nodes.map((n) => ({ rid: n.rid, g: n.g, d: elbow(n.x + NW, n.y + NH / 2, trunk[n.g]!, CX - 1, lp[n.g]!) })),
      ...Rt.nodes.map((n) => ({ rid: n.rid, g: n.g, d: elbow(CX + NW, rp[n.g]!, trunk[n.g]!, n.x - 1, n.y + NH / 2) })),
    ];
    return { L, Rt, H, CX, CY, edges };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [groups, hidden]);

  const S = Math.min(1, cw / W);
  const OX = Math.max(0, (cw - W * S) / 2);
  const hit = (rid: string) => sel === rid;
  const twoCol = rootW >= 980;

  const segments = useMemo(() => {
    const by = new Map<string, BoardItem[]>();
    for (const c of groups.comp) by.set(c.segment, [...(by.get(c.segment) ?? []), c]);
    return SEGMENT_ORDER.filter((s) => by.has(s)).map((s) => ({ name: s, items: by.get(s)! }));
  }, [groups]);

  const select = (rid: string) => (e: React.MouseEvent) => {
    e.stopPropagation();
    setSel(rid);
    setSources(false);
  };
  const open = (item: BoardItem) => (e: React.MouseEvent) => {
    e.stopPropagation();
    if (item.listed && item.ticker) onOpen(item.ticker);
  };

  const selected = sel ? Object.values(groups).flat().filter((i) => i.rid === sel) : [];
  const multiRole = useMemo(() => {
    const roles = new Map<string, Set<Group>>();
    for (const i of Object.values(groups).flat()) roles.set(i.t, new Set([...(roles.get(i.t) ?? []), i.g]));
    let best: [string, Set<Group>] | null = null;
    for (const entry of roles) if (!best || entry[1].size > best[1].size) best = entry;
    return best && best[1].size > 1 ? best : null;
  }, [groups]);

  return (
    <div ref={root} className="h-full w-full overflow-auto" style={{ background: C.bg, color: C.ink, fontFamily: SANS }}>
      {/* Top bar */}
      <header className="flex flex-wrap items-center gap-5 px-6 py-3.5" style={{ borderBottom: `1px solid ${C.line}` }}>
        <div className="flex items-baseline gap-3">
          <span style={{ fontFamily: MONO, fontWeight: 600, fontSize: 18, letterSpacing: "0.02em" }}>{center.ticker}</span>
          <span style={{ fontSize: 14, color: C.sub }}>{center.name}</span>
          {center.meta && <span style={{ fontSize: 12, color: C.faint }}>{center.meta}</span>}
        </div>
        <div style={{ width: 1, height: 20, background: "#232931" }} />
        <span style={{ fontSize: 13, fontWeight: 500 }}>Supply chain</span>
        <div className="flex-1" />
        <div className="flex flex-wrap gap-1.5">
          {(["sup", "cus", "inv", "own", "comp"] as Group[]).map((g) => {
            const on = vis(g);
            return (
              <button
                key={g}
                type="button"
                onClick={() => onToggle(g)}
                className="flex h-[30px] items-center gap-2 rounded px-2.5 transition-colors hover:!border-[#3A424D]"
                style={{
                  border: `1px solid ${on ? "#2A3038" : C.line}`,
                  background: on ? "#13171C" : "transparent",
                  color: on ? C.ink : C.faint,
                  font: `500 12px ${SANS}`,
                }}
              >
                <span style={{ width: 8, height: 8, borderRadius: 1, background: on ? GROUP_COLOR[g] : "#3A424D" }} />
                <span>{GROUP_LABEL[g]}</span>
                <span style={{ fontFamily: MONO, color: C.faint }}>{counts[g]}</span>
              </button>
            );
          })}
        </div>
        {extra}
      </header>

      <div
        className="grid items-start gap-4 px-6 pb-6 pt-4"
        style={{ gridTemplateColumns: twoCol ? "minmax(0,1fr) 300px" : "minmax(0,1fr)" }}
      >
        <div className="flex min-w-0 flex-col gap-4">
          {/* Value chain */}
          <section className="min-w-0 rounded-md" style={{ background: C.panel, border: `1px solid ${C.line}` }}>
            <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3" style={{ borderBottom: `1px solid ${C.line}` }}>
              <SectionTitle>Value chain</SectionTitle>
              <span style={{ fontSize: 12, color: C.faint }}>Arrow = direction of goods or ownership · click: details · double-click: open company</span>
            </div>
            <div onClick={() => setSel(null)} className="px-5 pb-7 pt-6">
              <div ref={fit} className="relative w-full overflow-hidden" style={{ height: Math.ceil(layout.H * S) }}>
                <div className="absolute top-0" style={{ left: OX, width: W, height: layout.H, transform: `scale(${S})`, transformOrigin: "0 0" }}>
                  <svg width={W} height={layout.H} className="pointer-events-none absolute left-0 top-0 overflow-visible">
                    <defs>
                      {(["sup", "own", "cus", "inv"] as Group[]).map((g) => (
                        <marker key={g} id={`mgt-ar-${g}`} viewBox="0 0 8 8" refX="7.5" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                          <path d="M0 0.5L8 4L0 7.5Z" fill={GROUP_COLOR[g]} />
                        </marker>
                      ))}
                    </defs>
                    {[...layout.edges]
                      .sort((a, b) => Number(hit(a.rid)) - Number(hit(b.rid)))
                      .map((e, i) => (
                        <path
                          key={i}
                          d={e.d}
                          fill="none"
                          stroke={GROUP_COLOR[e.g]}
                          strokeWidth={hit(e.rid) ? 1.75 : 1.15}
                          strokeOpacity={sel ? (hit(e.rid) ? 1 : 0.14) : 0.7}
                          strokeLinejoin="round"
                          markerEnd={`url(#mgt-ar-${e.g})`}
                        />
                      ))}
                  </svg>

                  {[...layout.L.heads, ...layout.Rt.heads].map((h) => (
                    <div
                      key={h.g}
                      className="absolute flex items-center gap-2"
                      style={{ left: h.x, top: h.y, width: NW, height: 20, fontSize: 11, fontWeight: 600, letterSpacing: "0.08em", textTransform: "uppercase", color: C.sub }}
                    >
                      <span style={{ width: 8, height: 8, borderRadius: 1, background: GROUP_COLOR[h.g] }} />
                      <span>{GROUP_LABEL[h.g]}</span>
                      <span style={{ fontFamily: MONO, fontWeight: 400, color: C.faint, letterSpacing: 0 }}>{counts[h.g]}</span>
                    </div>
                  ))}

                  {[...layout.L.nodes, ...layout.Rt.nodes].map((n) => (
                    <div
                      key={n.id}
                      onClick={select(n.rid)}
                      onDoubleClick={open(n)}
                      title={n.listed ? "Click: details · double-click: open company" : "Click: details"}
                      className="absolute flex cursor-pointer items-center gap-2.5 px-3 transition-[opacity,border-color] duration-150 hover:!border-[#4A535F]"
                      style={{
                        left: n.x,
                        top: n.y,
                        width: NW,
                        height: NH,
                        background: hit(n.rid) ? C.cardSel : C.card,
                        border: `1px solid ${hit(n.rid) ? GROUP_COLOR[n.g] : C.cardBorder}`,
                        borderRadius: 4,
                        opacity: sel && !hit(n.rid) ? 0.4 : 1,
                      }}
                    >
                      <span style={{ width: 6, height: 6, borderRadius: 1, flex: "none", background: GROUP_COLOR[n.g] }} />
                      <span className="truncate" style={{ fontFamily: MONO, fontSize: 12.5, fontWeight: 600, color: C.ink, flex: "none", maxWidth: n.listed ? undefined : 150 }}>
                        {n.t}
                      </span>
                      <span className="min-w-0 truncate" style={{ fontSize: 11.5, color: C.name }}>
                        {n.share !== null ? `${String(n.share)}% of rev.` : n.n}
                      </span>
                    </div>
                  ))}

                  <div
                    onClick={(e) => {
                      e.stopPropagation();
                      setSel(null);
                    }}
                    className="absolute flex flex-col justify-between"
                    style={{
                      left: layout.CX,
                      top: layout.CY,
                      width: NW,
                      height: CH,
                      background: "#151A20",
                      border: "1px solid #3A424D",
                      borderRadius: 4,
                      padding: "14px 16px",
                      boxShadow: `0 0 0 4px ${C.panel}`,
                    }}
                  >
                    <div className="flex flex-col gap-0.5">
                      <span style={{ fontFamily: MONO, fontSize: 20, fontWeight: 600, letterSpacing: "0.02em" }}>{center.ticker}</span>
                      <span className="truncate" style={{ fontSize: 12, color: C.sub }}>{center.name}</span>
                    </div>
                    <div className="grid grid-cols-2" style={{ gap: "6px 12px", borderTop: "1px solid #262C34", paddingTop: 10 }}>
                      {(["sup", "cus", "inv", "own"] as Group[]).map((g) => (
                        <div key={g} className="flex justify-between" style={{ fontSize: 11, color: C.name }}>
                          <span>{GROUP_LABEL[g]}</span>
                          <span style={{ fontFamily: MONO, color: C.value }}>{counts[g]}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          {/* Competitors */}
          {vis("comp") && groups.comp.length > 0 && (
            <section className="rounded-md" style={{ background: C.panel, border: `1px solid ${C.line}` }}>
              <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3" style={{ borderBottom: `1px solid ${C.line}` }}>
                <div className="flex items-center gap-2">
                  <span style={{ width: 8, height: 8, borderRadius: 1, background: GROUP_COLOR.comp }} />
                  <SectionTitle>Competitors</SectionTitle>
                  <span style={{ fontFamily: MONO, fontSize: 12, color: C.faint }}>{counts.comp}</span>
                </div>
                <span style={{ fontSize: 12, color: C.faint }}>No goods flow — grouped by segment</span>
              </div>
              <div className="grid gap-px" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(200px,1fr))", background: C.line }}>
                {segments.map((sg) => (
                  <div key={sg.name} className="flex flex-col gap-2 px-4 py-3.5" style={{ background: C.panel }}>
                    <span style={{ fontSize: 11, color: C.faint, fontWeight: 500 }}>{sg.name}</span>
                    <div className="flex flex-col gap-0.5">
                      {sg.items.map((c) => (
                        <div
                          key={c.id}
                          onClick={select(c.rid)}
                          onDoubleClick={open(c)}
                          className="-mx-2 flex h-7 cursor-pointer items-center gap-2.5 rounded-[3px] px-2 hover:!bg-[#171C22]"
                          style={{ background: hit(c.rid) ? "#1A2027" : "transparent", opacity: sel && !hit(c.rid) ? 0.45 : 1 }}
                        >
                          <span className="truncate" style={{ fontFamily: MONO, fontSize: 12, fontWeight: 600, width: 76, flex: "none", color: C.ink }}>
                            {c.t}
                          </span>
                          <span className="truncate" style={{ fontSize: 12, color: C.name }}>
                            {c.listed ? c.n : "not listed"}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>

        {/* Details */}
        <aside className="rounded-md" style={{ background: C.panel, border: `1px solid ${C.line}`, position: twoCol ? "sticky" : "static", top: 16 }}>
          <div className="px-4 py-3" style={{ borderBottom: `1px solid ${C.line}` }}>
            <SectionTitle>Details</SectionTitle>
          </div>
          {selected.length > 0 ? (
            <Details
              items={selected}
              centerTicker={center.ticker}
              view={view}
              sources={sources}
              onSources={() => setSources((s) => !s)}
              onOpen={() => selected[0].listed && selected[0].ticker && onOpen(selected[0].ticker)}
            />
          ) : (
            <div className="flex flex-col gap-3 p-4">
              <span style={{ fontSize: 13, color: C.sub, lineHeight: 1.5 }}>
                Select a company in the diagram or the competitor list to see all its relationships with {center.ticker} and the sources.
              </span>
              {multiRole && (
                <span style={{ fontSize: 12, color: C.faint, lineHeight: 1.5 }}>
                  The same company can appear in several roles — e.g. {multiRole[0]} is a{" "}
                  {[...multiRole[1]].map((g) => ROLE_NAME[g].toLowerCase()).join(", ")}.
                </span>
              )}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}

const ROLE_NAME: Record<Group, string> = {
  sup: "Supplier",
  own: "Owner",
  cus: "Customer",
  inv: "Investee",
  comp: "Competitor",
};

function roleSentence(g: Group, center: string, segment: string): string {
  switch (g) {
    case "sup":
      return `Supplies ${center}`;
    case "own":
      return `Owns a stake in ${center}`;
    case "cus":
      return `Buys from ${center}`;
    case "inv":
      return `${center} owns a stake`;
    default:
      return `Competes in ${segment.toLowerCase()}`;
  }
}

function Details({
  items,
  centerTicker,
  view,
  sources,
  onSources,
  onOpen,
}: {
  items: BoardItem[];
  centerTicker: string;
  view: GraphView;
  sources: boolean;
  onSources: () => void;
  onOpen: () => void;
}) {
  const first = items[0];
  const ids = new Set(items.map((i) => i.id));
  const evidence: { g: Group; edge: GraphEdge }[] = [];
  for (const e of view.edges) {
    const other = e.from === view.center ? e.to : e.to === view.center ? e.from : null;
    const item = other && ids.has(other) ? items.find((i) => i.id === other) : undefined;
    if (item) evidence.push({ g: item.g, edge: e });
  }
  const groupsSeen = [...new Set(items.map((i) => i.g))];
  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex flex-col gap-1">
        <span style={{ fontFamily: MONO, fontSize: 20, fontWeight: 600 }}>{first.t}</span>
        <span style={{ fontSize: 13, color: C.sub }}>{first.listed ? first.n : first.ticker ?? "Not listed"}</span>
      </div>
      <div className="flex flex-col gap-2">
        <span style={{ fontSize: 11, color: C.faint, fontWeight: 500 }}>Relationships with {centerTicker}</span>
        {groupsSeen.map((g) => {
          const item = items.find((i) => i.g === g)!;
          return (
            <div key={g} className="flex flex-col gap-[3px] rounded px-3 py-2.5" style={{ background: "#13171C", border: "1px solid #1F252C" }}>
              <div className="flex items-center gap-2">
                <span style={{ width: 8, height: 8, borderRadius: 1, background: GROUP_COLOR[g] }} />
                <span style={{ fontSize: 12.5, fontWeight: 500 }}>{ROLE_NAME[g]}</span>
                {item.share !== null && (
                  <span className="ml-auto" style={{ fontFamily: MONO, fontSize: 11.5, color: GROUP_COLOR[g] }}>
                    {String(item.share)}% of rev.
                  </span>
                )}
              </div>
              <span style={{ fontSize: 12, color: C.name }}>{roleSentence(g, centerTicker, item.segment)}</span>
            </div>
          );
        })}
      </div>
      <div className="flex gap-2">
        <button
          type="button"
          onClick={onOpen}
          disabled={!first.listed}
          className="h-8 flex-1 rounded transition-colors enabled:hover:!bg-[#224270] disabled:opacity-40"
          style={{ border: "1px solid #3A6FB8", background: "#1B3556", color: C.ink, font: `500 12px ${SANS}` }}
        >
          Open company
        </button>
        <button
          type="button"
          onClick={onSources}
          className="h-8 flex-1 rounded transition-colors hover:!border-[#3A424D]"
          style={{ border: `1px solid ${sources ? "#3A424D" : "#2A3038"}`, background: sources ? "#13171C" : "transparent", color: C.value, font: `500 12px ${SANS}` }}
        >
          Sources {evidence.length ? `(${evidence.reduce((a, x) => a + x.edge.evidence.length, 0)})` : ""}
        </button>
      </div>
      {sources && (
        <div className="flex flex-col gap-3">
          {evidence.length === 0 && <span style={{ fontSize: 12, color: C.faint }}>No sources with these filters.</span>}
          {evidence.map(({ g, edge }) =>
            edge.evidence.map((ev, i) => (
              <figure key={`${edge.id}-${i}`} className="flex flex-col gap-1">
                <span style={{ fontSize: 11, color: GROUP_COLOR[g], fontWeight: 500 }}>{ROLE_NAME[g]}</span>
                <blockquote className="rounded px-3 py-2" style={{ background: C.bg, border: "1px solid #1F252C", fontSize: 11.5, lineHeight: 1.55, color: C.sub }}>
                  “{ev.text}”
                </blockquote>
                <figcaption style={{ fontFamily: MONO, fontSize: 10, color: C.faint }}>{ev.source}</figcaption>
              </figure>
            )),
          )}
        </div>
      )}
    </div>
  );
}

function SectionTitle({ children }: { children: ReactNode }) {
  return <span style={{ fontSize: 12, fontWeight: 600, letterSpacing: "0.08em", textTransform: "uppercase", color: C.sub }}>{children}</span>;
}

// Abbreviations and brands that should be written in capitals.
const KEEP_UPPER = new Set(["NVIDIA", "ASML", "TSMC", "SK", "IBM", "HP", "AMD", "LG", "ABB", "SAP", "AT&T", "BYD"]);
const SUFFIX = /,?\s+(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|plc|n\.?v|s\.?a|ag|se|holdings?|group)\.?$/i;

/** Filing name for display: SEC ALL CAPS to normal case, legal form removed. */
export function prettyName(name: string): string {
  // SEC's state suffix ("QUALCOMM INC/DE") is removed first.
  let out = name.trim().replace(/\s*\/[A-Z]{2,3}\s*$/i, "");
  if (out === out.toUpperCase() && /[A-Z]{3}/.test(out)) {
    out = out
      .split(/\s+/)
      .map((w) => {
        const bare = w.replace(/[^A-Z&]/g, "");
        if (KEEP_UPPER.has(bare) || bare.length <= 3) return w;
        return w.charAt(0) + w.slice(1).toLowerCase();
      })
      .join(" ");
  }
  for (let i = 0; i < 2; i++) {
    const trimmed = out.replace(SUFFIX, "");
    if (trimmed.length >= 3) out = trimmed;
  }
  return out.replace(/[,/]+$/, "").trim();
}

function shortName(name: string): string {
  return name.replace(/,?\s+(inc|corp|corporation|ltd|limited|llc|plc|co|company|holdings|group)\.?$/i, "").slice(0, 22);
}
