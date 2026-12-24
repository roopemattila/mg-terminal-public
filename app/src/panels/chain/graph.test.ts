import { describe, expect, it } from "vitest";

import type { GraphView } from "@/api/chain";
import { DEFAULT_TYPES, edgeHint, graphQuery, themeEdges, toggleType, visEdges, visNodes } from "./graph";

const VIEW: GraphView = {
  center: "nvidia",
  colors: {},
  options: {},
  group_by_type: true,
  nodes: [
    {
      id: "nvidia", label: "NVDA", title: "NVIDIA\n0 steps from center", shape: "box",
      color: { background: "#e7eaf0", border: "#e7eaf0" }, font: { color: "#0a0d12", size: 16 }, borderWidth: 2,
      x: 0, y: 0, physics: false, real_id: "nvidia", name: "NVIDIA", ticker: "NVDA", listed: true, role: null, step: 0, revenue: null,
    },
    {
      id: "tsmc", label: "Taiwan Semiconductor", title: "TSMC", shape: "box",
      color: { background: "#161b24", border: "#3fb950" }, font: { color: "#e7eaf0", size: 13 }, borderWidth: 2,
      x: -378, y: 0, physics: false, real_id: "tsmc", name: "TSMC", ticker: null, listed: false, role: "supplier", step: 1, revenue: null,
    },
  ],
  edges: [
    {
      id: "e0", from: "tsmc", to: "nvidia", color: "#3fb950", title: "x", width: 2.8,
      arrows: { to: { enabled: true, scaleFactor: 0.7 } }, type: "supplier", share_pct: null, confidence: 0.9,
      header: "TSMC supplies -> NVDA",
      evidence: [{ text: "a".repeat(400), source: "f1 (2025)" }, { text: "second", source: "f2 (2025)" }],
    },
  ],
  labels: [{ id: "__label__supplier", category: "supplier", label: "SUPPLIER", x: -600, y: 0, color: "#3fb950" }],
  details: {},
  count: 2,
  direct: 1,
};

describe("network graph", () => {
  it("nodes without vis tooltip, headings as text nodes", () => {
    const nodes = visNodes(VIEW);
    expect(nodes.map((n) => n.id)).toEqual(["nvidia", "tsmc", "__label__supplier"]);
    expect(nodes[0]).not.toHaveProperty("title");
    expect(nodes[1]).toMatchObject({ x: -378, y: 0, physics: false });
    expect(nodes[2]).toMatchObject({ shape: "text", label: "SUPPLIERS" }); // sector headings
    expect(nodes[0]).toMatchObject({ color: { border: "#f5a623" } }); // centre highlighted
  });

  it("edges: colour, arrow and width from the backend", () => {
    const [e] = visEdges(VIEW);
    // Width and arrow more subdued than the backend's pyvis values (2.8 / 0.7).
    expect(e).toMatchObject({ id: "e0", from: "tsmc", to: "nvidia" });
    expect(e.width).toBeCloseTo(2.24);
    expect(e.arrows).toEqual({ to: { enabled: true, scaleFactor: 0.55 } });
    expect(e).not.toHaveProperty("title");
  });

  it("edge tooltip shortens the quote and mentions the rest", () => {
    const hint = edgeHint(VIEW.edges[0], 100);
    expect(hint.startsWith("TSMC supplies -> NVDA\n\n")).toBe(true);
    expect(hint).toContain("…");
    expect(hint).toContain("+1 more");
  });

  it("settings from parameters with defaults", () => {
    expect(graphQuery({ link: null, ticker: "NVDA" })).toEqual({
      radius: 1, minConfidence: 0.3, types: DEFAULT_TYPES, radial: true, grouped: true,
    });
    const q = graphQuery({ link: "red", ticker: "", radius: 2, minConfidence: 0, types: ["supplier", "nosuch"], grouped: false });
    expect(q).toMatchObject({ radius: 2, minConfidence: 0, types: ["supplier"], grouped: false });
    expect(graphQuery({ link: null, ticker: "", radius: 7 }).radius).toBe(1);
  });

  it("type selection keeps the standard order", () => {
    expect(toggleType(["customer"], "supplier")).toEqual(["supplier", "customer"]);
    expect(toggleType(["supplier", "customer"], "supplier")).toEqual(["customer"]);
  });

  it("theme network: competitor dashed without an arrow", () => {
    const [comp, sup] = themeEdges([
      { id: "t0", from: "a", to: "b", type: "competitor", color: "#f0883e", count: 1, evidence: "" },
      { id: "t1", from: "a", to: "b", type: "supplier", color: "#3fb950", count: 9, evidence: "" },
    ]);
    expect(comp).toMatchObject({ dashes: true, width: 1, arrows: { to: { enabled: false, scaleFactor: 0.7 } } });
    expect(sup).toMatchObject({ dashes: false, width: 3.5 });
  });
});

