"""Backtesting on SEC data: discretionary insider trades and P/E vs own history.

Steps (all by default, resumes after interruption):

    python scripts/backtest_sec.py                 # all steps
    python scripts/backtest_sec.py fetch-quarterly # companyfacts ~500 fetches -> quarterly_long.parquet
    python scripts/backtest_sec.py fetch-insiders  # 12 quarterly zips -> data/cache/insiders/
    python scripts/backtest_sec.py pe              # P/E z-score backtest
    python scripts/backtest_sec.py insider         # insider signal backtest

One EdgarClient at a time (rate limiter), no parallel fetches. Does not
write to the database. Results go to data/derived/.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from mgterminal.analyze.backtest import _stats, forward_returns, summarize, verdict  # noqa: E402
from mgterminal.analyze.signals_fundamental import (  # noqa: E402
    form345_trades, insider_events, monthly_quintiles, pe_zscore_events, spread_series)
from mgterminal.fetch.derived import DERIVED_DIR, load_table  # noqa: E402
from mgterminal.fetch.edgar import EdgarClient  # noqa: E402
from mgterminal.fetch.financials import fetch_companyfacts, parse_quarterly  # noqa: E402

INSIDER_DIR = ROOT / "data" / "cache" / "insiders"
INSIDER_PAGE = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
SEC_BASE = "https://www.sec.gov"
QUARTERLY_LONG = DERIVED_DIR / "quarterly_long.parquet"
HORIZONS = (5, 21, 63)
REPORT_LAG_DAYS = 45


def sp500() -> pd.DataFrame:
    profiles = load_table("profiles")
    chosen = profiles[profiles["in_sp500"].fillna(False).astype(bool)]
    return chosen.dropna(subset=["cik", "ticker"]).drop_duplicates("ticker")


def _save(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    frame.to_parquet(tmp, index=False)
    tmp.replace(path)


# --- Fetch -------------------------------------------------------------------

def fetch_quarterly(quarters: int = 28) -> None:
    companies = sp500()
    done = pd.read_parquet(QUARTERLY_LONG) if QUARTERLY_LONG.exists() else pd.DataFrame()
    have = set(done["ticker"]) if not done.empty else set()
    todo = companies[~companies["ticker"].isin(have)]
    print(f"companyfacts: {len(todo)} to fetch ({len(have)} done)")
    rows, failed, size, started = [], [], 0, time.time()
    with EdgarClient() as client:
        for i, rec in enumerate(todo.itertuples(), 1):
            try:
                facts = fetch_companyfacts(client, int(rec.cik), store=False)
                size += len(json.dumps(facts))
                for q in parse_quarterly(facts, quarters=quarters):
                    rows.append({"ticker": rec.ticker, "cik": int(rec.cik), **q})
            except Exception as exc:  # one company does not crash the run
                failed.append(rec.ticker)
                print(f"  {rec.ticker}: {exc}")
            if i % 50 == 0 or i == len(todo):
                frame = pd.concat([done, pd.DataFrame(rows)], ignore_index=True)
                _save(frame, QUARTERLY_LONG)
                print(f"  {i}/{len(todo)}  {size / 1e6:.0f} MB (uncompressed JSON)  "
                      f"{time.time() - started:.0f} s", flush=True)
    print(f"done: {len(failed)} failed: {failed}")


def fetch_insiders(count: int = 12) -> None:
    INSIDER_DIR.mkdir(parents=True, exist_ok=True)
    total, started = 0, time.time()
    with EdgarClient() as client:
        client._limiter.wait()
        page = client._client.get(INSIDER_PAGE)
        page.raise_for_status()
        links = sorted(set(re.findall(r'href="([^"]+/(\d{4}q\d)_form345\.zip)"', page.text)),
                       key=lambda m: m[1])
        for href, quarter in links[-count:]:
            target = INSIDER_DIR / f"{quarter}_form345.zip"
            if target.exists() and zipfile.is_zipfile(target):
                print(f"  {quarter}: cached")
                continue
            client._limiter.wait()
            response = client._client.get(SEC_BASE + href if href.startswith("/") else href,
                                          timeout=300)
            response.raise_for_status()
            tmp = target.with_suffix(".part")
            tmp.write_bytes(response.content)
            tmp.replace(target)
            total += len(response.content)
            print(f"  {quarter}: {len(response.content) / 1e6:.1f} MB", flush=True)
    print(f"downloaded {total / 1e6:.0f} MB, {time.time() - started:.0f} s")


# --- Analysis -----------------------------------------------------------------

def _summary_rows(signal: str, group: str, summary: pd.DataFrame) -> pd.DataFrame:
    out = summary.copy()
    out["group"] = [group if g is None or pd.isna(g) else f"{group}: {g}" for g in out["group"]]
    out.insert(0, "signal", signal)
    return out


def run_pe() -> None:
    close = load_table("prices_5y")
    quarterly = pd.read_parquet(QUARTERLY_LONG)
    shares = dict(zip(sp500()["ticker"], sp500()["shares_yahoo"]))
    events = pe_zscore_events(close, quarterly, shares, report_lag_days=REPORT_LAG_DAYS)
    events = forward_returns(close, events, horizons=HORIZONS)
    events["quintile"] = monthly_quintiles(events, "value", 5)
    _save(events, DERIVED_DIR / "backtest_pe_events.parquet")

    parts = []
    for qn in range(1, 6):
        frame = events[events["quintile"] == qn]
        parts.append(_summary_rows("pe_z", f"Q{qn}", summarize(frame, horizons=HORIZONS, signed=False)))
    spread_rows = []
    for h in HORIZONS:
        spread = spread_series(events, h)
        spread_rows.append({"group": None, "horizon": h, **_stats(spread)})
    spread = pd.DataFrame(spread_rows)
    parts.append(_summary_rows("pe_z", "Q1-Q5 (monthly spread)", spread))
    parts.append(_summary_rows("pe_z", "all (signed)", summarize(events, horizons=HORIZONS)))
    result = pd.concat(parts, ignore_index=True)
    _save(result, DERIVED_DIR / "backtest_pe.parquet")

    print(f"P/E events {len(events)} ({events['ticker'].nunique()} companies, "
          f"{events['month'].nunique()} months: {events['month'].min()} - {events['month'].max()})")
    print(result.to_string())
    for h in (21, 63):
        print(f"verdict Q1-Q5 {h} d: {verdict(spread, h)}")


def load_trades() -> pd.DataFrame:
    companies = sp500()
    issuers = dict(zip(companies["cik"].astype(int), companies["ticker"]))
    frames = []
    for path in sorted(INSIDER_DIR.glob("*_form345.zip")):
        with zipfile.ZipFile(path) as z:
            read = lambda name: pd.read_csv(z.open(name), sep="\t", dtype=str,  # noqa: E731
                                            keep_default_na=False, na_values=[""],
                                            quoting=3, on_bad_lines="skip")
            frames.append(form345_trades(read("SUBMISSION.tsv"), read("REPORTINGOWNER.tsv"),
                                         read("NONDERIV_TRANS.tsv"), issuer_ciks=issuers,
                                         footnotes=read("FOOTNOTES.tsv")))
        print(f"  {path.name}: {len(frames[-1])} P/S trades", flush=True)
    trades = pd.concat(frames, ignore_index=True)
    return trades.drop_duplicates(["accession", "code", "trans_date", "shares", "price"])


def run_insider() -> None:
    close = load_table("prices_5y")
    trades = load_trades()
    _save(trades, DERIVED_DIR / "insider_trades.parquet")
    print(f"trades {len(trades)}: {trades['code'].value_counts().to_dict()}, "
          f"10b5-1 share of sales {trades.loc[trades['code'] == 'S', 'plan_10b5_1'].mean():.0%}")
    events = insider_events(trades)
    events = forward_returns(close, events, horizons=HORIZONS)
    _save(events, DERIVED_DIR / "backtest_insider_events.parquet")

    parts = []
    for signal, frame in events.groupby("signal"):
        parts.append(_summary_rows(signal, "all", summarize(frame, horizons=HORIZONS)))
        parts.append(_summary_rows(signal, "trigger",
                                   summarize(frame, by="trigger", horizons=HORIZONS)))
        sized = frame.copy()
        sized["size"] = pd.qcut(sized["value"].rank(method="first"), 3,
                                labels=["small", "medium", "large"])
        parts.append(_summary_rows(signal, "size", summarize(sized, by="size", horizons=HORIZONS)))
    result = pd.concat(parts, ignore_index=True)
    _save(result, DERIVED_DIR / "backtest_insider.parquet")

    print(f"events {len(events)}: {events['signal'].value_counts().to_dict()}")
    print(result.to_string())
    for signal, frame in events.groupby("signal"):
        summary = summarize(frame, horizons=HORIZONS)
        for h in (21, 63):
            print(f"verdict {signal} {h} pv: {verdict(summary, h)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", nargs="?", default="all",
                        choices=["all", "fetch-quarterly", "fetch-insiders", "pe", "insider"])
    args = parser.parse_args()
    started = time.time()
    if args.step in ("all", "fetch-quarterly"):
        fetch_quarterly()
    if args.step in ("all", "fetch-insiders"):
        fetch_insiders()
    if args.step in ("all", "pe"):
        run_pe()
    if args.step in ("all", "insider"):
        run_insider()
    print(f"total time {time.time() - started:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
