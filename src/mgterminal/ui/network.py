"""Network view: sector layout, roles and pyvis/vis.js rendering with click panels."""

from __future__ import annotations

import html
import json
import math
import re
import tempfile
from pathlib import Path
import networkx as nx
from pyvis.network import Network
from mgterminal.analyze.graph import RELATION_COLORS
from mgterminal.resolve.names import LEGAL_SUFFIXES
from mgterminal.ui.finance import format_money

from mgterminal.ui import theme

# Colors come straight from the theme so that the API (api/) does not depend
# on any UI framework.
CANVAS_BG = theme.BG
INK = theme.INK
MUTED = theme.MUTED
PANEL = theme.SURFACE_2
FAINT_PANEL = theme.SURFACE
FAINT_BORDER = theme.BORDER


BOX_MAX_WIDTH = 140     # a longer name wraps onto two lines
BOX_HEIGHT = 46         # box height with two lines of text
COL_SPACING = 168       # distance between centers of side-by-side boxes
ROW_SPACING = 66        # distance between centers of stacked boxes
BLOCK_GAP = 210         # gap between the center and the nearest box
MAX_STACK = 8           # at most this many boxes stacked
MAX_SPREAD = 5          # at most this many side by side
STEP_GAP = 260          # extra distance per step
BLOCK_MARGIN = 34       # empty space between blocks
LABEL_MARGIN = 70       # distance of a block's label from the block edge
LABEL_LIMIT = 28        # characters; the box wraps a longer one onto two lines


# Fixed direction per relationship type. The horizontal axis is the value
# chain (supplier -> company -> customer), the vertical axis ownership. The
# direction does not depend on which types happen to be shown, so the same
# relationship is always in the same place from one company to the next.
CATEGORY_DIRECTION: dict[str, float] = {
    "supplier": math.pi,            # left: where goods come from
    "customer": 0.0,                # right: where goods go
    "competitor": math.pi / 2,      # up
    "subsidiary": 3 * math.pi / 2,  # down: controlled by us
    "investment": 7 * math.pi / 4,  # lower right: we own a stake
    "owner": math.pi / 4,           # upper right: owns us
}
FALLBACK_DIRECTION = 5 * math.pi / 4  # unknown type to the lower left


def node_details(graph, center_id: str, distances: dict[str, int]) -> dict[str, dict]:
    """Per-node details for the click panel.

    Unlisted counterparties (subsidiaries, private suppliers) are not in the
    company menu, so this is the only way to see their details.
    """
    details: dict[str, dict] = {}

    for node_id, data in graph.nodes(data=True):
        relations = []
        for _, other, edge in graph.out_edges(node_id, data=True):
            relations.append((edge, other, "out"))
        for other, _, edge in graph.in_edges(node_id, data=True):
            relations.append((edge, other, "in"))

        seen: set[tuple] = set()
        rows = []
        for edge, other, direction in relations:
            key = (edge.get("type"), other, edge.get("evidence"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "type": edge.get("type", ""),
                    "direction": direction,
                    "other": str(graph.nodes[other].get("name", other)),
                    "share_pct": edge.get("share_pct"),
                    "evidence": edge.get("evidence", ""),
                    "source": f"{edge.get('filing_id')} ({edge.get('fiscal_year')})",
                }
            )

        ticker = data.get("ticker")
        details[node_id] = {
            "name": str(data.get("name", node_id)),
            "ticker": ticker or "",
            "listed": bool(ticker),
            "step": distances.get(node_id, 0),
            "relations": rows,
        }
    return details


