"""Company regulatory filings (like a terminal CF page) from SEC 8-K filings.

SEC tags every 8-K with item numbers, so the event type is known without a
language model: 2.02 = earnings release, 5.02 = management change, etc.
The data is in the same `submissions` response the pipeline already uses.
"""

from __future__ import annotations

from typing import Any

from mgterminal.fetch.edgar import ARCHIVE_BASE, EdgarClient

# Item -> (label, material). Material items are highlighted in the feed.
ITEM_LABELS: dict[str, tuple[str, bool]] = {
    "1.01": ("Material agreement", True),
    "1.02": ("Agreement terminated", True),
    "1.03": ("Bankruptcy or receivership", True),
    "1.05": ("Cybersecurity incident", True),
    "2.01": ("Acquisition or disposition completed", True),
    "2.02": ("Earnings release", True),
    "2.03": ("New debt obligation", False),
    "2.04": ("Debt obligation accelerated", True),
    "2.05": ("Restructuring", True),
    "2.06": ("Impairment", True),
    "3.01": ("Listing status changed", True),
    "3.02": ("Equity issuance", False),
    "3.03": ("Shareholder rights changed", False),
    "4.01": ("Auditor changed", True),
    "4.02": ("Financial statements restated", True),
    "5.01": ("Change in control", True),
    "5.02": ("Management or board change", True),
    "5.03": ("Bylaws amended", False),
    "5.05": ("Code of ethics changed", False),
    "5.07": ("Shareholder vote results", False),
    "7.01": ("Investor disclosure (Reg FD)", False),
    "8.01": ("Other event", False),
}
# 9.01 = exhibits; it is in almost every 8-K and says nothing about the event.
IGNORED_ITEMS = {"9.01"}

EVENT_FORMS = {"8-K", "8-K/A"}


def parse_events(submissions: dict[str, Any], cik: int, *, limit: int = 20) -> list[dict[str, Any]]:
    """8-K events from newest to oldest.

    Returns a list of: date, form, items (item numbers), labels,
    important (whether any item is material), url.
    """
    recent = submissions.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    events = []
    for i, form in enumerate(forms):
        if form not in EVENT_FORMS:
            continue
        raw_items = recent.get("items", [""] * len(forms))[i] or ""
        items = [x.strip() for x in raw_items.split(",") if x.strip()]
        items = [x for x in items if x not in IGNORED_ITEMS]
        labels = [ITEM_LABELS.get(x, (f"Item {x}", False))[0] for x in items] or ["Filing"]
        accession = recent["accessionNumber"][i].replace("-", "")
        document = recent.get("primaryDocument", [""] * len(forms))[i]
        events.append({
            "date": recent["filingDate"][i],
            "form": form,
            "items": items,
            "labels": labels,
            "important": any(ITEM_LABELS.get(x, ("", False))[1] for x in items),
            "url": f"{ARCHIVE_BASE}/{cik}/{accession}/{document}",
        })
        if len(events) >= limit:
            break
    return events


def recent_events(cik: int, *, limit: int = 20, client: EdgarClient | None = None) -> list[dict[str, Any]]:
    """Fetch the company's latest 8-K events. Submissions are always fetched fresh."""
    if client is not None:
        return parse_events(client.get_json(_submissions_url(cik), use_cache=False), cik, limit=limit)
    with EdgarClient() as own:
        return parse_events(own.get_json(_submissions_url(cik), use_cache=False), cik, limit=limit)


def _submissions_url(cik: int) -> str:
    from mgterminal.fetch.edgar import SUBMISSIONS_URL

    return SUBMISSIONS_URL.format(cik=cik)
