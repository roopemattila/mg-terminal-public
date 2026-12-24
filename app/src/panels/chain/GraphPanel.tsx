import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { IDockviewPanelProps } from "dockview-react";
import { ExternalLink, LayoutGrid, Share2, X } from "lucide-react";
import type { Options } from "vis-network/standalone";

import { useGraph, type GraphEdge, type GraphNode, type NodeDetail } from "@/api/chain";
import { useHeader } from "@/api/hooks";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, setPanelTicker, usePanelTicker } from "../common";
import { BoardView, prettyName, type Group } from "./BoardView";
import {
  ALL_TYPES,
  CONFIDENCE_STEPS,
  DEFAULT_TYPES,
  FONT,
  RELATION_COLORS,
  RELATION_LABEL,
  edgeHint,
  graphQuery,
  isLabelNode,
  toggleType,
  visEdges,
  visNodes,
} from "./graph";
import { VisNetwork, type Hover } from "./VisNetwork";

const TYPE_PLURAL: Record<string, string> = {
  supplier: "Suppliers",
  customer: "Customers",
  competitor: "Competitors",
  subsidiary: "Subsidiaries",
  investment: "Investments",
  owner: "Owners",
};

/**
 * Supply chain in two modes:
 *  - Board (default): direct counterparties by role, goods flow from left to right.
 *  - Network: vis-network for multi-step exploration (layout from the backend,
 *    the same ui/network.py logic as in the old Streamlit view).
 * A click opens the sources in a side panel, a double-click on a listed company switches
 * the panel's (and link group's) company.
 */
