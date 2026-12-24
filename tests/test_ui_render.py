"""Tests for drawing the network graph."""

from __future__ import annotations

from mgterminal.analyze.graph import RELATION_COLORS, build_graph
from mgterminal.ui.network import render_network

ROWS = [
    {
        "rel_id": "a1",
        "source_id": "apple",
        "source_name": "Apple Inc.",
        "source_ticker": "AAPL",
        "target_id": "hon hai precision industry",
        "target_name": "Hon Hai Precision Industry",
        "target_ticker": None,
        "type": "supplier",
        "share_pct": None,
        "evidence": 'Foxconn assembles "substantially all" of the Company\'s iPhone products.',
        "filing_id": "0000320193-25-000079",
        "fiscal_year": 2025,
        "confidence": 0.9,
        "section": "item1_business",
    },
    {
        "rel_id": "a2",
        "source_id": "apple",
        "source_name": "Apple Inc.",
        "source_ticker": "AAPL",
        "target_id": "alphabet",
        "target_name": "Alphabet Inc.",
        "target_ticker": "GOOGL",
        "type": "competitor",
        "share_pct": 18.5,
        "evidence": "The Company competes with Alphabet in the market for mobile operating systems.",
        "filing_id": "0000320193-25-000079",
        "fiscal_year": 2025,
        "confidence": 0.7,
        "section": "item1a_risk_factors",
    },
]


def test_render_network_produces_html() -> None:
    graph = build_graph(ROWS)
    html = render_network(graph, "apple")

    assert "<html" in html.lower()
    assert "AAPL" in html
    assert "vis-network" in html or "vis.min.js" in html


def test_edge_colors_follow_relation_type() -> None:
    html = render_network(build_graph(ROWS), "apple")
    assert RELATION_COLORS["supplier"] in html
    assert RELATION_COLORS["competitor"] in html


def test_evidence_is_escaped_into_tooltip() -> None:
    html = render_network(build_graph(ROWS), "apple")
    assert "assembles" in html
    # Quotation marks in evidence must not end up raw in the output.
    # (pyvis also encodes & in JSON as &.)
    assert '"substantially all"' not in html
    assert "quot;substantially all" in html


DUPLICATE_ROWS = [
    {
        "rel_id": "d1", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "samsung", "target_name": "Samsung",
        "target_ticker": None, "type": "supplier", "share_pct": None,
        "evidence": "We utilize foundries, such as Samsung, to produce our wafers.",
        "filing_id": "0001045810-26-000021", "fiscal_year": 2026,
        "confidence": 0.9, "section": "item1_business",
    },
    {
        "rel_id": "d2", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "samsung", "target_name": "Samsung",
        "target_ticker": None, "type": "supplier", "share_pct": None,
        "evidence": "We purchase memory from SK Hynix, Micron, and Samsung.",
        "filing_id": "0001045810-26-000021", "fiscal_year": 2026,
        "confidence": 0.8, "section": "item7_mdna",
    },
    {
        "rel_id": "d3", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "samsung", "target_name": "Samsung",
        "target_ticker": None, "type": "competitor", "share_pct": None,
        "evidence": "Our current competitors include Samsung in custom silicon.",
        "filing_id": "0001045810-26-000021", "fiscal_year": 2026,
        "confidence": 0.7, "section": "item1_business",
    },
]


def test_duplicate_relations_collapse_into_one_edge() -> None:
    """Two supplier rows with different evidence = one edge, not two."""
    graph = build_graph(DUPLICATE_ROWS)
    assert graph.number_of_edges() == 3  # three rows in the database

    html = render_network(graph, "nvidia")
    edges = html.split("edges = new vis.DataSet")[1].split("];")[0]
    # Two edges in the network: supplier and competitor.
    assert edges.count('"from"') == 2


# --------------------------------------- companies drawn twice

def test_company_with_two_relation_types_renders_as_two_boxes() -> None:
    """Samsung is both NVIDIA's supplier and competitor.

    In one box this would be two overlapping lines; instead
    Samsung appears as two boxes, one per relationship.
    """
    from mgterminal.ui.network import SPLIT_SEP

    edges = _edges(render_network(build_graph(DUPLICATE_ROWS), "nvidia"))
    ids = {e["from"] for e in edges} | {e["to"] for e in edges}
    assert f"samsung{SPLIT_SEP}supplier" in ids
    assert f"samsung{SPLIT_SEP}competitor" in ids
    assert "samsung" not in ids  # the unsplit id no longer appears in edges


