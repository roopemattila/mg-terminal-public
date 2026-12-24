"""Data for the supply chain panels (phase 1, chain group).

Returns raw data; formatting happens in the UI. The network layout comes
straight from ui/network.py (network_data).

External fetches (Yahoo, SEC) are bound to names in this module
(history_batch, recent_events, EdgarClient) so tests can replace them.
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from mgterminal.analyze.chain import (
    critical_suppliers,
    load_manual_countries,
    normalize_country,
    supplier_index,
)
from mgterminal.analyze.chain_events import chain_events, chain_members, earnings_season
from mgterminal.analyze.concentration import period_year
from mgterminal.analyze.exposure import simulate_shock
from mgterminal.analyze.graph import RELATION_COLORS, build_graph, ego_network
from mgterminal.analyze.market_stats import MARKET
from mgterminal.analyze.themes import (
    CAP_WEIGHTED,
    EQUAL_WEIGHTED,
    central_members,
    load_themes,
    resolve_members,
    theme_edges,
    theme_index,
    theme_returns,
)
from mgterminal.fetch.derived import load_table
from mgterminal.fetch.edgar import EdgarClient
from mgterminal.fetch.events import recent_events
from mgterminal.fetch.prices import history_batch
from mgterminal.services import data as svc
from mgterminal.services.cache import ttl_cache
from mgterminal.ui.network import _vis_options, network_data

HOUR = 3600
CHAIN_LIMIT = 15        # at most this many counterparties: each needs a Yahoo and an SEC fetch
SURPRISE_SANITY = 100.0  # an EPS surprise over 100% on Yahoo is almost always a currency or unit error
COUNTRIES_FILE = Path(__file__).resolve().parents[3] / "data" / "countries_manual.csv"
# By default all relationship types except subsidiaries (they drown the commercial network).
DEFAULT_TYPES = tuple(t for t in RELATION_COLORS if t != "subsidiary")


def _num(value: Any) -> float | None:
    """NaN and inf -> None (JSON does not know them)."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def parse_types(types: str | None) -> tuple[str, ...]:
    if types is None:
        return DEFAULT_TYPES
    return tuple(t.strip() for t in types.split(",") if t.strip())


# --- Cached fetches ------------------------------------------------------------

@ttl_cache(600)
def load_supplier_index(store) -> dict:
    return supplier_index(store.relationships(min_confidence=0.3))


@ttl_cache(600)
def load_countries() -> dict[str, str]:
    """Company id -> headquarters country: SEC addresses + a hand-checked table."""
    out: dict[str, str] = {}
    profiles = load_table("profiles")
    if not profiles.empty and "country" in profiles:
        for cid, country in zip(profiles["company_id"], profiles["country"]):
            norm = normalize_country(country)
            if cid and norm:
                out[cid] = norm
    out.update(load_manual_countries(COUNTRIES_FILE))
    return out


@ttl_cache(HOUR)
def load_history_batch(tickers: tuple[str, ...], period: str = "1y") -> pd.DataFrame:
    return history_batch(list(tickers), period=period)


def load_histories(tickers: Iterable[str]) -> dict[str, list[dict]]:
    """Earnings histories in parallel (Yahoo); a failed ticker = empty list."""
    def one(ticker: str) -> tuple[str, list[dict]]:
        try:
            return ticker, svc.load_earnings_history(ticker)
        except Exception:  # noqa: BLE001 - one missing ticker does not break the chain
            return ticker, []

    tickers = list(tickers)
    if not tickers:
        return {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(one, tickers))


def load_quotes(tickers: Iterable[str]) -> dict[str, dict]:
    def one(ticker: str) -> tuple[str, dict]:
        try:
            return ticker, svc.load_quote(ticker)
        except Exception:  # noqa: BLE001
            return ticker, {}

    tickers = list(tickers)
    if not tickers:
        return {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, tickers))