def _details_panel(details: dict[str, dict], center_id: str) -> str:
    """Panel inside the canvas: a click shows the node's relationships and evidence.

    A static HTML embed is a one-way iframe, so a click cannot be sent back to
    Python. The data is therefore embedded in the page and the panel is drawn
    in the browser - clicks work without a server and without a separate
    component library.
    """
    return f"""
<style>
  #mgt-panel {{
      position: absolute; top: 14px; left: 14px; width: 330px; max-height: 88%;
      overflow-y: auto; background: {PANEL}; border: 1px solid {FAINT_BORDER};
      border-radius: 8px; padding: 14px 16px; display: none; z-index: 20;
      font: 13px/1.5 "Segoe UI", Inter, Helvetica, sans-serif; color: {INK};
      box-shadow: 0 8px 28px rgba(0,0,0,.45);
  }}
  #mgt-panel h3 {{ margin: 0; font-size: 15px; font-weight: 600; }}
  #mgt-panel .mgt-tag {{
      display: inline-block; margin-top: 6px; padding: 1px 7px; border-radius: 4px;
      font-size: 11px; letter-spacing: .04em; border: 1px solid {FAINT_BORDER};
      color: {MUTED};
  }}
  #mgt-panel .mgt-rel {{
      border-top: 1px solid {FAINT_BORDER}; padding-top: 9px; margin-top: 11px;
  }}
  #mgt-panel .mgt-rel-head {{ font-weight: 600; font-size: 12.5px; }}
  #mgt-panel blockquote {{
      margin: 6px 0 4px; padding-left: 9px; border-left: 2px solid {FAINT_BORDER};
      color: {MUTED}; font-size: 12px;
  }}
  #mgt-panel .mgt-src {{ color: {MUTED}; font-size: 11px; }}
  #mgt-close {{
      position: absolute; top: 9px; right: 12px; cursor: pointer;
      color: {MUTED}; font-size: 17px; line-height: 1; border: 0;
      background: none; padding: 2px 4px;
  }}
  #mgt-hint {{
      position: absolute; bottom: 12px; left: 14px; color: {MUTED};
      font: 12px "Segoe UI", Inter, sans-serif; z-index: 10;
  }}
</style>
<div id="mgt-panel"><button id="mgt-close" title="Close">&times;</button>
  <div id="mgt-panel-body"></div>
</div>
<div id="mgt-hint">Click a company to see its relationships and source quotes.</div>
<script>
  const MGT_DETAILS = {json.dumps(details, ensure_ascii=False)};
  const MGT_COLORS = {json.dumps(RELATION_COLORS)};
  const MGT_CENTER = {json.dumps(center_id)};

  function mgtEscape(text) {{
      const div = document.createElement("div");
      div.textContent = text == null ? "" : String(text);
      return div.innerHTML;
  }}

  function mgtShow(nodeId) {{
      const info = MGT_DETAILS[nodeId];
      if (!info) return;

      const badge = info.listed
          ? mgtEscape(info.ticker) + " &middot; listed"
          : "not listed";
      let html = "<h3>" + mgtEscape(info.name) + "</h3>"
               + "<span class='mgt-tag'>" + badge + "</span>";
      if (nodeId !== MGT_CENTER) {{
          html += "<span class='mgt-tag'>" + info.step + " steps from center</span>";
      }}

      if (!info.relations.length) {{
          html += "<div class='mgt-rel'>No relationships with these filters.</div>";
      }}
      info.relations.forEach(function (rel) {{
          const color = MGT_COLORS[rel.type] || "{MUTED}";
          const arrow = rel.direction === "out" ? "&rarr;" : "&larr;";
          const share = rel.share_pct ? " &middot; " + rel.share_pct + " %" : "";
          html += "<div class='mgt-rel'>"
                + "<div class='mgt-rel-head' style='color:" + color + "'>"
                + mgtEscape(rel.type) + " " + arrow + " " + mgtEscape(rel.other)
                + share + "</div>"
                + "<blockquote>" + mgtEscape(rel.evidence) + "</blockquote>"
                + "<div class='mgt-src'>" + mgtEscape(rel.source) + "</div>"
                + "</div>";
      }});

      document.getElementById("mgt-panel-body").innerHTML = html;
      document.getElementById("mgt-panel").style.display = "block";
  }}

  function mgtHide() {{
      document.getElementById("mgt-panel").style.display = "none";
  }}

  document.getElementById("mgt-close").addEventListener("click", mgtHide);
  if (typeof network !== "undefined" && network) {{
      network.on("click", function (params) {{
          const id = params.nodes && params.nodes[0];
          if (id && MGT_DETAILS[id]) {{ mgtShow(id); }} else {{ mgtHide(); }}
      }});
  }}
</script>
"""