def test_split_boxes_do_not_share_an_edge() -> None:
    """Each box has its own edge, not two to the same box."""
    from mgterminal.ui.network import SPLIT_SEP

    edges = _edges(render_network(build_graph(DUPLICATE_ROWS), "nvidia"))
    supplier = [e for e in edges if f"samsung{SPLIT_SEP}supplier" in (e["from"], e["to"])]
    competitor = [e for e in edges if f"samsung{SPLIT_SEP}competitor" in (e["from"], e["to"])]
    assert len(supplier) == 1
    assert len(competitor) == 1


def test_split_boxes_sit_in_their_own_sector() -> None:
    """Supplier-Samsung on the left, competitor-Samsung at the top - in different places."""
    from mgterminal.ui.network import SPLIT_SEP, sector_layout

    graph = build_graph(DUPLICATE_ROWS)
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
    supplier_pos = pos[f"samsung{SPLIT_SEP}supplier"]
    competitor_pos = pos[f"samsung{SPLIT_SEP}competitor"]
    assert supplier_pos != competitor_pos
    assert supplier_pos[0] < 0        # supplier: left
    assert competitor_pos[1] > 0      # competitor: top


def _nodes(html: str) -> list[dict]:
    import json

    body = html.split("nodes = new vis.DataSet(")[1]
    depth, end = 0, None
    for i, ch in enumerate(body):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    return json.loads(body[:end])


def test_split_box_label_shows_its_role() -> None:
    from mgterminal.ui.network import SPLIT_SEP

    nodes = {n["id"]: n for n in _nodes(render_network(build_graph(DUPLICATE_ROWS), "nvidia"))}
    assert nodes[f"samsung{SPLIT_SEP}supplier"]["label"] == "Samsung · supplier"
    assert nodes[f"samsung{SPLIT_SEP}competitor"]["label"] == "Samsung · competitor"


def test_split_box_click_panel_shows_every_relation() -> None:
    """Whichever box is clicked, the panel shows both relationships."""
    from mgterminal.ui.network import SPLIT_SEP

    html = render_network(build_graph(DUPLICATE_ROWS), "nvidia")
    details = html.split("const MGT_DETAILS = ")[1].split(";\n")[0]
    import json

    parsed = json.loads(details)
    for key in (f"samsung{SPLIT_SEP}supplier", f"samsung{SPLIT_SEP}competitor"):
        assert len(parsed[key]["relations"]) == 3


def test_single_relation_type_is_not_split() -> None:
    """Companies with one relationship type stay one box as before."""
    from mgterminal.ui.network import SPLIT_SEP

    edges = _edges(render_network(build_graph(ARROW_ROWS), "nvidia"))
    ids = {e["from"] for e in edges} | {e["to"] for e in edges}
    assert "tsmc" in ids
    assert not any(SPLIT_SEP in i for i in ids)


def test_collapsed_edge_keeps_every_quote() -> None:
    html = render_network(build_graph(DUPLICATE_ROWS), "nvidia")
    assert "foundries" in html
    assert "purchase memory" in html
    assert "custom silicon" in html


def test_collapsed_edge_reports_the_count_in_its_tooltip() -> None:
    """Edges have no text; the number of quotes is given in the tooltip."""
    html = render_network(build_graph(DUPLICATE_ROWS), "nvidia")
    assert "2 quotes" in html.replace("\u0026", "&")


def test_edges_carry_no_text_labels() -> None:
    """Ten overlapping "competitor" labels made the picture unreadable."""
    html = render_network(build_graph(ROWS), "apple")
    edges = html.split("edges = new vis.DataSet")[1][:3000]
    assert '"label"' not in edges
    assert "quotes)" not in html


def test_collapsed_edge_uses_highest_confidence() -> None:
    """Width is set by the strongest evidence."""
    graph = build_graph(DUPLICATE_ROWS)
    html = render_network(graph, "nvidia")
    # 1 + 2 * 0.9 = 2.8 for the supplier edge (not 1 + 2 * 0.8 = 2.6).
    assert '"width": 2.8' in html


# TSM has only one neighbour (NVIDIA), which has dozens of relationships of its own.
# At distance 2 the picture fills with NVIDIA's network, and without highlighting
# the selected company gets lost in it.
CHAIN_ROWS = [
    {
        "rel_id": "c1", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "tsmc",
        "target_name": "Taiwan Semiconductor Manufacturing", "target_ticker": "TSM",
        "type": "supplier", "share_pct": None,
        "evidence": "We utilize foundries, such as Taiwan Semiconductor Manufacturing.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item1_business",
    },
    {
        "rel_id": "c2", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "intel", "target_name": "Intel Corporation",
        "target_ticker": "INTC", "type": "competitor", "share_pct": None,
        "evidence": "Our current competitors include Intel Corporation in accelerators.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item1_business",
    },
    {
        "rel_id": "c3", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "broadcom", "target_name": "Broadcom",
        "target_ticker": "AVGO", "type": "competitor", "share_pct": None,
        "evidence": "Our current competitors include Broadcom in networking products.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item1_business",
    },
]