export function GraphPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  // Own key (chainMode): an old "view" value was left in the workspace from a test run and opened
  // the panel as a network; the default is always Board.
  const mode: "board" | "graph" = params.chainMode === "graph" ? "graph" : "board";
  const base = graphQuery(params);
  const q = mode === "board" ? { ...base, radius: 1, radial: true, grouped: true, types: DEFAULT_TYPES } : base;
  const { data, error, isPending, isFetching } = useGraph(ticker, q);
  const header = useHeader(ticker);
  const hidden = (Array.isArray(params.hidden) ? params.hidden : []) as Group[];
  const [selected, setSelected] = useState<{ kind: "node" | "edge"; id: string } | null>(null);

  useEffect(() => setSelected(null), [ticker, mode]);

  const set = (patch: Record<string, unknown>) => api.updateParameters({ ...params, ...patch });

  const nodes = useMemo(() => (data ? visNodes(data) : []), [data]);
  const edges = useMemo(() => (data ? visEdges(data) : []), [data]);
  const options = useMemo(() => {
    const o = (data?.options ?? {}) as Options;
    return {
      ...o,
      nodes: { ...(o.nodes as object), font: { face: FONT } },
      interaction: { ...(o.interaction as object), hover: true, zoomView: true, dragView: true },
    } as Options;
  }, [data]);
  const nodeById = useMemo(() => new Map((data?.nodes ?? []).map((n) => [n.id, n])), [data]);
  const edgeById = useMemo(() => new Map((data?.edges ?? []).map((e) => [e.id, e])), [data]);
  const typeCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const n of data?.nodes ?? []) if (n.step === 1 && n.role) counts[n.role] = (counts[n.role] ?? 0) + 1;
    return counts;
  }, [data]);

  const hint = (h: Hover) => {
    if (h.kind === "node") return isLabelNode(h.id) ? null : (nodeById.get(h.id)?.title ?? null);
    const e = edgeById.get(h.id);
    return e ? edgeHint(e) : null;
  };

  const open = (n: GraphNode | undefined) => {
    if (n?.listed && n.ticker && n.step > 0) setPanelTicker(params, api, n.ticker);
  };

  const detail = selected?.kind === "node" && !isLabelNode(selected.id) ? data?.details[selected.id] : undefined;
  const detailNode = selected?.kind === "node" ? nodeById.get(selected.id) : undefined;
  const edge = selected?.kind === "edge" ? edgeById.get(selected.id) : undefined;

  const modeSwitch = (
    <Segmented
      value={mode}
      options={[
        { value: "board", label: "Board", icon: <LayoutGrid size={12} /> },
        { value: "graph", label: "Network", icon: <Share2 size={12} /> },
      ]}
      onChange={(v) => set({ chainMode: v })}
    />
  );

  if (mode === "board") {
    if (isPending || error || !data || data.nodes.length === 0) {
      return (
        <div className="flex h-full w-full flex-col bg-bg">
          <div className="flex justify-end border-b border-border px-3 py-1.5">{modeSwitch}</div>
          <div className="p-4">
            {isPending ? <Loading rows={4} /> : error ? <ErrorNote error={error} /> : <p className="text-[12px] text-faint">The company has no relationships.</p>}
          </div>
        </div>
      );
    }
    const h = header.data;
    const exchange = h?.exchange?.split(",")[0].trim().toUpperCase() ?? "";
    return (
      <BoardView
        view={data}
        center={{
          ticker,
          name: prettyName(h?.name ?? nodeById.get(data.center)?.name ?? ticker),
          meta: [exchange, h?.sic_description].filter(Boolean).join(" · "),
        }}
        hidden={hidden}
        onToggle={(g) => set({ hidden: hidden.includes(g) ? hidden.filter((x) => x !== g) : [...hidden, g] })}
        onOpen={(t) => setPanelTicker(params, api, t)}
        extra={modeSwitch}
      />
    );
  }

  return (
    <div className="flex h-full w-full flex-col bg-bg">
      {/* Toolbar */}
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border px-3 py-1.5">
        {modeSwitch}
        <Divider />
        <div className="flex flex-wrap items-center gap-1">
          {ALL_TYPES.map((t) => {
            const on = q.types.includes(t);
            const n = typeCounts[t];
            return (
              <button
                key={t}
                type="button"
                onClick={() => set({ types: toggleType(q.types, t) })}
                title={on ? "Hide" : "Show"}
                className={cn(
                  "flex h-6 items-center gap-1.5 rounded-full border px-2 text-[11px] transition",
                  on ? "border-border-strong bg-surface-2 text-ink" : "border-border text-faint hover:text-muted",
                )}
              >
                <span className="size-1.5 rounded-full" style={{ background: RELATION_COLORS[t], opacity: on ? 1 : 0.35 }} />
                {TYPE_PLURAL[t]}
                {on && n ? <span className="num text-[10px] text-faint">{n}</span> : null}
              </button>
            );
          })}
        </div>
        <Divider />
        <Segmented
          value={q.minConfidence}
          title="How clearly the filing states the relationship (the extraction's estimate)"
          options={CONFIDENCE_STEPS.filter((c) => c <= 0.7).map((c) => ({
            value: c,
            label: c === 0 ? "All" : `≥ ${c.toFixed(1)}`,
          }))}
          onChange={(v) => set({ minConfidence: v })}
        />
        {mode === "graph" && (
          <>
            <Divider />
            <Segmented
              value={q.radius}
              options={[1, 2, 3].map((r) => ({ value: r, label: `${r} step${r > 1 ? "s" : ""}` }))}
              onChange={(r) => set({ radius: r })}
            />
            <Toggle on={q.grouped} onChange={(v) => set({ grouped: v })} label="Group" title="Each relationship type in its own sector; off = free layout" />
            <Toggle on={!q.radial} onChange={(v) => set({ radial: !v })} label="Counterparty links" title="Also show relationships among the counterparties" />
          </>
        )}
        <div className="num ml-auto whitespace-nowrap text-[11px] text-faint">
          {data ? `${data.direct} direct counterparties` : ""}
          {mode === "graph" && data ? ` · ${data.count} in view` : ""}
          {isFetching ? " · updating…" : ""}
        </div>
      </div>

      {/* Content */}
      <div className="relative min-h-0 flex-1">
        {isPending ? (
          <div className="p-4">
            <Loading rows={4} />
          </div>
        ) : error ? (
          <div className="p-4">
            <ErrorNote error={error} />
          </div>
        ) : data.nodes.length === 0 ? (
          <div className="grid h-full place-items-center text-[12px] text-faint">The company has no relationships with these filters.</div>
        ) : (
          <>
            <VisNetwork
              nodes={nodes}
              edges={edges}
              options={options}
              hint={hint}
              onSelect={setSelected}
              onDoubleClick={(id) => open(nodeById.get(id))}
            />
            <Legend types={ALL_TYPES.filter((t) => typeCounts[t])} />
          </>
        )}
        {detail && (
          <Drawer onClose={() => setSelected(null)}>
            <NodeDetails
              detail={detail}
              center={selected?.id === data?.center}
              onOpen={detail.listed && selected?.id !== data?.center ? () => open(detailNode) : undefined}
            />
          </Drawer>
        )}
        {edge && (
          <Drawer onClose={() => setSelected(null)}>
            <EdgeDetails edge={edge} />
          </Drawer>
        )}
      </div>
    </div>
  );
}

const Divider = () => <span className="hidden h-4 w-px bg-border sm:block" />;