def _strip_pyvis_chrome(html_text: str) -> str:
    """Remove pyvis's own white frame around the canvas.

    pyvis wraps the network in a bootstrap card element with a
    "1px solid lightgray" border. The card's white background and the body's
    default margin showed as light bars along the top and left of the canvas.
    The styles are added last so they win over pyvis's own.
    """
    override = (
        "<style>"
        f"html,body{{margin:0;padding:0;background:{CANVAS_BG};overflow:hidden;}}"
        f".card,.card-body{{background:{CANVAS_BG}!important;border:0!important;"
        "border-radius:0!important;box-shadow:none!important;padding:0!important;"
        "margin:0!important;}"
        f"#mynetwork{{border:0!important;background:{CANVAS_BG}!important;}}"
        # A long evidence quote was cut off at the right edge: wrap it.
        "div.vis-tooltip{max-width:460px;white-space:pre-wrap!important;"
        "word-break:break-word;font-size:12px;line-height:1.35;}"
        "</style></head>"
    )
    return html_text.replace("</head>", override, 1)


def _vis_options(group_by_type: bool) -> dict:
    """vis.js options. Physics is off in the grouped view."""
    options = {
        "nodes": {
            # Box: the name is inside the node, not below it, so the text
            # cannot drift over a neighboring node.
            "shape": "box",
            "shapeProperties": {"borderRadius": 4},
            "borderWidth": 2,
            "margin": {"top": 8, "bottom": 8, "left": 12, "right": 12},
            "widthConstraint": {"maximum": BOX_MAX_WIDTH},
            "shadow": False,
            "font": {"face": "Segoe UI, Inter, Helvetica, sans-serif", "multi": False},
        },
        "edges": {
            # Gentle curve: a straight line ran through other boxes and looked like
            # a chain that does not exist (QA 2026-10-12: JPM -> AAPL across CBOE).
            "smooth": {"enabled": True, "type": "curvedCW", "roundness": 0.12},
            "color": {"inherit": False, "opacity": 0.75},
            "selectionWidth": 2,
        },
        "interaction": {"hover": True, "tooltipDelay": 120, "navigationButtons": False},
        "physics": {"enabled": False},
    }
    if not group_by_type:
        options["physics"] = {
            "enabled": True,
            "barnesHut": {
                "gravitationalConstant": -14000,
                "springLength": 260,
                "springConstant": 0.02,
                "avoidOverlap": 0.3,
            },
            "stabilization": {"iterations": 250},
        }
    return options


def short_label(name: str, ticker: str | None = None, limit: int = LABEL_LIMIT) -> str:
    """Short, consistent text for a node.

    A ticker is always best: short and recognizable. Without a ticker the legal
    form is dropped from the name ("Wistron Corporation" -> "Wistron"), because
    long names overlap in the view. The full name stays in the tooltip.
    """
    if ticker:
        return ticker.upper()

    words = re.sub(r"[.,]", " ", name).split()
    while len(words) > 1 and words[-1].lower() in LEGAL_SUFFIXES:
        words.pop()
    text = " ".join(words) or name.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# A row (source=X, target=Y, type) says, per X's filing, what Y is to X.
# X's own role from Y's point of view is therefore the inverse: if X names Y
# as its supplier, X is Y's customer. Without this, a relationship extracted
# from the counterparty's filing was drawn on the wrong side (HPE as NVIDIA's supplier).
INVERSE_ROLE = {
    "supplier": "customer",
    "customer": "supplier",
    "competitor": "competitor",
    "subsidiary": "owner",
    "investment": "owner",
    "owner": "investment",
}