@ttl_cache(HOUR)
def load_chain_event_feed(ciks: tuple[tuple[str, int], ...]) -> dict[str, list[dict]]:
    """Counterparty 8-Ks one after another: every EDGAR client has its own rate limiter,
    so parallel fetches could exceed SEC's 10 requests per second."""
    out: dict[str, list[dict]] = {}
    with EdgarClient() as client:
        for ticker, cik in ciks:
            try:
                out[ticker] = recent_events(cik, limit=25, client=client)
            except Exception:  # noqa: BLE001
                out[ticker] = []
    return out


@ttl_cache(600)
def load_theme_defs() -> dict:
    return load_themes()


def _names(store) -> dict[str, dict]:
    return {c["id"]: c for c in store.companies()}


def _label(names: dict[str, dict], cid: str) -> str:
    info = names.get(cid, {})
    ticker = info.get("ticker")
    return f"{ticker} · {info.get('name', cid)}" if ticker else info.get("name", cid)


# --- Network ----------------------------------------------------------------------

def graph_view(store, company: dict, *, radius: int = 1, min_confidence: float = 0.3,
               types: tuple[str, ...] = DEFAULT_TYPES, radial: bool = True,
               group_by_type: bool = True) -> dict:
    """Network structure for vis-network."""
    raw_rows = [r for r in store.relationships(min_confidence=min_confidence) if r["type"] in types]
    rows = svc.checked_shares(raw_rows, svc.load_trusted(store))
    graph = build_graph(rows)
    company_id = company["id"]
    base = {"center": company_id, "colors": dict(RELATION_COLORS),
            "options": _vis_options(group_by_type), "group_by_type": group_by_type}
    if company_id not in graph:
        return {**base, "nodes": [], "edges": [], "labels": [], "details": {},
                "count": 0, "direct": 0}
    subgraph = ego_network(graph, company_id, radius=radius, radial=radial)
    direct = len(list(graph.to_undirected(as_view=True).neighbors(company_id)))
    data = network_data(subgraph, company_id, group_by_type=group_by_type,
                        revenue=svc.latest_revenue(svc.revenue_map()))
    edges = [{"id": f"e{i}", **e} for i, e in enumerate(data["edges"])]
    for e in edges:
        e["share_pct"] = _num(e["share_pct"])
    details = {k: {**v, "relations": [{**r, "share_pct": _num(r["share_pct"])} for r in v["relations"]]}
               for k, v in data["details"].items()}
    segments = _segment_lookup()
    nodes = [{**n, "segment": competitor_segment(n.get("ticker"), segments),
              "note": None if n.get("ticker") else non_sec_note(n.get("name") or "")} for n in data["nodes"]]
    return {**base, "nodes": nodes, "edges": edges, "labels": data["labels"],
            "details": details, "count": subgraph.number_of_nodes(), "direct": direct}


# Competitor segments for the board view (no flow of goods, so grouped by
# industry). GICS sub-industry first (S&P 500), otherwise SEC's SIC description.
SEGMENT_ORDER = ("Semiconductors", "Cloud & software", "Networking & servers", "Other", "Private and foreign")
_GICS_SEGMENTS = {
    "Semiconductors": "Semiconductors",
    "Semiconductor Materials & Equipment": "Semiconductors",
    "Interactive Media & Services": "Cloud & software",
    "Broadline Retail": "Cloud & software",
    "Systems Software": "Cloud & software",
    "Application Software": "Cloud & software",
    "Internet Services & Infrastructure": "Cloud & software",
    "IT Consulting & Other Services": "Cloud & software",
    "Communications Equipment": "Networking & servers",
    "Technology Hardware, Storage & Peripherals": "Networking & servers",
    "Electronic Components": "Networking & servers",
    "Electronic Equipment & Instruments": "Networking & servers",
    "Electronic Manufacturing Services": "Networking & servers",
}
_SIC_SEGMENTS = (
    ("semiconductor", "Semiconductors"),
    ("prepackaged software", "Cloud & software"),
    ("computer programming", "Cloud & software"),
    ("data processing", "Cloud & software"),
    ("computer integrated", "Cloud & software"),
    ("business services", "Cloud & software"),
    ("communications equipment", "Networking & servers"),
    ("computer", "Networking & servers"),
    ("electronic", "Networking & servers"),
    ("optical", "Networking & servers"),
)


