// vis-network in React: dark canvas, the network is fitted to the panel size
// (ResizeObserver -> fit), own hover tooltips and clicks. Used by
// the Supply chain and Themes panels.
import { useEffect, useRef, useState } from "react";
import { Network, type Options } from "vis-network/standalone";

import type { VisEdge, VisNode } from "./graph";

export interface Hover {
  kind: "node" | "edge";
  id: string;
  x: number;
  y: number;
}

export interface VisNetworkProps {
  nodes: VisNode[];
  edges: VisEdge[];
  options: Options;
  /** Click on a node, an edge or empty space (null). */
  onSelect?: (sel: { kind: "node" | "edge"; id: string } | null) => void;
  onDoubleClick?: (nodeId: string) => void;
  /** Tooltip text; null = no tooltip. */
  hint?: (hover: Hover) => string | null;
}

export function VisNetwork({ nodes, edges, options, onSelect, onDoubleClick, hint }: VisNetworkProps) {
  const host = useRef<HTMLDivElement>(null);
  const net = useRef<Network | null>(null);
  const handlers = useRef({ onSelect, onDoubleClick });
  handlers.current = { onSelect, onDoubleClick };
  const [hover, setHover] = useState<Hover | null>(null);

  useEffect(() => {
    if (!host.current) return;
    const instance = new Network(host.current, { nodes: [], edges: [] }, {});
    net.current = instance;
    const fit = () => instance.fit({ animation: false });

    instance.on("click", (p: { nodes: string[]; edges: string[] }) => {
      if (p.nodes.length) handlers.current.onSelect?.({ kind: "node", id: String(p.nodes[0]) });
      else if (p.edges.length) handlers.current.onSelect?.({ kind: "edge", id: String(p.edges[0]) });
      else handlers.current.onSelect?.(null);
    });
    instance.on("doubleClick", (p: { nodes: string[] }) => {
      if (p.nodes.length) handlers.current.onDoubleClick?.(String(p.nodes[0]));
    });
    type HoverEvent = { node?: string; edge?: string; pointer: { DOM: { x: number; y: number } } };
    instance.on("hoverNode", (p: HoverEvent) =>
      setHover({ kind: "node", id: String(p.node), x: p.pointer.DOM.x, y: p.pointer.DOM.y }),
    );
    instance.on("hoverEdge", (p: HoverEvent) =>
      setHover({ kind: "edge", id: String(p.edge), x: p.pointer.DOM.x, y: p.pointer.DOM.y }),
    );
    instance.on("blurNode", () => setHover(null));
    instance.on("blurEdge", () => setHover(null));
    instance.on("dragStart", () => setHover(null));
    instance.on("zoom", () => setHover(null));
    // Physics (free layout): when the layout is done, the network is stopped and fitted.
    instance.on("stabilizationIterationsDone", () => {
      instance.setOptions({ physics: { enabled: false } });
      fit();
    });

    let timer: number | undefined;
    const observer = new ResizeObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        instance.redraw();
        fit();
      }, 60);
    });
    observer.observe(host.current);
    return () => {
      window.clearTimeout(timer);
      observer.disconnect();
      instance.destroy();
      net.current = null;
    };
  }, []);

  useEffect(() => {
    const instance = net.current;
    if (!instance) return;
    setHover(null);
    instance.setOptions({ ...options, autoResize: true, height: "100%", width: "100%" });
    instance.setData({ nodes, edges });
    instance.fit({ animation: false });
  }, [nodes, edges, options]);

  const text = hover && hint ? hint(hover) : null;
  const width = host.current?.clientWidth ?? 0;
  const height = host.current?.clientHeight ?? 0;
  return (
    <div className="relative h-full w-full overflow-hidden bg-bg">
      <div ref={host} className="absolute inset-0" />
      {hover && text && (
        <div
          className="pointer-events-none absolute z-30 max-w-[min(420px,80%)] whitespace-pre-wrap break-words rounded-md border border-border-strong bg-surface-2 px-2.5 py-1.5 text-[11.5px] leading-snug text-ink shadow-[0_8px_24px_rgba(0,0,0,.5)]"
          style={{
            left: hover.x > width * 0.6 ? undefined : hover.x + 14,
            right: hover.x > width * 0.6 ? width - hover.x + 14 : undefined,
            top: hover.y > height * 0.6 ? undefined : hover.y + 14,
            bottom: hover.y > height * 0.6 ? height - hover.y + 14 : undefined,
          }}
        >
          {text}
        </div>
      )}
    </div>
  );
}