def test_radius_one_shows_only_direct_partners() -> None:
    from mgterminal.analyze.graph import ego_network

    sub = ego_network(build_graph(CHAIN_ROWS), "tsmc", radius=1)
    assert set(sub.nodes) == {"tsmc", "nvidia"}


def test_radius_two_pulls_in_the_neighbours_network() -> None:
    from mgterminal.analyze.graph import ego_network

    sub = ego_network(build_graph(CHAIN_ROWS), "tsmc", radius=2)
    assert set(sub.nodes) == {"tsmc", "nvidia", "intel", "broadcom"}


def test_selected_company_stays_visually_dominant_at_distance_two() -> None:
    """The selected company is black and large, distant ones faint and small."""
    from mgterminal.analyze.graph import ego_network

    sub = ego_network(build_graph(CHAIN_ROWS), "tsmc", radius=2)
    html = render_network(sub, "tsmc")

    from mgterminal.ui.finance import CANVAS_BG
    from mgterminal.ui.theme import INK, MUTED, SURFACE as FAINT_PANEL, SURFACE_2 as PANEL

    # Centre: inverted contrast, the largest font.
    assert f'"background": "{INK}"' in html
    assert f'"color": "{CANVAS_BG}", "size": 16' in html
    # Direct counterparties: panel-coloured box, border in the relationship type colour.
    # NVIDIA names TSMC as its supplier -> from TSMC's point of view NVIDIA is a customer.
    assert f'"background": "{PANEL}"' in html
    assert f'"border": "{RELATION_COLORS["customer"]}"' in html
    # Distant: the faintest box and the smallest font.
    assert f'"background": "{FAINT_PANEL}"' in html
    assert f'"color": "{MUTED}", "size": 11' in html


def test_node_tooltip_states_the_distance() -> None:
    from mgterminal.analyze.graph import ego_network

    sub = ego_network(build_graph(CHAIN_ROWS), "tsmc", radius=2)
    html = render_network(sub, "tsmc")
    assert "0 steps from center" in html
    assert "2 steps from center" in html


# ---------------------------------------------------------------- layout

def _angle(pos: tuple[float, float]) -> float:
    import math
    return math.degrees(math.atan2(pos[1], pos[0])) % 360


def _distances(graph, center: str):
    import networkx as nx
    return nx.single_source_shortest_path_length(graph.to_undirected(as_view=True), center)


SECTOR_ROWS = [
    # three suppliers
    *[
        {
            "rel_id": f"s{i}", "source_id": "nvidia", "source_name": "NVIDIA CORP",
            "source_ticker": "NVDA", "target_id": t, "target_name": t.title(),
            "target_ticker": None, "type": "supplier", "share_pct": None,
            "evidence": f"We purchase components from {t.title()} under long-term terms.",
            "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item1_business",
        }
        for i, t in enumerate(["tsmc", "micron", "fabrinet"])
    ],
    # two competitors
    *[
        {
            "rel_id": f"c{i}", "source_id": "nvidia", "source_name": "NVIDIA CORP",
            "source_ticker": "NVDA", "target_id": t, "target_name": t.title(),
            "target_ticker": None, "type": "competitor", "share_pct": None,
            "evidence": f"Our current competitors include {t.title()} in accelerators.",
            "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item1_business",
        }
        for i, t in enumerate(["intel", "broadcom"])
    ],
    # one subsidiary
    {
        "rel_id": "x1", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "nvidia singapore",
        "target_name": "NVIDIA Singapore Pte Ltd", "target_ticker": None,
        "type": "subsidiary", "share_pct": None,
        "evidence": "NVIDIA Singapore Pte Ltd is a wholly owned subsidiary of the registrant.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9,
        "section": "exhibit21_subsidiaries",
    },
]


def test_centre_sits_at_origin() -> None:
    from mgterminal.ui.network import sector_layout

    graph = build_graph(SECTOR_ROWS)
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
    assert pos["nvidia"] == (0.0, 0.0)




def test_layout_is_deterministic() -> None:
    """The same company is always drawn the same way, so pictures can be compared."""
    from mgterminal.ui.network import sector_layout

    graph = build_graph(SECTOR_ROWS)
    d = _distances(graph, "nvidia")
    assert sector_layout(graph, "nvidia", d) == sector_layout(graph, "nvidia", d)