ROLE_LABELS = {
    "supplier": "supplier",
    "customer": "customer",
    "competitor": "competitor",
    "subsidiary": "subsidiary",
    "investment": "investee",
    "owner": "owner",
}


def flow(source: str, target: str, rel_type: str) -> tuple[str, str] | None:
    """Arrow direction (from, to): goods from supplier to buyer, ownership from
    owner to investee. Competitors have no direction.

    Row (X, Y, supplier) = Y supplies X -> Y -> X.
    Row (X, Y, customer) = X sells to Y -> X -> Y.
    """
    if rel_type == "supplier":
        return target, source
    if rel_type in ("customer", "subsidiary", "investment"):
        return source, target
    if rel_type == "owner":
        return target, source
    return None


def edge_role(source: str, target: str, rel_type: str, node: str) -> str:
    """The node's role from the point of view of the edge's other end."""
    if node == target:
        return rel_type
    return INVERSE_ROLE.get(rel_type, rel_type)


def _node_category(graph, node_id: str, distances: dict[str, int]) -> str:
    """Which relationship type links the node towards the center?

    Uses the type of the edge that leads closer to the center. A company two
    steps away is then placed in the sector of its own relationship, not of
    the one it happens to be reached through.
    """
    own = distances.get(node_id, 99)
    fallback = ""
    for a, b, data in list(graph.out_edges(node_id, data=True)) + list(graph.in_edges(node_id, data=True)):
        other = b if a == node_id else a
        role = edge_role(a, b, data.get("type", ""), node_id)
        fallback = fallback or role
        if distances.get(other, 99) < own:
            return role
    return fallback


SPLIT_SEP = "::"  # separates the real node id from the drawn node's role, e.g. "samsung::competitor"


def _split_types(graph, center_id: str) -> dict[str, list[str]]:
    """Companies with more than one relationship type directly to the center.

    A company can be both a supplier and a competitor. In one box this would
    show as two overlapping lines; it is drawn as two boxes instead, one per
    relationship.
    """
    types: dict[str, set[str]] = {}
    for _, other, data in graph.out_edges(center_id, data=True):
        types.setdefault(other, set()).add(data.get("type", ""))
    for other, _, data in graph.in_edges(center_id, data=True):
        types.setdefault(other, set()).add(INVERSE_ROLE.get(data.get("type", ""), data.get("type", "")))
    return {node: sorted(ts) for node, ts in types.items() if len(ts) > 1}


def _render_id(node_id: str, rel_type: str, split: dict[str, list[str]]) -> str:
    """Drawn node id: per role for a split company, otherwise unchanged.

    An edge whose type is none of the split node's direct types to the center
    (rare: only edges between counterparties when "only the selected company's
    own relationships" is off) goes to the first role - some box still has
    to get it.
    """
    types = split.get(node_id)
    if not types:
        return node_id
    return f"{node_id}{SPLIT_SEP}{rel_type if rel_type in types else types[0]}"


def _groups(graph, center_id: str, distances: dict[str, int]) -> dict[str, list[str]]:
    """Nodes by relationship type, excluding the center."""
    split = _split_types(graph, center_id)
    groups: dict[str, list[str]] = {}
    for node_id in graph.nodes:
        if node_id == center_id:
            continue
        if node_id in split:
            for rel_type in split[node_id]:
                groups.setdefault(rel_type, []).append(f"{node_id}{SPLIT_SEP}{rel_type}")
        else:
            groups.setdefault(_node_category(graph, node_id, distances), []).append(node_id)
    return {c: sorted(ns) for c, ns in groups.items()}


