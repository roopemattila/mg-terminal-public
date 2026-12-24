"""Five years of closing prices for S&P 500 companies + SPY for backtesting.

One batch fetch (yf.download) rather than hundreds of separate ones: Yahoo rate-limits
if it is loaded with parallel single fetches. Output:
data/derived/prices_5y.parquet (row = trading day, column = ticker).

    python scripts/build_prices.py
    python scripts/build_prices.py --all   # all ~950 listed companies
    python scripts/build_prices.py --recent  # 5 days for all: the Market view opens instantly
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mgterminal.fetch.derived import DERIVED_DIR, load_table, table_path  # noqa: E402
from mgterminal.fetch.prices import history_batch, recent_closes  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="all listed companies, not only the S&P 500")
    parser.add_argument("--period", default="5y")
    parser.add_argument("--recent", action="store_true",
                        help="only 5 days for all (the Market view's disk cache)")
    args = parser.parse_args()

    profiles = load_table("profiles")
    if profiles.empty:
        print("run scripts/build_market_data.py first", file=sys.stderr)
        return 1
    if args.recent:
        started = time.time()
        close, _ = recent_closes(sorted(profiles["ticker"].dropna()), force=True)
        print(f"{close.shape[1]} tickeria, {time.time() - started:.0f} s")
        return 0
    chosen = profiles if args.all else profiles[profiles["in_sp500"].fillna(False).astype(bool)]
    tickers = sorted({t for t in chosen["ticker"].dropna()} | {"SPY"})
    started = time.time()
    close = history_batch(tickers, period=args.period)
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    tmp = table_path("prices_5y").with_suffix(".tmp")
    close.to_parquet(tmp)
    tmp.replace(table_path("prices_5y"))
    print(f"{close.shape[1]} tickers x {close.shape[0]} days "
          f"({close.index.min().date()} - {close.index.max().date()}), {time.time() - started:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