@ttl_cache(3600)
def _segment_lookup() -> dict[str, tuple[str | None, str | None]]:
    """Ticker -> (GICS sub-industry, SIC description) from the prebuilt profiles."""
    profiles = load_table("profiles")
    if profiles.empty:
        return {}
    out: dict[str, tuple[str | None, str | None]] = {}
    for t, gics, sic in profiles[["ticker", "gics_sub_industry", "sic_description"]].itertuples(index=False):
        if isinstance(t, str):
            out[t.upper()] = (gics if isinstance(gics, str) else None, sic if isinstance(sic, str) else None)
    return out


def competitor_segment(ticker: str | None, lookup: dict[str, tuple[str | None, str | None]]) -> str:
    if not ticker:
        return "Private and foreign"
    gics, sic = lookup.get(ticker.upper(), (None, None))
    if gics and gics in _GICS_SEGMENTS:
        return _GICS_SEGMENTS[gics]
    low = (sic or "").lower()
    for needle, segment in _SIC_SEGMENTS:
        if needle in low:
            return segment
    return "Other"


# --- Disruption simulation ----------------------------------------------------------

def shock_view(store, company: dict, *, origin: str | None = None, depth: int = 2) -> dict:
    """Who is hurt if the company (or a direct counterparty) stops."""
    rows = store.relationships(min_confidence=0.3)
    names = _names(store)
    trusted = svc.load_trusted(store)
    revenues = svc.revenue_map()
    kinds = ("customer", "supplier")
    involved = {r["source_id"] for r in rows if r["type"] in kinds} | \
               {r["target_id"] for r in rows if r["type"] in kinds}
    neighbours = sorted(
        {r["target_id"] for r in rows if r["source_id"] == company["id"] and r["type"] in kinds}
        | {r["source_id"] for r in rows if r["target_id"] == company["id"] and r["type"] in kinds}
    )
    options = [company["id"]] + [n for n in neighbours if n in involved]
    if origin and origin not in options and origin in involved:
        options.append(origin)  # a selection coming from the Critical suppliers panel
    if not origin or origin not in options:
        origin = company["id"]

    def entry(cid: str) -> dict:
        info = names.get(cid, {})
        return {"id": cid, "ticker": info.get("ticker") or None, "name": info.get("name", cid),
                "label": _label(names, cid)}

    impacts = simulate_shock(rows, origin, revenues, depth=depth, trusted=trusted)
    latest = svc.latest_revenue(revenues)
    out_rows = []
    for i in impacts:
        who = entry(i["company_id"])
        revenue = latest.get(i["company_id"])
        dollars = revenue * i["loss"] if i["loss"] and revenue else None
        out_rows.append({
            "company_id": i["company_id"], "ticker": who["ticker"], "name": who["name"],
            "label": who["label"], "direction": i["direction"], "step": i["step"],
            "loss": _num(i["loss"]), "dollars": _num(dollars),
            "via": i["via"], "via_label": _label(names, i["via"]),
            "evidence": (i.get("evidence") or "")[:400],
        })
    quantified = [r for r in out_rows if r["loss"] is not None]
    lost = sum(r["dollars"] or 0 for r in quantified)
    return {
        "origin": origin,
        "depth": depth,
        "options": [entry(cid) for cid in options],
        "impacts": out_rows,
        "summary": {"count": len(out_rows), "quantified": len(quantified),
                    "lost": lost or None},
    }


# --- Chain earnings season and events ---------------------------------------------

def _members(store, company: dict) -> list[dict]:
    rows = store.relationships(min_confidence=0.3)
    listed = {c["id"]: c for c in store.listed()}
    return chain_members(rows, company["id"], listed)[:CHAIN_LIMIT]


def _surprise(value: float | None) -> tuple[float | None, bool]:
    """(value, unreliable): a surprise over 100% is flagged as unreliable."""
    value = _num(value)
    if value is None:
        return None, False
    return value, abs(value) > SURPRISE_SANITY