def test_grouped_render_disables_physics_and_labels_sectors() -> None:
    html = render_network(build_graph(SECTOR_ROWS), "nvidia", group_by_type=True)
    assert "SUPPLIER" in html
    assert "COMPETITOR" in html
    assert '"physics": false' in html.lower()


def test_ungrouped_render_keeps_the_physics_layout() -> None:
    html = render_network(build_graph(SECTOR_ROWS), "nvidia", group_by_type=False)
    assert "SUPPLIER" not in html
    assert "barnesHut" in html or "barnes_hut" in html


def test_single_relation_type_still_lays_out() -> None:
    """Apple has only subsidiaries - the sector split must not crash."""
    from mgterminal.ui.network import sector_layout

    rows = [r for r in SECTOR_ROWS if r["type"] == "subsidiary"]
    graph = build_graph(rows)
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
    assert len(pos) == 2
    assert pos["nvidia"] == (0.0, 0.0)


# --------------------------------------------- faintness and readability

def _min_gap(positions, nodes) -> float:
    import math
    pts = [positions[n] for n in nodes]
    return min(
        (math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:]),
        default=float("inf"),
    )


def _wide_rows(count: int, rel_type: str):
    return [
        {
            "rel_id": f"w{i}", "source_id": "nvidia", "source_name": "NVIDIA CORP",
            "source_ticker": "NVDA", "target_id": f"co{i:02d}",
            "target_name": f"Company {i:02d} Inc.", "target_ticker": f"C{i:02d}",
            "type": rel_type, "share_pct": None,
            "evidence": f"We work with Company {i:02d} Inc. under a long-term agreement.",
            "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9,
            "section": "item1_business",
        }
        for i in range(count)
    ]





def test_labels_prefer_tickers_and_shorten_long_names() -> None:
    from mgterminal.ui.network import LABEL_LIMIT, short_label

    assert short_label("Microsoft Corporation", "MSFT") == "MSFT"
    assert short_label("Wistron Corporation") == "Wistron"
    assert short_label("Groq, Inc.") == "Groq"
    assert short_label("Renesas Electronics Corporation") == "Renesas Electronics"
    assert short_label("NVIDIA Singapore Pte Ltd") == "NVIDIA Singapore"
    assert len(short_label("Hon Hai Precision Industry Co., Ltd.")) <= LABEL_LIMIT


def test_short_label_never_returns_empty() -> None:
    from mgterminal.ui.network import short_label

    assert short_label("Inc.") == "Inc"
    assert short_label("Group") == "Group"


def _bearing(point) -> float:
    import math
    return math.degrees(math.atan2(point[1], point[0])) % 360


def _angular_gap(a: float, b: float) -> float:
    diff = abs(a - b) % 360
    return min(diff, 360 - diff)






def test_nodes_are_boxes_with_the_name_inside() -> None:
    """A dot + text below leaked onto the neighbour; in a box the name stays inside."""
    html = render_network(build_graph(SECTOR_ROWS), "nvidia")
    assert '"shape": "box"' in html
    assert '"widthConstraint"' in html
    # No dot shape must remain.
    assert '"shape": "dot"' not in html



def test_long_names_still_fit_after_the_switch_to_boxes() -> None:
    """The box wraps text, so the name may be longer than before."""
    from mgterminal.ui.network import short_label

    assert short_label("Hon Hai Precision Industry Co., Ltd.") == "Hon Hai Precision Industry"
    assert short_label("Taiwan Semiconductor Manufacturing Company Limited").endswith("…")




# ------------------------------------------------- block layout

def _rect(pos):
    from mgterminal.ui.network import BOX_HEIGHT, BOX_MAX_WIDTH
    x, y = pos
    return (x - BOX_MAX_WIDTH / 2, y - BOX_HEIGHT / 2,
            x + BOX_MAX_WIDTH / 2, y + BOX_HEIGHT / 2)


def _any_overlap(positions, nodes) -> bool:
    from mgterminal.ui.network import _overlaps
    rects = [_rect(positions[n]) for n in nodes]
    return any(
        _overlaps(a, b) for i, a in enumerate(rects) for b in rects[i + 1:]
    )


def test_boxes_never_overlap() -> None:
    """A dense grid must not mean overlapping boxes."""
    from mgterminal.ui.network import sector_layout

    for count in (1, 5, 12, 17, 30, 50):
        graph = build_graph(_wide_rows(count, "competitor"))
        pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
        assert not _any_overlap(pos, list(graph.nodes)), f"{count} nodes overlapping"


