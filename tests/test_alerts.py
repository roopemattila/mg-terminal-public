"""Alert collector: recent material 8-Ks, insider purchases and newly read filings."""

from __future__ import annotations

from mgterminal.services.alerts import build_alerts

FEED = {
    "NVDA": {
        "events": [
            {"date": "2026-10-13", "form": "8-K", "items": ["2.02"], "labels": ["Earnings"], "important": True,
             "url": "u1"},
            {"date": "2026-09-01", "form": "8-K", "items": ["2.02"], "labels": ["Earnings"], "important": True,
             "url": "old"},
        ],
        "trades": [
            {"date": "2026-10-10", "code": "P", "owner": "Jensen", "role": "CEO", "value": 2_000_000, "url": "f4"},
            {"date": "2026-10-11", "code": "S", "owner": "X", "role": "CFO", "value": 1e6, "url": "f5"},
        ],
    },
    "CPRT": {"events": [], "trades": []},
}
QUEUE = [{"ticker": "CPRT", "filing_id": "a", "status": "tallennettu", "stored": "2026-10-14T01:47:23",
          "form": "10-K", "fiscal_year": 2026}]


def test_recent_items_only_and_sales_skipped() -> None:
    alerts = build_alerts(FEED, QUEUE, today="2026-10-14")
    kinds = [(a["kind"], a["ticker"]) for a in alerts]
    assert ("New filing", "CPRT") in kinds
    assert ("Insider buy", "NVDA") in kinds
    assert sum(k == "8-K" for k, _ in kinds) == 1            # the September event is too old
    assert not any("CFO" in a["title"] for a in alerts)      # a sale is not an alert
    assert alerts == sorted(alerts, key=lambda a: a["date"], reverse=True)


def test_report_alert_only_for_watched() -> None:
    alerts = build_alerts({"NVDA": FEED["NVDA"]}, QUEUE, today="2026-10-14")
    assert all(a["ticker"] != "CPRT" for a in alerts)