def season_view(store, company: dict, errors) -> dict:
    """The chain's earnings season relative to the company's latest release."""
    members = _members(store, company)
    if not members:
        return {"members": [], "summary": None, "focal": None}
    tickers = tuple(sorted({company["ticker"], *(m["ticker"] for m in members)}))
    histories = errors.fetch(load_histories, tickers, what="Earnings releases", default={}) or {}
    close = errors.fetch(load_history_batch, tuple(sorted({*tickers, MARKET})), "1y",
                         what="Prices", default=None)
    season = earnings_season(histories.get(company["ticker"], []),
                             {m["ticker"]: histories.get(m["ticker"], []) for m in members},
                             close, today=date.today().isoformat())
    relation = {m["ticker"]: m["relation"] for m in members}
    focal = season["focal"]
    summary = season["summary"]
    median, median_bad = _surprise(summary.get("median_surprise"))
    rows = []
    for m in season["members"]:
        surprise, bad = _surprise(m["eps_surprise_pct"])
        rows.append({
            "reported": bool(m["reported_since_focal"]),
            "ticker": m["ticker"],
            "relation": relation.get(m["ticker"], ""),
            "last_report": m["last_report"],
            "eps_surprise_pct": surprise,
            "surprise_unreliable": bad,
            "reaction": _num(m.get("reaction")),
            "reaction_days": m.get("reaction_days") or 0,
            "next_report": m["next_report"],
        })
    return {
        "focal": {"last": (focal.get("last") or {}).get("date"),
                  "next": (focal.get("next") or {}).get("date")},
        "summary": {
            "reported_count": summary["reported_count"],
            "member_count": summary["member_count"],
            "median_surprise": median,
            "median_unreliable": median_bad,
            "mean_reaction": _num(summary.get("mean_reaction")),
            "positive_share": _num(summary.get("positive_share")),
        },
        "members": rows,
    }


def chain_events_view(store, company: dict, errors, *, days: int = 90) -> dict:
    """Material 8-K events of counterparties."""
    members = [m for m in _members(store, company) if m.get("cik")]
    if not members:
        return {"events": [], "members": 0, "days": days}
    feed = errors.fetch(load_chain_event_feed,
                        tuple((m["ticker"], int(m["cik"])) for m in members),
                        what="Chain events", default={}) or {}
    events = chain_events(feed, {m["ticker"]: m["relation"] for m in members},
                          today=date.today().isoformat(), days=days)
    return {"events": events[:60], "members": len(members), "days": days}


# --- Themes -----------------------------------------------------------------------

def theme_list(errors) -> list[dict]:
    themes = errors.fetch(load_theme_defs, what="Themes", default={}) or {}
    return [{"name": name, "description": t["description"], "members": len(t["members"])}
            for name, t in themes.items()]


def _series(s: pd.Series) -> list[list]:
    s = s.dropna()
    return [[ts.strftime("%Y-%m-%d"), float(v)] for ts, v in s.items()]