def test_blocks_of_different_types_do_not_collide() -> None:
    """The left stack and the top block once touched at their corners."""
    from mgterminal.ui.network import sector_layout

    rows = _wide_rows(17, "competitor") + [
        {**r, "rel_id": f"s{i}", "target_id": f"sup{i}", "target_name": f"Supplier {i} Inc.",
         "target_ticker": f"S{i}", "type": "supplier"}
        for i, r in enumerate(_wide_rows(7, "supplier"))
    ] + [
        {**r, "rel_id": f"x{i}", "target_id": f"sub{i}", "target_name": f"Sub {i} Inc.",
         "target_ticker": None, "type": "subsidiary"}
        for i, r in enumerate(_wide_rows(3, "subsidiary"))
    ]
    graph = build_graph(rows)
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
    assert not _any_overlap(pos, list(graph.nodes))


def test_each_type_forms_one_tight_block() -> None:
    """Boxes of the same category are next to each other, not scattered."""
    from mgterminal.ui.network import COL_SPACING, ROW_SPACING, sector_layout

    rows = _wide_rows(12, "competitor") + [
        {**r, "rel_id": f"s{i}", "target_id": f"sup{i}", "target_name": f"Supplier {i} Inc.",
         "target_ticker": f"S{i}", "type": "supplier"}
        for i, r in enumerate(_wide_rows(6, "supplier"))
    ]
    graph = build_graph(rows)
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))

    for prefix, spacing in (("co", COL_SPACING), ("sup", ROW_SPACING)):
        members = [n for n in graph.nodes if n.startswith(prefix)]
        # Each has a neighbour one cell away: the block is contiguous.
        for node in members:
            nearest = min(
                max(abs(pos[node][0] - pos[o][0]), abs(pos[node][1] - pos[o][1]))
                for o in members if o != node
            )
            assert nearest <= max(COL_SPACING, ROW_SPACING) + 1


def test_types_keep_their_fixed_compass_direction() -> None:
    """Suppliers to the left, customers to the right, subsidiaries down.

    The direction must not depend on which types happen to be in the picture,
    so pictures can be compared from one company to another.
    """
    from mgterminal.ui.network import sector_layout

    rows = (
        _wide_rows(4, "competitor")
        + [{**r, "rel_id": f"s{i}", "target_id": f"sup{i}", "target_name": f"Supplier {i} Inc.",
            "target_ticker": f"S{i}", "type": "supplier"}
           for i, r in enumerate(_wide_rows(4, "supplier"))]
        + [{**r, "rel_id": f"c{i}", "target_id": f"cus{i}", "target_name": f"Customer {i} Inc.",
            "target_ticker": f"K{i}", "type": "customer"}
           for i, r in enumerate(_wide_rows(4, "customer"))]
        + [{**r, "rel_id": f"x{i}", "target_id": f"sub{i}", "target_name": f"Sub {i} Inc.",
            "target_ticker": None, "type": "subsidiary"}
           for i, r in enumerate(_wide_rows(4, "subsidiary"))]
    )
    graph = build_graph(rows)
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))

    def centre(prefix):
        members = [pos[n] for n in graph.nodes if n.startswith(prefix)]
        return (sum(p[0] for p in members) / len(members),
                sum(p[1] for p in members) / len(members))

    assert centre("sup")[0] < -100    # suppliers on the left
    assert centre("cus")[0] > 100     # customers on the right
    assert centre("co")[1] > 100      # competitors at the top
    assert centre("sub")[1] < -100    # subsidiaries at the bottom


def test_direction_is_the_same_when_types_are_missing() -> None:
    """Apple has only subsidiaries - they must still be at the bottom."""
    from mgterminal.ui.network import sector_layout

    graph = build_graph(_wide_rows(6, "subsidiary"))
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
    ys = [pos[n][1] for n in graph.nodes if n != "nvidia"]
    assert max(ys) < 0


def test_centre_keeps_its_own_space() -> None:
    from mgterminal.ui.network import sector_layout

    graph = build_graph(_wide_rows(20, "competitor"))
    pos = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
    assert pos["nvidia"] == (0.0, 0.0)
    assert not _any_overlap(pos, list(graph.nodes))


# ------------------------------------------------- arrow direction