def _grid_shape(count: int, direction: float) -> tuple[int, int]:
    """Grid shape: width and height in boxes.

    A block stretches across its own direction so it does not push into the
    neighboring category: a stack on the left is narrow and tall, one at the
    top wide and low.
    """
    horizontal = abs(math.cos(direction)) >= abs(math.sin(direction))
    if horizontal:
        cols = max(1, math.ceil(count / MAX_STACK))
        return cols, math.ceil(count / cols)
    rows = max(1, math.ceil(count / MAX_SPREAD))
    return math.ceil(count / rows), rows


def _overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _block_origin(
    direction: float,
    cols: int,
    rows: int,
    taken: list[tuple[float, float, float, float]],
) -> tuple[float, float]:
    """Grid center in its own direction, outside the other blocks.

    Accounting for the block's own size is not enough: a stack on the left
    and a block at the top touched at their corners. The block is pushed
    outwards until it is clear.
    """
    half_w = cols * COL_SPACING / 2
    half_h = rows * ROW_SPACING / 2
    reach = abs(math.cos(direction)) * half_w + abs(math.sin(direction)) * half_h
    distance = BLOCK_GAP + reach

    for _ in range(80):
        cx = distance * math.cos(direction)
        cy = distance * math.sin(direction)
        rect = (
            cx - half_w - BLOCK_MARGIN,
            cy - half_h - BLOCK_MARGIN,
            cx + half_w + BLOCK_MARGIN,
            cy + half_h + BLOCK_MARGIN,
        )
        if not any(_overlaps(rect, other) for other in taken):
            taken.append(rect)
            return cx, cy
        distance += ROW_SPACING

    taken.append((cx - half_w, cy - half_h, cx + half_w, cy + half_h))
    return cx, cy


def sector_layout(graph, center_id: str, distances: dict[str, int]) -> dict[str, tuple[float, float]]:
    """Place nodes in compact grids in the direction of their relationship type.

    Instead of a radial fan, each type gets its own block where boxes sit
    side by side and stacked against each other. Members of one category
    then read as one group, not as an arc.
    """
    positions: dict[str, tuple[float, float]] = {center_id: (0.0, 0.0)}
    groups = _groups(graph, center_id, distances)

    # Fixed order: the same type ends up in the same place for every company.
    order = [c for c in CATEGORY_DIRECTION if c in groups] + [
        c for c in sorted(groups) if c not in CATEGORY_DIRECTION
    ]

    # The center node reserves its own space so blocks do not land on it.
    taken: list[tuple[float, float, float, float]] = [
        (-BOX_MAX_WIDTH / 2 - BLOCK_MARGIN, -BOX_HEIGHT / 2 - BLOCK_MARGIN,
         BOX_MAX_WIDTH / 2 + BLOCK_MARGIN, BOX_HEIGHT / 2 + BLOCK_MARGIN)
    ]

    for category in order:
        direction = CATEGORY_DIRECTION.get(category, FALLBACK_DIRECTION)

        by_step: dict[int, list[str]] = {}
        for node_id in groups[category]:
            by_step.setdefault(distances.get(node_id, 2), []).append(node_id)

        for step, step_nodes in sorted(by_step.items()):
            cols, rows = _grid_shape(len(step_nodes), direction)
            origin_x, origin_y = _block_origin(direction, cols, rows, taken)

            for index, node_id in enumerate(step_nodes):
                col = index % cols
                row = index // cols
                positions[node_id] = (
                    origin_x + (col - (cols - 1) / 2) * COL_SPACING,
                    origin_y + (row - (rows - 1) / 2) * ROW_SPACING,
                )

    return positions


