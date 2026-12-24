"""Insider trades (like a terminal INSD page) from SEC Form 4 filings.

Form 4 is structured XML, so no language model is needed. The filings are in
the company's own submissions list; each is fetched separately, but they never
change, so caching them permanently is fine.

For an analyst the most relevant are open-market purchases (P) and sales (S).
Awards (A), option exercises (M) and tax withholding (F) are routine.
A 10b5-1 flag means a pre-arranged trading plan: it says less than a
discretionary trade.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date, timedelta
from typing import Any

from mgterminal.fetch.edgar import ARCHIVE_BASE, SUBMISSIONS_URL, EdgarClient

CODE_LABELS = {
    "P": "Open-market purchase",
    "S": "Open-market sale",
    "A": "Award (grant)",
    "M": "Option exercise",
    "F": "Tax withholding",
    "G": "Gift",
    "D": "Disposition to issuer",
    "C": "Conversion",
    "X": "Option exercise",
    "J": "Other",
}
OPEN_MARKET = {"P", "S"}


def _text(node: ET.Element | None, path: str) -> str | None:
    if node is None:
        return None
    found = node.find(path)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def _number(node: ET.Element | None, path: str) -> float | None:
    raw = _text(node, path)
    try:
        return float(raw) if raw is not None else None
    except ValueError:
        return None


def parse_form4(xml_text: str, *, url: str = "", issuer_cik: int | None = None) -> list[dict[str, Any]]:
    """Share transactions in a Form 4 (nonDerivativeTable).

    issuer_cik: if given, a filing is accepted only when it concerns this
    company's shares. Berkshire's submissions list also contains Berkshire's
    own filings on shares of its investees (Lennar, DaVita).
    """
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    if issuer_cik is not None:
        raw = _text(root, "issuer/issuerCik")
        if raw is None or int(raw) != int(issuer_cik):
            return []
    owners = root.findall("reportingOwner")
    names = [_text(o, "reportingOwnerId/rptOwnerName") or "" for o in owners]
    relation = owners[0].find("reportingOwnerRelationship") if owners else None
    roles = []
    if _text(relation, "officerTitle"):
        roles.append(_text(relation, "officerTitle"))
    if _text(relation, "isDirector") in ("1", "true"):
        roles.append("Director")
    if _text(relation, "isTenPercentOwner") in ("1", "true"):
        roles.append("10% owner")
    plan = _text(root, "aff10b5One") in ("1", "true")

    trades = []
    for tx in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = _text(tx, "transactionCoding/transactionCode") or ""
        shares = _number(tx, "transactionAmounts/transactionShares/value")
        price = _number(tx, "transactionAmounts/transactionPricePerShare/value")
        direction = _text(tx, "transactionAmounts/transactionAcquiredDisposedCode/value")
        trades.append({
            "date": _text(tx, "transactionDate/value"),
            "owner": " & ".join(n for n in names if n),
            "role": ", ".join(roles) or "Other",
            "code": code,
            "label": CODE_LABELS.get(code, code or "?"),
            "shares": shares,
            "price": price,
            "value": shares * price if shares is not None and price else None,
            "acquired": direction == "A",
            "shares_after": _number(tx, "postTransactionAmounts/sharesOwnedFollowingTransaction/value"),
            "plan_10b5_1": plan,
            "url": url,
        })
    return trades


def form4_documents(submissions: dict[str, Any], cik: int, *, limit: int) -> list[str]:
    """Raw XML URLs of the latest Form 4 filings."""
    recent = submissions.get("filings", {}).get("recent", {})
    urls = []
    for i, form in enumerate(recent.get("form", [])):
        if form != "4":
            continue
        accession = recent["accessionNumber"][i].replace("-", "")
        # primaryDocument points to the XSL-rendered version (xslF345X06/...);
        # the raw XML is in the same folder without the prefix.
        document = recent["primaryDocument"][i].split("/")[-1]
        urls.append(f"{ARCHIVE_BASE}/{cik}/{accession}/{document}")
        if len(urls) >= limit:
            break
    return urls


def insider_trades(cik: int, *, limit: int = 60, client: EdgarClient | None = None) -> list[dict[str, Any]]:
    """Latest insider trades, newest first."""
    def run(c: EdgarClient) -> list[dict[str, Any]]:
        submissions = c.get_json(SUBMISSIONS_URL.format(cik=cik), use_cache=False)
        trades: list[dict[str, Any]] = []
        for url in form4_documents(submissions, cik, limit=limit):
            try:
                trades += parse_form4(c.get(url), url=url, issuer_cik=cik)
            except (ET.ParseError, RuntimeError):
                continue  # one broken filing does not break the list
        return sorted(trades, key=lambda t: t["date"] or "", reverse=True)

    if client is not None:
        return run(client)
    with EdgarClient() as own:
        return run(own)


def insider_summary(trades: list[dict[str, Any]], *, months: int = 12,
                    today: str | None = None) -> dict[str, Any]:
    """Net open-market trading: purchases minus sales over the given period."""
    now = date.fromisoformat(today) if today else date.today()
    since = (now - timedelta(days=round(months * 30.4))).isoformat()
    window = [t for t in trades if t["code"] in OPEN_MARKET and (t["date"] or "") >= since]
    bought = sum(t["value"] or 0 for t in window if t["code"] == "P")
    sold = sum(t["value"] or 0 for t in window if t["code"] == "S")
    discretionary_sold = sum(t["value"] or 0 for t in window if t["code"] == "S" and not t["plan_10b5_1"])
    return {
        "bought": bought,
        "sold": sold,
        "net": bought - sold,
        "buyers": len({t["owner"] for t in window if t["code"] == "P"}),
        "sellers": len({t["owner"] for t in window if t["code"] == "S"}),
        "discretionary_sold": discretionary_sold,
        "since": since,
    }