ARROW_ROWS = [
    {
        "rel_id": "n1", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "tsmc", "target_name": "TSMC",
        "target_ticker": "TSM", "type": "supplier", "share_pct": None,
        "evidence": "We utilize foundries, such as TSMC, to produce our wafers.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item1_business",
    },
    {
        "rel_id": "n2", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "dell", "target_name": "Dell Technologies",
        "target_ticker": "DELL", "type": "customer", "share_pct": 12.0,
        "evidence": "Dell Technologies accounted for 12% of our total revenue in fiscal 2026.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item7_mdna",
    },
    {
        "rel_id": "n3", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "intel", "target_name": "Intel Corporation",
        "target_ticker": "INTC", "type": "competitor", "share_pct": None,
        "evidence": "Our current competitors include Intel Corporation in accelerators.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9, "section": "item1_business",
    },
    {
        "rel_id": "n4", "source_id": "nvidia", "source_name": "NVIDIA CORP",
        "source_ticker": "NVDA", "target_id": "mellanox", "target_name": "Mellanox",
        "target_ticker": None, "type": "subsidiary", "share_pct": None,
        "evidence": "Mellanox Technologies is a wholly owned subsidiary of the registrant.",
        "filing_id": "f1", "fiscal_year": 2026, "confidence": 0.9,
        "section": "exhibit21_subsidiaries",
    },
]


def _edges(html: str) -> list[dict]:
    import json
    body = html.split("edges = new vis.DataSet(")[1]
    depth, end = 0, None
    for i, ch in enumerate(body):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    return json.loads(body[:end])


def test_arrows_follow_the_flow_of_goods() -> None:
    """Arrow from supplier to company and from company to customer; none for a competitor.

    The user asked for the arrows back on 2026-10-12, once the role direction bug was fixed.
    """
    edges = _edges(render_network(build_graph(ARROW_ROWS), "nvidia"))
    by_pair = {(e["from"], e["to"]): e for e in edges}
    assert by_pair[("tsmc", "nvidia")]["arrows"]["to"]["enabled"] is True      # TSMC supplies
    assert by_pair[("nvidia", "dell")]["arrows"]["to"]["enabled"] is True      # NVDA sells to Dell
    assert by_pair[("nvidia", "mellanox")]["arrows"]["to"]["enabled"] is True  # parent -> subsidiary
    competitor = next(e for e in edges if {e["from"], e["to"]} == {"nvidia", "intel"})
    assert competitor["arrows"]["to"]["enabled"] is False


def test_pair_extracted_both_ways_gets_no_arrow() -> None:
    """A goods flow extracted in both directions: either arrow would be wrong."""
    rows = ARROW_ROWS[:1] + [{**ARROW_ROWS[0], "rel_id": "x", "source_id": "tsmc",
                              "target_id": "nvidia", "source_name": "TSMC",
                              "target_name": "NVIDIA CORP"}]
    edges = _edges(render_network(build_graph(rows), "nvidia"))
    assert all(e["arrows"]["to"]["enabled"] is False for e in edges)


def test_edge_tooltip_says_who_supplies_whom() -> None:
    edges = _edges(render_network(build_graph(ARROW_ROWS), "nvidia"))
    supplier = next(e for e in edges if {e["from"], e["to"]} == {"nvidia", "tsmc"})
    assert "foundries" in supplier["title"] and "TSM supplies -&gt; NVDA" in supplier["title"]


def test_reversing_the_arrow_does_not_change_the_stored_direction() -> None:
    """The database keeps source and target."""
    graph = build_graph(ARROW_ROWS)
    assert graph.has_edge("nvidia", "tsmc")
    assert not graph.has_edge("tsmc", "nvidia")


# ------------------------------------------- directions and look

def test_vis_y_axis_is_flipped_when_drawing() -> None:
    """In vis.js y grows downwards.

    Without flipping, competitors (direction "up") were drawn at the bottom of the picture
    and subsidiaries at the top - exactly the opposite of what was intended.
    """
    import json

    from mgterminal.ui.network import sector_layout

    rows = _wide_rows(3, "competitor") + [
        {**r, "rel_id": f"x{i}", "target_id": f"sub{i}", "target_name": f"Sub {i} Inc.",
         "target_ticker": None, "type": "subsidiary"}
        for i, r in enumerate(_wide_rows(2, "subsidiary"))
    ]
    graph = build_graph(rows)
    layout = sector_layout(graph, "nvidia", _distances(graph, "nvidia"))
    html = render_network(graph, "nvidia")

    body = html.split("nodes = new vis.DataSet(")[1]
    depth, end = 0, None
    for i, ch in enumerate(body):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    drawn = {n["id"]: n for n in json.loads(body[:end]) if "y" in n}

    competitor = next(n for n in graph.nodes if n.startswith("co"))
    subsidiary = next(n for n in graph.nodes if n.startswith("sub"))

    # In the layout the competitor is at the top (+y), in drawing at the top (-y).
    assert layout[competitor][1] > 0
    assert drawn[competitor]["y"] < 0
    assert layout[subsidiary][1] < 0
    assert drawn[subsidiary]["y"] > 0