def sector_labels(graph, center_id: str, distances: dict[str, int]) -> dict[str, tuple[float, float]]:
    """Label on the block's outer edge, in its own direction.

    The label must not sit between the block and the center, where it would
    cover edges; it belongs behind the block as seen from the center.
    """
    positions = sector_layout(graph, center_id, distances)
    labels: dict[str, tuple[float, float]] = {}

    for category, nodes in _groups(graph, center_id, distances).items():
        if not category or not nodes:
            continue
        xs = [positions[n][0] for n in nodes]
        ys = [positions[n][1] for n in nodes]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        half_w = (max(xs) - min(xs)) / 2 + BOX_MAX_WIDTH / 2
        half_h = (max(ys) - min(ys)) / 2 + BOX_HEIGHT / 2

        direction = CATEGORY_DIRECTION.get(category, FALLBACK_DIRECTION)
        dx, dy = math.cos(direction), math.sin(direction)
        reach = abs(dx) * half_w + abs(dy) * half_h + LABEL_MARGIN
        labels[category] = (cx + dx * reach, cy + dy * reach)
    return labels


def _size_scale(revenue: float | None) -> float:
    """Revenue -> 0..1 on a log scale: $100M = 0, $1T = 1."""
    if not revenue or revenue <= 0:
        return 0.0
    return min(1.0, max(0.0, (math.log10(revenue) - 8) / 4))


