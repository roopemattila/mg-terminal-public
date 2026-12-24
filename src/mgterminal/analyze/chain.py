"""Deeper supply chain analysis: country risk, shared and critical suppliers.

A supplier relationship is read from both directions: X names Y as its supplier
(source=X, target=Y, supplier) or Y names X as its customer
(source=Y, target=X, customer). Both mean that Y supplies X.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

# SEC country names and the names in the hand-made table into the same form.
COUNTRY_ALIASES = {
    "Korea, Republic of": "South Korea",
    "Korea": "South Korea",
    "Republic of Korea": "South Korea",
    "Taiwan, Province of China": "Taiwan",
    "Hong Kong": "Hong Kong",
    "China, People's Republic of": "China",
    "United Kingdom of Great Britain and Northern Ireland": "United Kingdom",
    "England": "United Kingdom",
    "Netherlands, The": "Netherlands",
}
# For the Plotly map (ISO-3).
COUNTRY_ISO3 = {
    "United States": "USA", "Taiwan": "TWN", "South Korea": "KOR", "Japan": "JPN", "China": "CHN",
    "Hong Kong": "HKG", "Germany": "DEU", "United Kingdom": "GBR", "Netherlands": "NLD",
    "Switzerland": "CHE", "Ireland": "IRL", "Canada": "CAN", "France": "FRA", "Israel": "ISR",
    "India": "IND", "Singapore": "SGP", "Finland": "FIN", "Italy": "ITA", "Sweden": "SWE",
    "Denmark": "DNK", "Bermuda": "BMU", "Luxembourg": "LUX", "Australia": "AUS",
    "Indonesia": "IDN", "Mexico": "MEX", "Brazil": "BRA",
}


def normalize_country(name: str | None) -> str | None:
    if not name or name != name:  # None or NaN
        return None
    name = str(name).strip()
    return COUNTRY_ALIASES.get(name, name.title() if name.isupper() else name)


def load_manual_countries(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        return {r["company_id"]: normalize_country(r["country"]) for r in csv.DictReader(fh)
                if r.get("company_id") and r.get("country")}


def supplier_index(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """Company -> {supplier -> evidence}."""
    index: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        if r["type"] == "supplier":
            index[r["source_id"]].setdefault(r["target_id"], r)
        elif r["type"] == "customer":
            index[r["target_id"]].setdefault(r["source_id"], r)
    return index


def supplier_countries(index: dict[str, dict[str, dict]], company_id: str,
                       countries: dict[str, str], *, depth: int = 2) -> list[dict[str, Any]]:
    """Suppliers by country and step (1 = direct supplier, 2 = supplier's supplier)."""
    seen = {company_id}
    frontier = [company_id]
    out = []
    for step in range(1, depth + 1):
        nxt = []
        for node in frontier:
            for supplier in index.get(node, {}):
                if supplier in seen:
                    continue
                seen.add(supplier)
                nxt.append(supplier)
                out.append({"company_id": supplier, "step": step, "via": node,
                            "country": countries.get(supplier)})
        frontier = nxt
    return out


def country_summary(suppliers: list[dict[str, Any]]) -> dict[str, Any]:
    """Countries as counts by step; unknown ones separately."""
    by_step: dict[int, Counter] = defaultdict(Counter)
    for s in suppliers:
        by_step[s["step"]][s["country"] or "?"] += 1
    known = sum(1 for s in suppliers if s["country"])
    return {"by_step": {k: dict(v) for k, v in by_step.items()},
            "coverage": known / len(suppliers) if suppliers else None,
            "total": len(suppliers)}


def common_suppliers(index: dict[str, dict[str, dict]], company_id: str,
                     candidates: Iterable[str]) -> list[dict[str, Any]]:
    """Companies that share suppliers with the selected one, most shared first."""
    own = set(index.get(company_id, {}))
    if not own:
        return []
    out = []
    for other in candidates:
        if other == company_id:
            continue
        theirs = set(index.get(other, {}))
        shared = own & theirs
        if shared:
            out.append({"company_id": other, "shared": sorted(shared), "count": len(shared),
                        "jaccard": len(shared) / len(own | theirs)})
    out.sort(key=lambda x: (-x["count"], -x["jaccard"]))
    return out


def critical_suppliers(index: dict[str, dict[str, dict]], dependents: set[str]) -> list[dict[str, Any]]:
    """Suppliers by how many (listed) companies depend on them.

    The ranking weights the companies' OWN disclosures: when a company itself names
    its supplier, the dependence is real. A supplier's own customer list
    (TKO lists 12 media companies as customers) does not mean the customers
    depend on it.
    """
    users: dict[str, set[str]] = defaultdict(set)
    self_reported: dict[str, set[str]] = defaultdict(set)
    for company, suppliers in index.items():
        if company not in dependents:
            continue
        for supplier, row in suppliers.items():
            users[supplier].add(company)
            if row.get("type") == "supplier" and row.get("source_id") == company:
                self_reported[supplier].add(company)
    out = [{"company_id": s, "dependents": sorted(c), "count": len(c),
            "self_reported": len(self_reported[s])} for s, c in users.items()]
    out.sort(key=lambda x: (-x["self_reported"], -x["count"]))
    return out


def margin_group_stats(rows: list[dict[str, Any]], key: str) -> float | None:
    """Group median of the given metric, skipping missing ones."""
    values = sorted(r[key] for r in rows if r.get(key) is not None)
    if not values:
        return None
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