describe("board", () => {
  it("groups direct counterparties, largest first, share beats size; elbow edge", async () => {
    const { boardGroups, elbow } = await import("./BoardView");
    const node = (id: string, role: string, revenue: number | null, step = 1, segment = "Other") =>
      ({ id, label: id, title: "", shape: "box", color: { background: "", border: "" }, font: { color: "", size: 12 },
         real_id: id.split("::")[0], name: id, ticker: id.toUpperCase(), listed: true, role, step, revenue, segment }) as never;
    const edge = (id: string, from: string, to: string, type: string, share: number | null = null) =>
      ({ id, from, to, color: "", title: "", width: 1, arrows: { to: { enabled: true, scaleFactor: 1 } }, type,
         share_pct: share, confidence: 0.9, header: "", evidence: [{ text: "x", source: "y" }] }) as never;
    const view = {
      center: "c", colors: {}, options: {}, group_by_type: true, labels: [], details: {}, count: 6, direct: 5,
      nodes: [node("c", "", 1e12, 0), node("a", "supplier", 1e9), node("b", "supplier", 5e10),
              node("k", "customer", 1e8), node("m", "customer", 9e11), node("far", "supplier", 1e13, 2),
              node("x", "competitor", 1e9, 1, "Semiconductors")],
      edges: [edge("e1", "a", "c", "supplier"), edge("e2", "b", "c", "supplier"),
              edge("e3", "c", "k", "supplier", 22), edge("e4", "c", "m", "supplier")],
    } as never;
    const g = boardGroups(view);
    expect(g.sup.map((c) => c.id)).toEqual(["b", "a"]);   // the second-degree "far" is not included
    expect(g.cus.map((c) => c.id)).toEqual(["k", "m"]);   // 22% share before size
    expect(g.cus[0].share).toBe(22);
    expect(g.comp[0].segment).toBe("Semiconductors");
    expect(elbow(0, 10, 50, 100, 10)).toBe("M0 10H100");     // straight
    expect(elbow(0, 0, 50, 100, 40)).toMatch(/^M0 0H42Q50 0 50 8V32Q50 40 58 40H100$/);
  });
});

describe("names", () => {
  it("SEC capitals tidied, legal form removed", async () => {
    const { prettyName } = await import("./BoardView");
    expect(prettyName("COHERENT CORP.")).toBe("Coherent");
    expect(prettyName("QUALCOMM INC/DE")).toBe("Qualcomm");
    expect(prettyName("AKAMAI TECHNOLOGIES INC")).toBe("Akamai Technologies");
    expect(prettyName("NVIDIA CORP")).toBe("NVIDIA");
    expect(prettyName("HP INC")).toBe("HP INC");               // too short without a suffix
    expect(prettyName("Micron Technology, Inc.")).toBe("Micron Technology");
    expect(prettyName("Taiwan Semiconductor Manufacturing Company Limited")).toBe("Taiwan Semiconductor Manufacturing");
  });
});