def test_sector_label_sits_outside_its_block() -> None:
    """The title must not sit between the block and the centre on top of the edges."""
    from mgterminal.ui.network import sector_labels, sector_layout

    graph = build_graph(_wide_rows(6, "competitor"))
    distances = _distances(graph, "nvidia")
    pos = sector_layout(graph, "nvidia", distances)
    labels = sector_labels(graph, "nvidia", distances)

    furthest = max(pos[n][1] for n in graph.nodes if n != "nvidia")
    assert labels["competitor"][1] > furthest


def test_canvas_matches_the_application_theme() -> None:
    """A white canvas on top of a dark app looks detached."""
    from mgterminal.ui.finance import CANVAS_BG

    html = render_network(build_graph(SECTOR_ROWS), "nvidia")
    assert CANVAS_BG in html
    assert '"#ffffff"' not in html.split("drawGraph")[0]


def test_relation_colours_stay_distinct() -> None:
    assert len(set(RELATION_COLORS.values())) == len(RELATION_COLORS)


# --------------------------------------- pyvis's own frame

def test_pyvis_white_card_is_overridden() -> None:
    """pyvis wraps the network in a white bootstrap card.

    The card background and the body's default margin showed as light bars
    at the top and left edge of the canvas.
    """
    from mgterminal.ui.finance import CANVAS_BG

    html = render_network(build_graph(SECTOR_ROWS), "nvidia")
    head = html[: html.index("</head>")]
    override = head[head.rindex("<style>"):]

    assert f"background:{CANVAS_BG}" in override
    assert ".card,.card-body" in override
    assert "border:0!important" in override
    assert "margin:0;padding:0" in override


def test_override_comes_after_pyvis_own_styles() -> None:
    """Order decides: our own style must beat pyvis's."""
    html = render_network(build_graph(SECTOR_ROWS), "nvidia")
    head = html[: html.index("</head>")]
    assert head.index("lightgray") < head.rindex("#mynetwork{border:0")


def test_canvas_fills_the_frame_without_scrollbars() -> None:
    from mgterminal.ui.finance import CANVAS_BG

    html = render_network(build_graph(SECTOR_ROWS), "nvidia")
    assert "overflow:hidden" in html
    assert f"html,body{{margin:0;padding:0;background:{CANVAS_BG}" in html


# ------------------------------- unlisted companies and the click panel

def test_node_details_marks_listed_companies() -> None:
    """A subsidiary has no ticker, so it is not a listed company."""
    from mgterminal.ui.network import node_details

    graph = build_graph(ARROW_ROWS)
    details = node_details(graph, "nvidia", _distances(graph, "nvidia"))

    assert details["nvidia"]["listed"] is True
    assert details["nvidia"]["ticker"] == "NVDA"
    assert details["mellanox"]["listed"] is False
    assert details["mellanox"]["ticker"] == ""


def test_node_details_include_both_directions() -> None:
    """The counterparty's panel must also show the relationship towards the centre."""
    from mgterminal.ui.network import node_details

    graph = build_graph(ARROW_ROWS)
    details = node_details(graph, "nvidia", _distances(graph, "nvidia"))

    assert len(details["nvidia"]["relations"]) == 4
    tsmc = details["tsmc"]["relations"]
    assert len(tsmc) == 1
    assert tsmc[0]["direction"] == "in"
    assert tsmc[0]["other"] == "NVIDIA CORP"


def test_node_details_carry_evidence_and_source() -> None:
    from mgterminal.ui.network import node_details

    graph = build_graph(ARROW_ROWS)
    details = node_details(graph, "nvidia", _distances(graph, "nvidia"))
    relation = details["mellanox"]["relations"][0]

    assert "wholly owned subsidiary" in relation["evidence"]
    assert relation["source"] == "f1 (2026)"


def test_node_details_drop_repeated_evidence() -> None:
    """The same evidence from two sections appears once in the panel."""
    from mgterminal.ui.network import node_details

    graph = build_graph(DUPLICATE_ROWS)
    details = node_details(graph, "nvidia", _distances(graph, "nvidia"))
    quotes = [r["evidence"] for r in details["samsung"]["relations"]]
    assert len(quotes) == len(set(quotes))


def test_click_panel_is_rendered_after_the_network() -> None:
    """The listener needs the `network` variable created in drawGraph()."""
    html = render_network(build_graph(ARROW_ROWS), "nvidia")

    assert "mgt-panel" in html
    assert 'network.on("click"' in html
    assert html.index("drawGraph();") < html.index('network.on("click"')


def test_click_panel_escapes_evidence_text() -> None:
    """Evidence goes into innerHTML, so it must be sanitized in the browser."""
    html = render_network(build_graph(ROWS), "apple")
    assert "mgtEscape" in html
    assert "document.createElement" in html