def network_data(graph, center_id: str, *, group_by_type: bool = True,
                 revenue: dict[str, float] | None = None) -> dict:
    """Network nodes, edges, block labels and click details without pyvis.

    Same layout and styles as render_network (which uses this): the desktop
    app draws the structure with its own vis-network component. Coordinates
    are already in the vis.js coordinate system (y grows downwards). Tooltips
    (`title`) are plain text; they must be escaped for an HTML page.

    Returns {"nodes", "edges", "labels", "details", "distances"}. Besides the vis
    fields a node has real_id, name, ticker, listed, role, step and revenue;
    an edge has type, share_pct, confidence, header and evidence ([{text, source}]).
    """
    revenue = revenue or {}
    # Distance from the center drives size and color: you see at once who is
    # the subject, even if a neighbor has dozens of its own edges.
    distances = nx.single_source_shortest_path_length(
        graph.to_undirected(as_view=True), center_id
    )

    positions = sector_layout(graph, center_id, distances) if group_by_type else {}
    split = _split_types(graph, center_id)

    # A split company gets one drawn node per relationship type, others one.
    render_nodes: list[tuple[str, str, str | None]] = [(center_id, center_id, None)]
    for node_id in graph.nodes:
        if node_id == center_id:
            continue
        if node_id in split:
            render_nodes.extend(
                (f"{node_id}{SPLIT_SEP}{rel_type}", node_id, rel_type)
                for rel_type in split[node_id]
            )
        else:
            render_nodes.append((node_id, node_id, None))

    nodes: list[dict] = []
    for render_id, real_id, slot_type in render_nodes:
        data = graph.nodes[real_id]
        step = distances.get(real_id, 9)
        category = slot_type or _node_category(graph, real_id, distances)
        accent = RELATION_COLORS.get(category, "#9ca3af")

        # A box's size is set by its text, so hierarchy comes from color and
        # font size: the center dark, direct counterparties white with a border
        # in the relationship color, distant ones faded.
        if step == 0:
            # Inverted contrast: a light box on a dark canvas.
            style = {
                "shape": "box",
                "color": {"background": INK, "border": INK},
                "font": {"color": CANVAS_BG, "size": 16},
                "borderWidth": 2,
            }
        elif step == 1:
            scale = _size_scale(revenue.get(real_id))
            style = {
                "shape": "box",
                "color": {"background": PANEL, "border": accent},
                # 11-15 px and a 1-4 px border: a big company stands out, the grid holds.
                "font": {"color": INK, "size": round(11 + 4 * scale) if revenue else 13},
                "borderWidth": round(1 + 3 * scale) if revenue else 2,
            }
        else:
            style = {
                "shape": "box",
                "color": {"background": FAINT_PANEL, "border": FAINT_BORDER},
                "font": {"color": MUTED, "size": 11},
                "borderWidth": 1,
            }

        if render_id in positions:
            x, y = positions[render_id]
            # vis.js y grows DOWNWARDS. Without flipping, competitors
            # (direction "up") would be drawn at the bottom.
            style |= {"x": x, "y": -y, "physics": False}

        name = str(data.get("name", real_id))
        label = short_label(name, data.get("ticker"))
        tooltip_name = name
        if slot_type:
            # The same company as two boxes: the role shows in both the box
            # and the tooltip, so two boxes with the same name do not look like a mistake.
            label = f"{label} · {slot_type}"
            tooltip_name = f"{name} ({slot_type})"
        sales = revenue.get(real_id)
        sales_line = f"\nRevenue ${format_money(sales)}" if sales else ""
        nodes.append({
            "id": render_id,
            "label": label,
            "title": (f"{tooltip_name}{sales_line}\n"
                      + (f"{ROLE_LABELS.get(category, category)} · " if step else "")
                      + f"{step} steps from center"),
            **style,
            "real_id": real_id,
            "name": name,
            "ticker": data.get("ticker") or None,
            "listed": bool(data.get("ticker")),
            "role": category if step else None,
            "step": step,
            "revenue": sales,
        })

    # A block label tells which direction means which relationship.
    labels: list[dict] = []
    if group_by_type:
        for category, (x, y) in sector_labels(graph, center_id, distances).items():
            labels.append({
                "id": f"__label__{category}",
                "category": category,
                "label": category.upper(),
                "x": x,
                "y": -y,
                "color": RELATION_COLORS.get(category, MUTED),
            })

    # The same relationship may be extracted from several sections with different
    # evidence. The rows stay separate in the database, but in the network they
    # are one edge whose tooltip has all the quotes.
    merged: dict[tuple[str, str, str], dict] = {}
    for source, target, data in graph.edges(data=True):
        key = (source, target, data.get("type", ""))
        entry = merged.setdefault(
            key,
            {
                "color": data.get("color", "#666666"),
                "confidence": 0.0,
                "share_pct": None,
                "evidence": [],
            },
        )
        entry["confidence"] = max(entry["confidence"], float(data.get("confidence", 0.5)))
        if data.get("share_pct") is not None:
            entry["share_pct"] = data["share_pct"]
        evidence = " ".join((data.get("evidence") or "").split())
        if evidence and evidence not in entry["evidence"]:
            entry["evidence"].append(evidence)
            entry.setdefault("sources", []).append(
                f"{data.get('filing_id')} ({data.get('fiscal_year')})"
            )

    # A pair whose flow of goods was extracted in both directions (~1.7% of pairs)
    # is drawn without an arrow: either arrow would be half wrong.
    flows = {flow(s_, t_, ty) for (s_, t_, ty) in merged if flow(s_, t_, ty)}
    conflicted = {frozenset(f) for f in flows if (f[1], f[0]) in flows}

    def node_name(node_id: str) -> str:
        return str(graph.nodes[node_id].get("ticker") or graph.nodes[node_id].get("name", node_id))

    edges: list[dict] = []
    for (source, target, rel_type), entry in merged.items():
        count = len(entry["evidence"])
        share = f" - {entry['share_pct']}% of revenue" if entry["share_pct"] else ""
        direction = flow(source, target, rel_type)
        if direction and rel_type in ("supplier", "customer"):
            header = f"{node_name(direction[0])} supplies -> {node_name(direction[1])}{share}"
        elif rel_type == "competitor":
            header = f"{node_name(source)} and {node_name(target)} compete"
        elif direction:
            header = f"{node_name(direction[0])} owns -> {node_name(direction[1])} ({rel_type})"
        else:
            header = f"{rel_type}{share}"
        if count > 1:
            header += f"  ({count} quotes)"

        pairs = list(zip(entry["evidence"], entry.get("sources", [])))
        quotes = "\n\n".join(
            f"{i}. {text}\n   [{src}]" for i, (text, src) in enumerate(pairs, 1)
        )
        # No text on edges: color and block tell the type, and ten overlapping
        # "competitor" words around the center were the hardest part to read.
        # Arrow in the direction of goods (supplier -> company -> customer, owner ->
        # investee). Competitors and pairs extracted both ways get no arrow.
        start = _render_id(source, edge_role(source, target, rel_type, source), split)
        end = _render_id(target, edge_role(source, target, rel_type, target), split)
        arrow = direction is not None and frozenset((source, target)) not in conflicted
        if arrow and direction[0] == target:
            start, end = end, start
        edges.append({
            "from": start,
            "to": end,
            "color": entry["color"],
            "title": f"{header}\n\n{quotes}",
            "width": 1 + 2 * entry["confidence"],
            "arrows": {"to": {"enabled": arrow, "scaleFactor": 0.7}},
            "type": rel_type,
            "share_pct": entry["share_pct"],
            "confidence": entry["confidence"],
            "header": header,
            "evidence": [{"text": text, "source": src} for text, src in pairs],
        })

    details = node_details(graph, center_id, distances)
    for node_id, types in split.items():
        # Both boxes of a split company open the same panel - all of its
        # relationships, not only those of the box that was clicked.
        for rel_type in types:
            details[f"{node_id}{SPLIT_SEP}{rel_type}"] = details[node_id]

    return {"nodes": nodes, "edges": edges, "labels": labels, "details": details,
            "distances": distances}