def theme_view(store, name: str | None, errors, *, competitors: bool | None = None) -> dict | None:
    """Theme members, network, index and upcoming earnings releases."""
    themes = errors.fetch(load_theme_defs, what="Themes", default={}) or {}
    if not themes:
        return None
    if not name or name not in themes:
        name = next(iter(themes))
    theme = themes[name]
    members = resolve_members(theme["members"], store.companies())
    member_ids = {m["id"] for m in members}
    tickers = tuple(sorted(m["ticker"] for m in members if m.get("ticker")))

    quotes = errors.fetch(load_quotes, tickers, what="Prices", default={}) or {}
    close = errors.fetch(load_history_batch, tuple(sorted({*tickers, MARKET})), "1y",
                         what="Price history", default=None)
    caps = {t: _num((q or {}).get("market_cap")) for t, q in quotes.items()}
    member_close = (close[[t for t in tickers if t in close]]
                    if close is not None and not close.empty else pd.DataFrame())
    index = theme_index(member_close, caps) if not member_close.empty else pd.DataFrame()
    returns = theme_returns(member_close) if not member_close.empty else {}

    edges = theme_edges(store.relationships(min_confidence=0.3), member_ids)
    commercial = [e for e in edges if e["type"] != "competitor"]
    if competitors is None:
        competitors = len(commercial) < 3
    shown = edges if competitors else commercial

    # Network: box = market cap, competitors dashed, arrow from supplier to buyer
    # and from owner to investee.
    biggest = max([c for c in caps.values() if c] or [1.0])
    nodes = []
    for m in members:
        cap = caps.get(m.get("ticker") or "") or 0
        scale = (cap / biggest) ** 0.5 if cap else 0.0
        nodes.append({
            "id": m["id"], "label": m.get("ticker") or m["name"][:18],
            "ticker": m.get("ticker"), "name": m["name"], "role": m.get("role", ""),
            "market_cap": cap or None, "scale": scale,
        })
    net_edges = []
    for i, e in enumerate(shown):
        start, end = e["source_id"], e["target_id"]
        if e["type"] in ("supplier", "owner"):
            start, end = end, start
        net_edges.append({"id": f"t{i}", "from": start, "to": end, "type": e["type"],
                          "color": RELATION_COLORS.get(e["type"], "#8a94a6"),
                          "count": e.get("count", 1),
                          "evidence": (e.get("evidence") or "")[:300]})

    cap_ret = eq_ret = None
    series: dict[str, list] = {}
    if not index.empty:
        cap_s, eq_s = index[CAP_WEIGHTED].dropna(), index[EQUAL_WEIGHTED].dropna()
        cap_ret = _num(cap_s.iloc[-1] / 100 - 1) if len(cap_s) else None
        eq_ret = _num(eq_s.iloc[-1] / 100 - 1) if len(eq_s) else None
        series = {CAP_WEIGHTED: _series(cap_s), EQUAL_WEIGHTED: _series(eq_s)}
        if close is not None and MARKET in close:
            market = close[MARKET].dropna()
            if len(market) and market.iloc[0]:
                series["S&P 500"] = _series(market / market.iloc[0] * 100)

    central = central_members(edges, member_ids)
    by_id = {m["id"]: m for m in members}
    tag = lambda cid: by_id[cid].get("ticker") or by_id[cid]["name"]  # noqa: E731
    hubs = [{"id": c["id"], "label": tag(c["id"]), "degree": c["degree"]}
            for c in central if c["degree"] > 0][:3]
    lonely = [tag(c["id"]) for c in central if c["degree"] == 0]

    histories = errors.fetch(load_histories, tickers, what="Earnings releases", default={}) or {}
    today = date.today().isoformat()
    upcoming = []
    for ticker, history in histories.items():
        future = [h for h in history if h.get("eps_actual") is None and h["when"][:10] >= today]
        if future:
            upcoming.append({"ticker": ticker, "date": min(h["when"][:10] for h in future)})
    upcoming.sort(key=lambda u: (u["date"], u["ticker"]))

    table = [{
        "id": m["id"], "ticker": m.get("ticker"), "name": m["name"], "role": m.get("role", ""),
        "market_cap": caps.get(m.get("ticker") or ""),
        "return_1y": _num(returns.get(m.get("ticker") or "")),
    } for m in members]
    table.sort(key=lambda r: -(r["market_cap"] or 0))

    return {
        "name": name,
        "description": theme["description"],
        "themes": list(themes),
        "competitors": competitors,
        "summary": {"members": len(members),
                    "market_cap": sum(v for v in caps.values() if v) or None,
                    "return_cap": cap_ret, "return_equal": eq_ret,
                    "edges": len(edges), "commercial": len(commercial)},
        "nodes": nodes,
        "edges": net_edges,
        "index": series,
        "hubs": hubs,
        "lonely": lonely,
        "members": table,
        "upcoming": upcoming[:15],
    }


# --- Critical suppliers ---------------------------------------------------------

def critical_view(store, *, limit: int = 150) -> dict:
    """Suppliers that at least two listed companies have themselves reported depending on."""
    index = load_supplier_index(store)
    names = _names(store)
    countries = load_countries()
    listed_ids = {cid for cid, c in names.items() if c.get("ticker")}
    critical = [c for c in critical_suppliers(index, listed_ids) if c["self_reported"] >= 2]
    rows = []
    for c in critical[:limit]:
        sid = c["company_id"]
        info = names.get(sid, {})
        country = countries.get(sid, "")
        dependents = [names.get(d, {}).get("ticker") or d for d in c["dependents"]]
        rows.append({
            "id": sid,
            "ticker": info.get("ticker") or None,
            "name": info.get("name", sid),
            "label": _label(names, sid),
            "country": country or None,
            "self_reported": c["self_reported"],
            "count": c["count"],
            "dependents": ", ".join(dependents[:12]),
            "first_dependent": names.get(c["dependents"][0], {}).get("ticker") if c["dependents"] else None,
        })
    return {"rows": rows, "total": len(critical)}


