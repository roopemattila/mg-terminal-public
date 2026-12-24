"""Alerts for the top bar: recent events at watched companies.

- material 8-Ks (3 days): the same items as in the Chain events panel
- insider open-market purchases (code P, 7 days)
- newly read filings from the automatic run (queue.json, 7 days)

SEC fetches run one after another on a single client (rate limiter) and are
cached for 30 min, so a badge refreshing every 15 min does not load SEC.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from mgterminal.analyze.chain_events import chain_events
from mgterminal.fetch.edgar import EdgarClient
from mgterminal.fetch.events import recent_events
from mgterminal.fetch.insiders import insider_trades
from mgterminal.services.cache import ttl_cache

EVENT_DAYS = 3
INSIDER_DAYS = 7
REPORT_DAYS = 7
MAX_TICKERS = 40


@ttl_cache(1800)
def load_alert_feed(ciks: tuple[tuple[str, int], ...]) -> dict[str, dict[str, list[dict]]]:
    out: dict[str, dict[str, list[dict]]] = {}
    with EdgarClient() as client:
        for ticker, cik in ciks:
            entry: dict[str, list[dict]] = {"events": [], "trades": []}
            try:
                entry["events"] = recent_events(cik, limit=15, client=client)
            except Exception:  # noqa: BLE001 - one company does not break the others
                pass
            try:
                entry["trades"] = insider_trades(cik, limit=8, client=client)
            except Exception:  # noqa: BLE001
                pass
            out[ticker] = entry
    return out


def build_alerts(feed: dict[str, dict[str, list[dict]]], queue: list[dict], *, today: str) -> list[dict[str, Any]]:
    """Pure aggregator (testable): events, purchases and filings, newest first."""
    day = date.fromisoformat(today)
    alerts: list[dict[str, Any]] = []
    events = chain_events({t: f["events"] for t, f in feed.items()}, {t: "" for t in feed},
                          today=today, days=EVENT_DAYS)
    for e in events:
        alerts.append({"id": f"8k:{e['url']}", "kind": "8-K", "ticker": e["ticker"], "date": e["date"],
                       "title": ", ".join(e["labels"]) or e.get("form") or "8-K", "url": e["url"]})
    since = (day - timedelta(days=INSIDER_DAYS)).isoformat()
    for ticker, f in feed.items():
        for t in f["trades"]:
            if t.get("code") == "P" and (t.get("date") or "") >= since:
                value = t.get("value")
                amount = f" {value / 1e6:.1f} M$" if value else ""
                alerts.append({"id": f"p:{t['url']}:{t.get('owner')}", "kind": "Insider buy", "ticker": ticker,
                               "date": t["date"], "title": f"{t.get('owner') or '?'} ({t.get('role')}){amount}",
                               "url": t["url"]})
    report_since = datetime.combine(day - timedelta(days=REPORT_DAYS), datetime.min.time())
    for q in queue:
        stored = q.get("stored")
        if q["ticker"] not in feed:
            continue  # watched companies only
        if q.get("status") == "tallennettu" and stored and datetime.fromisoformat(stored) >= report_since:
            alerts.append({"id": f"r:{q['filing_id']}", "kind": "New filing", "ticker": q["ticker"],
                           "date": stored[:10], "title": f"{q.get('form', '10-K')} FY{q.get('fiscal_year')} read",
                           "url": None})
    return sorted(alerts, key=lambda a: a["date"] or "", reverse=True)


def alerts_view(store: Any, tickers: list[str], errors: Any) -> dict:
    from mgterminal.review import WORK_DIR

    wanted = {t.upper() for t in tickers[:MAX_TICKERS]}
    ciks = tuple(sorted((c["ticker"].upper(), int(c["cik"])) for c in store.listed()
                        if c.get("cik") and c["ticker"].upper() in wanted))
    feed = errors.fetch(load_alert_feed, ciks, what="Alerts", default={}) or {}
    path = WORK_DIR / "queue.json"
    queue = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    return {"alerts": build_alerts(feed, queue, today=date.today().isoformat()), "tickers": len(ciks)}