_NODE_STYLE_KEYS = ("shape", "color", "font", "borderWidth", "x", "y", "physics")


def render_network(graph, center_id: str, *, group_by_type: bool = True,
                   revenue: dict[str, float] | None = None, fill: bool = False) -> str:
    """Draw the network with pyvis and return HTML.

    `revenue` (company id -> revenue) enlarges the font and border of direct
    counterparties. Box dimensions do not change: the layout grid is sized for
    a fixed box, and a bigger one would overlap its neighbor.
    The structure comes from network_data; this only draws it with pyvis.
    """
    # fill=True: the canvas fills the window and the network is refitted whenever
    # the size changes (a desktop app panel whose height varies).
    # cdn_resources="remote": vis.js is loaded from a CDN. An embedded HTML view
    # does not serve local lib files, and then they are not written to disk.
    net = Network(
        height="100vh" if fill else "720px",
        width="100%",
        directed=True,
        bgcolor=CANVAS_BG,
        cdn_resources="remote",
    )
    data = network_data(graph, center_id, group_by_type=group_by_type, revenue=revenue)
    net.set_options(json.dumps(_vis_options(group_by_type)))

    for node in data["nodes"]:
        net.add_node(
            node["id"],
            label=node["label"],
            title=html.escape(node["title"]),
            **{k: node[k] for k in _NODE_STYLE_KEYS if k in node},
        )

    for item in data["labels"]:
        net.add_node(
            item["id"],
            label=item["label"],
            shape="text",
            x=item["x"],
            y=item["y"],
            physics=False,
            font={
                "color": item["color"],
                "size": 15,
                "strokeWidth": 6,
                "strokeColor": CANVAS_BG,
            },
        )

    for edge in data["edges"]:
        net.add_edge(
            edge["from"],
            edge["to"],
            color=edge["color"],
            title=html.escape(edge["title"]),
            width=edge["width"],
            arrows=edge["arrows"],
        )

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        net.write_html(tmp.name, notebook=False)
        page = _strip_pyvis_chrome(Path(tmp.name).read_text(encoding="utf-8"))

    panel = _details_panel(data["details"], center_id)
    # The panel must come after the drawGraph() call so that `network` already
    # exists when the click listener is registered.
    if fill:
        panel += ("<script>(function(){var t;function f(){if(window.network)network.fit({animation:false});}"
                  "window.addEventListener('resize',function(){clearTimeout(t);t=setTimeout(f,60);});"
                  "setTimeout(f,80);})();</script>")
    return page.replace("</body>", panel + "</body>", 1)