# --- Customer concentration ---------------------------------------------------------

def _current_period(d: dict) -> bool:
    """Whether a customer share sentence concerns the filing's own fiscal year (not an older one)."""
    year = period_year(d.get("evidence") or "")
    return year is None or d.get("fiscal_year") is None or year >= int(d["fiscal_year"])


def concentration_view() -> dict | None:
    """Companies by the share of their largest single customer."""
    data = load_table("concentration")
    if data.empty:
        return None
    latest = data[data["fiscal_year"] == data.groupby("ticker")["fiscal_year"].transform("max")]
    latest = latest[[_current_period(r) for r in latest.to_dict("records")]]
    singles = latest[latest["single"] & ~latest["none"]]
    best = singles.sort_values("pct", ascending=False).drop_duplicates("ticker")
    groups = latest[~latest["single"] & ~latest["none"]].sort_values("pct", ascending=False) \
        .drop_duplicates("ticker").set_index("ticker")
    nones = set(latest[latest["none"]]["ticker"])
    profiles = load_table("profiles")
    names = dict(zip(profiles["ticker"], profiles["name"])) if not profiles.empty else {}
    sectors = dict(zip(profiles["ticker"], profiles["gics_sector"])) \
        if not profiles.empty and "gics_sector" in profiles else {}
    rows = []
    for r in best.to_dict("records"):
        t = r["ticker"]
        group = (f"{groups.loc[t, 'who']}: {groups.loc[t, 'pct']:g} %".replace(".", ",")
                 if t in groups.index else "")
        rows.append({
            "ticker": t,
            "name": names.get(t, "") or "",
            "sector": (sectors.get(t) if isinstance(sectors.get(t), str) else "") or "",
            "pct": _num(r["pct"]),
            "who": r["who"],
            "group": group,
            "fiscal_year": int(r["fiscal_year"]) if _num(r.get("fiscal_year")) is not None else None,
            "evidence": r["evidence"],
        })
    return {
        "rows": rows,
        "summary": {"single": len(rows),
                    "over_20": sum(1 for r in rows if (r["pct"] or 0) > 20),
                    "none_over_10": len(nones - set(best["ticker"]))},
    }


# --- Companies without SEC filings -------------------------------------------------

# Known supply chain companies with no 10-K/20-F: they appear only as targets in
# other companies' filings. The key is a canonical_key-style prefix.
NON_SEC: dict[str, str] = {
    "openai": "Private, no SEC filings",
    "anthropic": "Private, no SEC filings",
    "xai": "Private, no SEC filings",
    "space exploration": "Private (SpaceX), no SEC filings",
    "spacex": "Private, no SEC filings",
    "databricks": "Private, no SEC filings",
    "stripe": "Private, no SEC filings",
    "bosch": "Private (Germany)",
    "robert bosch": "Private (Germany)",
    "huawei": "Private (China)",
    "samsung": "Listed: Korea (KRX), no SEC filings",
    "sk hynix": "Listed: Korea (KRX), no SEC filings",
    "lg ": "Listed: Korea (KRX), no SEC filings",
    "hon hai": "Listed: Taiwan (TWSE), no SEC filings",
    "foxconn": "Listed: Taiwan (TWSE), no SEC filings",
    "mediatek": "Listed: Taiwan (TWSE), no SEC filings",
    "quanta computer": "Listed: Taiwan (TWSE), no SEC filings",
    "wistron": "Listed: Taiwan (TWSE), no SEC filings",
    "wiwynn": "Listed: Taiwan (TWSE), no SEC filings",
    "kioxia": "Listed: Tokyo, no SEC filings",
    "tokyo electron": "Listed: Tokyo, no SEC filings",
    "panasonic": "Listed: Tokyo, no SEC filings",
    "denso": "Listed: Tokyo, no SEC filings",
    "catl": "Listed: Shenzhen, no SEC filings",
    "contemporary amperex": "Listed: Shenzhen, no SEC filings",
    "byd": "Listed: Hong Kong/Shenzhen, no SEC filings",
    "smic": "Listed: Hong Kong/Shanghai, no SEC filings",
    "semiconductor manufacturing international": "Listed: Hong Kong/Shanghai, no SEC filings",
    "infineon": "Listed: Frankfurt, no SEC filings",
    "siemens": "Listed: Frankfurt, no SEC filings",
    "airbus": "Listed: Paris, no SEC filings",
    "carl zeiss": "Private (Germany, foundation-owned)",
}


