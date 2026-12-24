"""A new holding company without filings: the 10-K is fetched with the predecessor's CIK (XOM)."""

from __future__ import annotations

from mgterminal.fetch.edgar import PREDECESSOR_CIKS, EdgarClient


def _recent(forms: list[str]) -> dict:
    n = len(forms)
    return {"filings": {"recent": {
        "form": forms,
        "reportDate": ["2025-12-31"] * n,
        "accessionNumber": [f"0000000000-26-00000{i}" for i in range(n)],
        "filingDate": ["2026-02-18"] * n,
        "primaryDocument": ["doc.htm"] * n,
    }}}


class FakeEdgar(EdgarClient):
    def __init__(self, by_cik: dict[int, dict]) -> None:  # no network
        self.by_cik = by_cik

    def resolve_ticker(self, ticker: str) -> dict:
        return {"cik": 2115436, "title": "ExxonMobil Holdings Corp", "ticker": ticker.upper()}

    def submissions(self, cik: int, *, fresh: bool = False) -> dict:
        return {"name": f"CIK {cik}", **self.by_cik[cik]}


def test_holding_without_10k_falls_back_to_predecessor() -> None:
    edgar = FakeEdgar({2115436: _recent(["8-K", "S-8 POS"]), PREDECESSOR_CIKS["XOM"]: _recent(["10-K"])})
    [filing] = edgar.list_filings("XOM", limit=1)
    assert filing.cik == 34088 and filing.form == "10-K"


def test_holding_with_own_10k_is_used() -> None:
    edgar = FakeEdgar({2115436: _recent(["10-K"])})
    [filing] = edgar.list_filings("XOM", limit=1)
    assert filing.cik == 2115436
