"""Network analysis with NetworkX."""

from __future__ import annotations

from typing import Any, Iterable

import networkx as nx

# Colours are chosen to stand out on a dark background and from each other, also
# in the most common forms of colour blindness (green/red also differ
# in brightness).
RELATION_COLORS: dict[str, str] = {
    "supplier": "#3fb950",
    "customer": "#58a6ff",
    "competitor": "#f0883e",
    "subsidiary": "#bc8cff",
    "investment": "#f778ba",
    "owner": "#d29922",
}


def build_graph(
    relationships: Iterable[dict[str, Any]],
    *,
    min_confidence: float = 0.0,
) -> nx.MultiDiGraph:
    """Build a directed multigraph from database rows.

    A multigraph because there can be several relationships between two companies
    (e.g. both customer and competitor) and each of them keeps
    its own evidence.
    """
    graph = nx.MultiDiGraph()
    for row in relationships:
        if row.get("confidence", 1.0) < min_confidence:
            continue

        for side in ("source", "target"):
            node_id = row[f"{side}_id"]
            if node_id not in graph:
                graph.add_node(
                    node_id,
                    name=row.get(f"{side}_name", node_id),
                    ticker=row.get(f"{side}_ticker"),
                )

        graph.add_edge(
            row["source_id"],
            row["target_id"],
            key=row.get("rel_id"),
            type=row["type"],
            share_pct=row.get("share_pct"),
            evidence=row.get("evidence", ""),
            filing_id=row.get("filing_id"),
            fiscal_year=row.get("fiscal_year"),
            confidence=row.get("confidence", 1.0),
            color=RELATION_COLORS.get(row["type"], "#666666"),
        )
    return graph


def ego_network(
    graph: nx.MultiDiGraph,
    company_id: str,
    *,
    radius: int = 1,
    radial: bool = False,
) -> nx.MultiDiGraph:
    """The neighbourhood of one company within the given distance.

    radial=True keeps only edges leading towards the centre: a node
    connects to the one a step closer. Relationships among the counterparties
    are left out.

    The difference matters for readability. Many of NVIDIA's 25 counterparties are
    also competitors of each other, and the induced subgraph draws
    dozens of edges that say nothing about the selected company.
    """
    if company_id not in graph:
        raise KeyError(f"company not in the network: {company_id}")

    undirected = graph.to_undirected(as_view=True)
    distances = nx.single_source_shortest_path_length(
        undirected, company_id, cutoff=radius
    )
    subgraph = graph.subgraph(distances.keys()).copy()
    if not radial:
        return subgraph

    # Keep only one-step moves towards the centre.
    for source, target, key in list(subgraph.edges(keys=True)):
        if abs(distances[source] - distances[target]) != 1:
            subgraph.remove_edge(source, target, key)
    return subgraph


def neighbors(graph: nx.MultiDiGraph, company_id: str) -> list[dict[str, Any]]:
    """All neighbours with direction and relationship type."""
    out: list[dict[str, Any]] = []
    for _, target, data in graph.out_edges(company_id, data=True):
        out.append({"direction": "out", "other": target,
                    "other_name": graph.nodes[target].get("name", target), **data})
    for source, _, data in graph.in_edges(company_id, data=True):
        out.append({"direction": "in", "other": source,
                    "other_name": graph.nodes[source].get("name", source), **data})
    return out


def centrality(graph: nx.MultiDiGraph, *, top: int = 20) -> list[dict[str, Any]]:
    """Centrality measures. The multigraph is flattened into a weighted digraph."""
    simple = nx.DiGraph()
    for source, target, data in graph.edges(data=True):
        weight = simple.get_edge_data(source, target, {}).get("weight", 0) + 1
        simple.add_edge(source, target, weight=weight)

    if simple.number_of_nodes() == 0:
        return []

    degree = nx.degree_centrality(simple)
    betweenness = nx.betweenness_centrality(simple)
    try:
        eigen = nx.eigenvector_centrality_numpy(simple)
    except Exception:  # noqa: BLE001 - does not converge on every network
        eigen = {node: 0.0 for node in simple}

    rows = [
        {
            "id": node,
            "name": graph.nodes[node].get("name", node),
            "degree": round(degree.get(node, 0.0), 4),
            "betweenness": round(betweenness.get(node, 0.0), 4),
            "eigenvector": round(eigen.get(node, 0.0), 4),
            "in_degree": simple.in_degree(node),
            "out_degree": simple.out_degree(node),
        }
        for node in simple.nodes
    ]
    rows.sort(key=lambda r: r["degree"], reverse=True)
    return rows[:top]


def shortest_path(graph: nx.MultiDiGraph, source_id: str, target_id: str) -> list[dict[str, Any]]:
    """Shortest path between two companies, ignoring direction."""
    undirected = graph.to_undirected(as_view=True)
    try:
        path = nx.shortest_path(undirected, source_id, target_id)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return []

    steps: list[dict[str, Any]] = []
    for a, b in zip(path, path[1:]):
        edges = list(graph.get_edge_data(a, b, default={}).values())
        edges += list(graph.get_edge_data(b, a, default={}).values())
        best = max(edges, key=lambda e: e.get("confidence", 0.0)) if edges else {}
        steps.append(
            {
                "from": a,
                "from_name": graph.nodes[a].get("name", a),
                "to": b,
                "to_name": graph.nodes[b].get("name", b),
                "type": best.get("type"),
                "evidence": best.get("evidence"),
                "filing_id": best.get("filing_id"),
            }
        )
    return steps


def customer_concentration(graph: nx.MultiDiGraph, company_id: str) -> dict[str, Any]:
    """Customer concentration: named customers' shares of revenue.

    The Herfindahl index is computed only from customers with a
    disclosed share in the filing, so it is a lower bound for the true concentration.
    """
    # The same customer can appear on many edges (different sections, years): one
    # row per customer, the largest disclosed share. Otherwise McKesson's CVS 24%
    # was counted three times (72%).
    by_target: dict[str, dict[str, Any]] = {}
    for _, target, data in graph.out_edges(company_id, data=True):
        if data.get("type") != "customer":
            continue
        entry = {
            "id": target,
            "name": graph.nodes[target].get("name", target),
            "share_pct": data.get("share_pct"),
            "evidence": data.get("evidence"),
            "fiscal_year": data.get("fiscal_year"),
        }
        current = by_target.get(target)
        if current is None or (entry["share_pct"] or -1) > (current["share_pct"] or -1):
            by_target[target] = entry
    customers = list(by_target.values())

    with_share = [c for c in customers if c["share_pct"] is not None]
    disclosed = sum(c["share_pct"] for c in with_share)
    hhi = sum((c["share_pct"] / 100.0) ** 2 for c in with_share)

    return {
        "company_id": company_id,
        "customer_count": len(customers),
        "disclosed_share_pct": round(disclosed, 2),
        "largest_customer": max(with_share, key=lambda c: c["share_pct"], default=None),
        "hhi": round(hhi, 4),
        "customers": sorted(
            customers, key=lambda c: (c["share_pct"] is None, -(c["share_pct"] or 0))
        ),
    }