def non_sec_note(name: str) -> str | None:
    """Note for a company without SEC filings (None = unknown)."""
    from mgterminal.resolve.names import canonical_key

    key = canonical_key(name) + " "
    return next((note for prefix, note in NON_SEC.items() if key.startswith(prefix)), None)


# --- Year-over-year changes ---------------------------------------------------------

REVIEWED_GLOB = "data/reviewed/*.json"
TYPE_LABELS = {"supplier": "supplier", "customer": "customer", "competitor": "competitor",
               "investment": "investment", "owner": "owner", "subsidiary": "subsidiary"}


def reviewed_filing_ids() -> frozenset[str]:
    """Reviewed filings (data/reviewed/*.json). Comparison is fair only between them:
    Ollama and the reviewer find different things even in the same text."""
    import json as _json

    from mgterminal.config import PROJECT_ROOT

    out = set()
    for path in (PROJECT_ROOT / "data" / "reviewed").glob("*.json"):
        try:
            out.add(_json.loads(path.read_text(encoding="utf-8"))["filing_id"])
        except (OSError, ValueError, KeyError):
            continue
    return frozenset(out)


def changes_view(store: Any, company: dict, reviewed_ids: frozenset[str] | None = None) -> dict:
    """New and dropped counterparties between the reporter's two latest fiscal years.

    Subsidiaries are left out (changes in the Exhibit 21 list are noise).
    The comparison is made only if both years were read the same way.
    """
    reviewed_ids = reviewed_filing_ids() if reviewed_ids is None else reviewed_ids
    rows = [r for r in store.relationships(company_id=company["id"], min_confidence=0.0, latest_only=False)
            if r["source_id"] == company["id"] and r["type"] != "subsidiary" and r.get("fiscal_year")]
    years = sorted({r["fiscal_year"] for r in rows}, reverse=True)
    base = {"ticker": company["ticker"], "years": years, "added": [], "removed": [], "kept": 0}
    if len(years) < 2:
        return {**base, "note": "Only one year's filing in the database."}
    latest, previous = years[0], years[1]
    filings = {y: {r["filing_id"] for r in rows if r["fiscal_year"] == y} for y in (latest, previous)}
    if not all(ids <= reviewed_ids for ids in filings.values()):
        return {**base, "latest_year": latest, "previous_year": previous,
                "note": "The years were not read the same way; a comparison would not be reliable."}

    def keyed(year: int) -> dict[tuple[str, str], dict]:
        return {(r["target_id"], r["type"]): r for r in rows if r["fiscal_year"] == year}

    now, before = keyed(latest), keyed(previous)

    def item(r: dict) -> dict:
        return {"target": r["target_name"], "ticker": r.get("target_ticker"), "type": r["type"],
                "type_label": TYPE_LABELS.get(r["type"], r["type"]), "share_pct": r.get("share_pct"),
                "evidence": r.get("evidence", "")}

    added = sorted((item(now[k]) for k in now.keys() - before.keys()), key=lambda x: (x["type"], x["target"]))
    removed = sorted((item(before[k]) for k in before.keys() - now.keys()), key=lambda x: (x["type"], x["target"]))
    return {**base, "latest_year": latest, "previous_year": previous, "added": added, "removed": removed,
            "kept": len(now.keys() & before.keys())}