function Segmented<T extends number | string>({
  value,
  options,
  onChange,
  title,
}: {
  value: T;
  options: { value: T; label: string; icon?: ReactNode }[];
  onChange: (v: T) => void;
  title?: string;
}) {
  return (
    <div title={title} className="flex h-6 items-center gap-0.5 rounded-md border border-border bg-surface p-0.5">
      {options.map((o) => (
        <button
          key={String(o.value)}
          type="button"
          onClick={() => onChange(o.value)}
          className={cn(
            "flex h-full items-center gap-1 rounded px-2 text-[11px] transition",
            o.value === value ? "bg-surface-2 text-ink shadow-[inset_0_0_0_1px_var(--color-border-strong)]" : "text-muted hover:text-ink",
          )}
        >
          {o.icon}
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ on, onChange, label, title }: { on: boolean; onChange: (v: boolean) => void; label: string; title?: string }) {
  return (
    <button
      type="button"
      title={title}
      onClick={() => onChange(!on)}
      className={cn(
        "flex h-6 items-center gap-1.5 rounded-md border px-2 text-[11px] transition",
        on ? "border-accent/40 bg-accent/10 text-accent" : "border-border text-muted hover:text-ink",
      )}
    >
      <span className={cn("relative h-3 w-5 rounded-full transition", on ? "bg-accent/60" : "bg-border-strong")}>
        <span className={cn("absolute top-0.5 size-2 rounded-full bg-ink transition-all", on ? "left-2.5" : "left-0.5")} />
      </span>
      {label}
    </button>
  );
}

/** Side panel on the right edge: sources and relationships. */
function Drawer({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  return (
    <aside className="absolute inset-y-0 right-0 z-30 flex w-[min(380px,92%)] flex-col border-l border-border-strong bg-surface shadow-[-16px_0_40px_rgba(0,0,0,.45)]">
      <button
        type="button"
        onClick={onClose}
        title="Close (Esc)"
        className="absolute right-2.5 top-2.5 z-10 grid size-6 place-items-center rounded text-faint hover:bg-surface-2 hover:text-ink"
      >
        <X size={14} />
      </button>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3.5">{children}</div>
    </aside>
  );
}

function Pill({ children, color }: { children: ReactNode; color?: string }) {
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 px-2 py-0.5 text-[10.5px] text-muted"
      style={color ? { color, borderColor: `${color}55` } : undefined}
    >
      {children}
    </span>
  );
}

function Quote({ text, source }: { text: string; source: string }) {
  return (
    <figure className="mt-2">
      <blockquote className="rounded-md border border-border bg-bg px-3 py-2 text-[11.5px] leading-relaxed text-muted">“{text}”</blockquote>
      <figcaption className="num mt-1 text-[10px] text-faint">{source}</figcaption>
    </figure>
  );
}

function NodeDetails({ detail, center, onOpen }: { detail: NodeDetail; center: boolean; onOpen?: () => void }) {
  const byType = new Map<string, NodeDetail["relations"]>();
  for (const r of detail.relations) byType.set(r.type, [...(byType.get(r.type) ?? []), r]);
  return (
    <div>
      <div className="pr-7">
        <div className="num text-[17px] font-semibold text-ink">{detail.listed ? detail.ticker : detail.name}</div>
        {detail.listed && <div className="text-[12px] text-muted">{detail.name}</div>}
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        <Pill>{detail.listed ? "Listed" : "Not listed"}</Pill>
        {!center && <Pill>{detail.step === 1 ? "Direct counterparty" : `${detail.step} steps`}</Pill>}
      </div>
      {onOpen && (
        <button
          type="button"
          onClick={onOpen}
          className="mt-3 flex h-7 items-center gap-1.5 rounded-md border border-accent/40 bg-accent/10 px-2.5 text-[11.5px] text-accent hover:bg-accent/20"
        >
          <ExternalLink size={12} /> Open {detail.ticker}
        </button>
      )}
      {detail.relations.length === 0 && <p className="mt-4 text-[12px] text-faint">No relationships with these filters.</p>}
      {[...byType.entries()].map(([type, rels]) => (
        <section key={type} className="mt-4">
          <h4 className="flex items-center gap-2 text-[10.5px] font-semibold uppercase tracking-[0.12em]" style={{ color: RELATION_COLORS[type] }}>
            {RELATION_LABEL[type] ?? type}
            <span className="num text-faint">{rels.length}</span>
          </h4>
          {rels.map((r, i) => (
            <div key={i} className="mt-2 border-t border-border pt-2">
              <div className="flex items-baseline justify-between gap-2 text-[12px] text-ink">
                <span>
                  {r.direction === "out" ? "→" : "←"} {r.other}
                </span>
                {r.share_pct ? <span className="num text-[11px] font-semibold" style={{ color: RELATION_COLORS[type] }}>{String(r.share_pct)}%</span> : null}
              </div>
              <Quote text={r.evidence} source={r.source} />
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}

function EdgeDetails({ edge }: { edge: GraphEdge }) {
  return (
    <div>
      <div className="pr-7 text-[14px] font-semibold" style={{ color: RELATION_COLORS[edge.type] ?? "#8a94a6" }}>
        {edge.header}
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        <Pill color={RELATION_COLORS[edge.type]}>{RELATION_LABEL[edge.type] ?? edge.type}</Pill>
        <Pill>confidence {edge.confidence.toFixed(2)}</Pill>
        <Pill>{edge.evidence.length} sources</Pill>
      </div>
      {edge.evidence.map((ev, i) => (
        <Quote key={i} text={ev.text} source={ev.source} />
      ))}
    </div>
  );
}

function Legend({ types }: { types: string[] }) {
  return (
    <div className="pointer-events-none absolute bottom-3 left-3 z-10 flex max-w-[calc(100%-24px)] flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-border bg-surface/90 px-2.5 py-1.5 text-[10.5px] text-muted backdrop-blur-sm">
      {types.map((t) => (
        <span key={t} className="flex items-center gap-1.5">
          <span className="h-[2px] w-3.5 rounded" style={{ background: RELATION_COLORS[t] }} />
          {TYPE_PLURAL[t]}
        </span>
      ))}
      <span className="text-faint">· arrow = direction of goods or ownership · click: sources · double-click: open</span>
    </div>
  );
}
