"""Fetch a company's latest 10-K (or 20-F) as sections for reading: data/reviewed/work/<TICKER>/.

    python scripts/review_prepare.py IREN NVDA TSM
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mgterminal.review import prepare  # noqa: E402


def main() -> int:
    status = 0
    previous = "--previous" in sys.argv  # the previous year's filing (year-over-year comparison)
    for ticker in [a for a in sys.argv[1:] if not a.startswith("--")]:
        try:
            meta = prepare(ticker, previous=previous)
            secs = ", ".join(f"{k} {v:,}".replace(",", " ") for k, v in meta["sections"].items())
            print(f"{meta['work']}: {meta['form']} FY{meta['fiscal_year']} {meta['filing_id']} | {secs}"
                  f"{' | exhibit21' if meta['exhibit21'] else ''}")
        except Exception as exc:  # noqa: BLE001 - one ticker does not crash the others
            print(f"{ticker}: ERROR {exc}")
            status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