def test_unlisted_company_is_still_in_the_graph() -> None:
    """Leaving it out of the menu must not remove the node from the picture."""
    html = render_network(build_graph(ARROW_ROWS), "nvidia")
    assert "Mellanox" in html


# ------------------------------------------- only edges leading to the centre

def test_radial_keeps_only_edges_touching_the_centre() -> None:
    """Relationships among the counterparties say nothing about the selected company.

    NVIDIA's 32-node neighbourhood had 134 edges, of which only 59 concerned
    NVIDIA itself - the rest were between its competitors.
    """
    from mgterminal.analyze.graph import ego_network

    rows = _wide_rows(5, "competitor") + [
        # Two counterparties that have a relationship with each other.
        {
            "rel_id": "x1", "source_id": "co00", "source_name": "Company 00 Inc.",
            "source_ticker": "C00", "target_id": "co01", "target_name": "Company 01 Inc.",
            "target_ticker": "C01", "type": "supplier", "share_pct": None,
            "evidence": "Company 00 Inc. buys components from Company 01 Inc. directly.",
            "filing_id": "f2", "fiscal_year": 2026, "confidence": 0.9,
            "section": "item1_business",
        }
    ]
    graph = build_graph(rows)

    full = ego_network(graph, "nvidia", radius=1)
    star = ego_network(graph, "nvidia", radius=1, radial=True)

    assert full.number_of_edges() == 6
    assert star.number_of_edges() == 5
    assert all("nvidia" in (a, b) for a, b in star.edges())
    # The nodes stay, only the edge was removed.
    assert star.number_of_nodes() == full.number_of_nodes()


def test_radial_keeps_the_chain_at_distance_two() -> None:
    """At distance 2, one-step moves are kept."""
    from mgterminal.analyze.graph import ego_network

    graph = build_graph(CHAIN_ROWS)
    star = ego_network(graph, "tsmc", radius=2, radial=True)

    # TSM -> NVIDIA and NVIDIA -> competitors are kept.
    assert star.number_of_edges() == 3
    assert star.has_edge("nvidia", "tsmc") or star.has_edge("tsmc", "nvidia")


def test_radial_is_off_by_default() -> None:
    from mgterminal.analyze.graph import ego_network

    rows = _wide_rows(3, "competitor") + [
        {
            "rel_id": "x1", "source_id": "co00", "source_name": "Company 00 Inc.",
            "source_ticker": "C00", "target_id": "co01", "target_name": "Company 01 Inc.",
            "target_ticker": "C01", "type": "supplier", "share_pct": None,
            "evidence": "Company 00 Inc. buys components from Company 01 Inc. directly.",
            "filing_id": "f2", "fiscal_year": 2026, "confidence": 0.9,
            "section": "item1_business",
        }
    ]
    graph = build_graph(rows)
    assert ego_network(graph, "nvidia", radius=1).number_of_edges() == 4


def test_role_follows_direction_of_reported_relation() -> None:
    """A relationship extracted from the counterparty's filing lands on the right side.

    QA 2026-10-12: HPE names NVIDIA as its supplier, so in NVIDIA's picture
    HPE is a customer, not a supplier.
    """
    from mgterminal.analyze.graph import ego_network
    from mgterminal.ui.network import _groups

    rows = [
        {**CHAIN_ROWS[0]},  # NVDA -> TSMC supplier: TSMC is NVIDIA's supplier
        {**CHAIN_ROWS[0], "rel_id": "h1", "source_id": "hpe", "source_name": "HPE",
         "source_ticker": "HPE", "target_id": "nvidia", "target_name": "NVIDIA CORP",
         "target_ticker": "NVDA", "type": "supplier"},  # HPE: NVIDIA is our supplier
        {**CHAIN_ROWS[0], "rel_id": "c9", "source_id": "cohr", "source_name": "Coherent",
         "source_ticker": "COHR", "target_id": "nvidia", "target_name": "NVIDIA CORP",
         "target_ticker": "NVDA", "type": "customer"},  # Coherent: NVIDIA is our customer
    ]
    graph = build_graph(rows)
    nvda = ego_network(graph, "nvidia", radius=1)
    groups = _groups(nvda, "nvidia", {"nvidia": 0, "tsmc": 1, "hpe": 1, "cohr": 1})
    assert sorted(groups["supplier"]) == ["cohr", "tsmc"]
    assert groups["customer"] == ["hpe"]
    # And in TSMC's picture NVIDIA is a customer.
    tsmc = ego_network(graph, "tsmc", radius=1)
    assert _groups(tsmc, "tsmc", {"tsmc": 0, "nvidia": 1}) == {"customer": ["nvidia"]}
