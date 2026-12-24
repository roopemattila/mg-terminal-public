"""Revenue by segment, geography and product group from the 10-K XBRL instance.

SEC's companyfacts API has no dimensions, so segment figures are read from
the filing's own instance file (`*_htm.xml` for inline XBRL). A value belongs
to a segment when its context has exactly one dimension on a known axis.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any

from mgterminal.fetch.edgar import EdgarClient

NS = {
    "xbrli": "http://www.xbrl.org/2003/instance",
    "xbrldi": "http://xbrl.org/2006/xbrldi",
}
AXES = {
    "segment": "StatementBusinessSegmentsAxis",
    "geography": "StatementGeographicalAxis",
    "product": "ProductOrServiceAxis",
}
REVENUE_CONCEPTS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
)
OPERATING_INCOME = "OperatingIncomeLoss"
COUNTRIES = {
    "US": "United States", "TW": "Taiwan", "CN": "China", "IL": "Israel", "JP": "Japan",
    "KR": "South Korea", "DE": "Germany", "GB": "United Kingdom", "FR": "France", "IN": "India",
    "CA": "Canada", "MX": "Mexico", "SG": "Singapore", "IE": "Ireland", "NL": "Netherlands",
    "CH": "Switzerland", "BR": "Brazil", "AU": "Australia", "HK": "Hong Kong", "MY": "Malaysia",
}
# The newer segment standard (ASU 2023-07) adds a second dimension to segment
# values: ConsolidationItemsAxis = OperatingSegmentsMember. It does not change
# the value, so it is allowed.
NEUTRAL_DIMS = {("srt:ConsolidationItemsAxis", "us-gaap:OperatingSegmentsMember")}

# Roll-up members that contain other members: they would otherwise be counted twice.
AGGREGATES = re.compile(r"NonUs|NonUS|ForeignCountries|International(?!Segment)|AllOther|"
                        r"Consolidat|Elimination|Intersegment|Corporate", re.IGNORECASE)


def member_label(qname: str) -> str:
    """'nvda:ComputeAndNetworkingSegmentMember' -> 'Compute And Networking'."""
    prefix, _, local = qname.partition(":")
    if prefix == "country":
        return COUNTRIES.get(local, local)
    local = re.sub(r"(Segment)?Member$", "", local)
    local = re.sub(r"(?<=[a-z])and(?=[A-Z])", "And", local)  # "HomeandAccessories"
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", local)
    words = re.sub(r"\b([IE]) (?=[A-Z])", lambda m: m.group(1).lower(), words)  # iPhone, eCommerce
    return words.replace(" And ", " & ").strip()


def _contexts(root: ET.Element) -> dict[str, dict[str, Any]]:
    out = {}
    for ctx in root.findall("xbrli:context", NS):
        period = ctx.find("xbrli:period", NS)
        start = period.findtext("xbrli:startDate", namespaces=NS) if period is not None else None
        end = period.findtext("xbrli:endDate", namespaces=NS) if period is not None else None
        dims = {}
        for member in ctx.findall(".//xbrldi:explicitMember", NS):
            dims[member.get("dimension", "")] = (member.text or "").strip()
        out[ctx.get("id")] = {"start": start, "end": end, "dims": dims}
    return out


def parse_segments(xml_text: str) -> dict[str, Any]:
    """Revenue (and operating income for segments) by axis for the last two fiscal years."""
    root = ET.fromstring(xml_text.encode("utf-8"))
    contexts = _contexts(root)

    # (concept, axis, member, end date) -> value; totals use axis ""
    facts: dict[tuple[str, str, str, str], float] = {}
    for element in root:
        tag = element.tag
        if "}" not in tag:
            continue
        local = tag.split("}", 1)[1]
        if local not in REVENUE_CONCEPTS and local != OPERATING_INCOME:
            continue
        ctx = contexts.get(element.get("contextRef"))
        if not ctx or not ctx["start"] or not ctx["end"]:
            continue
        days = (date.fromisoformat(ctx["end"]) - date.fromisoformat(ctx["start"])).days
        if not 330 <= days <= 400:
            continue
        try:
            value = float(element.text)
        except (TypeError, ValueError):
            continue
        dims = {a: m for a, m in ctx["dims"].items() if (a, m) not in NEUTRAL_DIMS}
        if not dims:
            facts.setdefault((local, "", "", ctx["end"]), value)
            continue
        if len(dims) != 1:
            continue
        (axis_qname, member), = dims.items()
        axis = next((k for k, v in AXES.items() if axis_qname.endswith(":" + v)), None)
        if axis is None or AGGREGATES.search(member):
            continue
        facts[(local, axis, member, ctx["end"])] = value

    result: dict[str, Any] = {"fiscal_end": None}
    ends = sorted({k[3] for k in facts if k[1]})
    if not ends:
        return result
    latest = ends[-1]
    previous = ends[-2] if len(ends) > 1 else None
    result["fiscal_end"] = latest
    result["total_revenue"] = next((facts[(c, "", "", latest)] for c in REVENUE_CONCEPTS
                                    if (c, "", "", latest) in facts), None)
    for axis in AXES:
        concept = next((c for c in REVENUE_CONCEPTS
                        if any(k[0] == c and k[1] == axis and k[3] == latest for k in facts)), None)
        if concept is None:
            result[axis] = []
            continue
        members = sorted({k[2] for k in facts if k[0] == concept and k[1] == axis and k[3] == latest})
        members = _drop_rollups(members, {m: facts[(concept, axis, m, latest)] for m in members},
                                facts.get((concept, "", "", latest)))
        rows = []
        for m in members:
            revenue = facts[(concept, axis, m, latest)]
            prev = facts.get((concept, axis, m, previous)) if previous else None
            rows.append({
                "member": m,
                "label": member_label(m),
                "revenue": revenue,
                "previous": prev,
                "growth": revenue / prev - 1 if prev else None,
                "operating_income": facts.get((OPERATING_INCOME, axis, m, latest)),
            })
        rows.sort(key=lambda r: -r["revenue"])
        total = sum(r["revenue"] for r in rows)
        for r in rows:
            r["share"] = r["revenue"] / total if total else None
        result[axis] = rows
    return result


def _drop_rollups(members: list[str], values: dict[str, float], total: float | None) -> list[str]:
    """Remove roll-up members that contain others (Data Center = Compute + Networking).

    If the members sum to more than reported total revenue, greedily remove the
    member whose removal brings the sum closest to the total.
    """
    if not total or total <= 0:
        return members
    kept = list(members)
    while len(kept) > 1:
        current = sum(values[m] for m in kept)
        if current <= total * 1.01:
            break
        best = min(kept, key=lambda m: abs(current - values[m] - total))
        if abs(current - values[best] - total) >= abs(current - total):
            break
        kept.remove(best)
    return kept


def instance_url(client: EdgarClient, filing_url: str) -> str | None:
    """URL of the 10-K XBRL instance, derived from the main document URL."""
    base = filing_url.rsplit("/", 1)[0]
    items = client.get_json(f"{base}/index.json").get("directory", {}).get("item", [])
    names = [i["name"] for i in items]
    inline = [n for n in names if n.endswith("_htm.xml")]
    if inline:
        return f"{base}/{inline[0]}"
    plain = [n for n in names if n.endswith(".xml") and not re.search(r"_(cal|def|lab|pre)\.xml$", n)
             and n != "FilingSummary.xml"]
    return f"{base}/{plain[0]}" if plain else None


def company_segments(filing_url: str, *, client: EdgarClient | None = None) -> dict[str, Any]:
    def run(c: EdgarClient) -> dict[str, Any]:
        url = instance_url(c, filing_url)
        if url is None:
            return {"fiscal_end": None}
        return parse_segments(c.get(url))

    if client is not None:
        return run(client)
    with EdgarClient() as own:
        return run(own)
