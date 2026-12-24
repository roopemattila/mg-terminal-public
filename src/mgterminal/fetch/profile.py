"""Company profile from the SEC submissions response (like a terminal DES page).

The industry code (SIC) is the most important peer group filter: in the
financial reviewer's sample, requiring the same industry would have removed
ten wrong competitors without losing a single correct one.
"""

from __future__ import annotations

from typing import Any

from mgterminal.fetch.edgar import EdgarClient


def parse_profile(submissions: dict[str, Any]) -> dict[str, Any]:
    sic = str(submissions.get("sic") or "")
    return {
        "sic": sic,
        "sic_description": submissions.get("sicDescription") or "",
        # Every share class is listed separately (JPM: NYSE nine times).
        "exchanges": list(dict.fromkeys(e for e in submissions.get("exchanges") or [] if e)),
        "fiscal_year_end": submissions.get("fiscalYearEnd") or "",
        "state": submissions.get("stateOfIncorporation") or "",
    }


def company_profile(cik: int, *, client: EdgarClient | None = None) -> dict[str, Any]:
    """Profile. Cached data is fine: industry and exchange rarely change."""
    if client is not None:
        return parse_profile(client.submissions(cik))
    with EdgarClient() as own:
        return parse_profile(own.submissions(cik))


def same_industry(a: str, b: str, *, digits: int = 2) -> bool:
    """Whether two SIC codes are the same industry at the given precision."""
    return bool(a) and bool(b) and a[:digits] == b[:digits]
