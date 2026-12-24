"""Backtest two Yahoo signals: chain earnings season and analyst changes.

Phase 1 (fetch): earnings releases (earnings_history) and analyst changes
(upgrades_downgrades) for S&P 500 companies. Fetches run SEQUENTIALLY with pauses:
Yahoo rate-limits parallel bursts (HTTP 429). Raw data is cached in
data/derived/yahoo_fetch_cache.jsonl, so an interrupted fetch resumes.

Results (data/derived/):
    earnings.parquet               all releases, including upcoming
    analyst_actions.parquet        analyst rows
    backtest_chain.parquet         summary, signal 1
    backtest_chain_events.parquet  events, signal 1
    backtest_analysts.parquet      summary, signal 2
    backtest_analysts_events.parquet

    python scripts/backtest_yahoo.py              # fetch missing + analyze
    python scripts/backtest_yahoo.py --no-fetch   # analysis from the cache only
    python scripts/backtest_yahoo.py --retry-empty
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from mgterminal.analyze.backtest import forward_returns, summarize, verdict  # noqa: E402
from mgterminal.analyze.chain_events import chain_members  # noqa: E402
from mgterminal.analyze.signals_earnings import (  # noqa: E402
    actions_frame,
    add_reaction_days,
    analyst_events,
    chain_season_events,
    earnings_frame,
    evaluate_chain_prediction,
    label_summary,
    month_clustered_t,
    quintile_summary,
    window_returns,
)
from mgterminal.fetch.derived import DERIVED_DIR, load_table, table_path  # noqa: E402

CACHE = DERIVED_DIR / "yahoo_fetch_cache.jsonl"
PAUSE = 0.7
RATE_WAIT = 60
HORIZONS = (5, 21, 63)


# --------------------------------------------------------------------------- fetch

def _is_rate_limit(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return "ratelimit" in text or "too many requests" in text or "429" in text


def _call(fn, label: str):
    """Call fn; 429 -> wait 60 s and retry (at most 5 times)."""
    for attempt in range(6):
        try:
            return fn(), None
        except Exception as exc:  # noqa: BLE001
            if _is_rate_limit(exc) and attempt < 5:
                print(f"  {label}: rate limited (429), waiting {RATE_WAIT} s", flush=True)
                time.sleep(RATE_WAIT)
                continue
            return None, f"{type(exc).__name__}: {exc}"[:300]
    return None, "rate limit did not ease"


def _fetch_one(ticker: str) -> dict:
    import yfinance as yf

    from mgterminal.fetch.prices import earnings_history, yahoo_symbol

    earnings, err1 = _call(lambda: earnings_history(ticker, limit=24), f"{ticker} earnings")
    time.sleep(PAUSE)

    def actions():
        frame = yf.Ticker(yahoo_symbol(ticker)).upgrades_downgrades
        if frame is None or len(frame) == 0:
            return []
        frame = frame.reset_index()
        frame["GradeDate"] = pd.to_datetime(frame["GradeDate"]).dt.strftime("%Y-%m-%dT%H:%M:%S")
        return json.loads(frame.to_json(orient="records"))

    acts, err2 = _call(actions, f"{ticker} analysts")
    return {"ticker": ticker, "earnings": earnings or [], "actions": acts or [],
            "errors": [e for e in (err1, err2) if e], "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}


def _read_cache() -> dict[str, dict]:
    out: dict[str, dict] = {}
    if CACHE.exists():
        for line in CACHE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["ticker"]] = rec  # a later row wins (refetch)
    return out


def fetch_all(tickers: list[str], *, retry_empty: bool) -> dict[str, dict]:
    cache = _read_cache()
    todo = [t for t in tickers if t not in cache
            or (retry_empty and (not cache[t]["earnings"] or cache[t]["errors"]))]
    print(f"to fetch {len(todo)} / {len(tickers)} tickers", flush=True)
    started = time.time()
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    with CACHE.open("a", encoding="utf-8") as fh:
        for i, ticker in enumerate(todo, 1):
            rec = _fetch_one(ticker)
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            cache[ticker] = rec
            if i % 25 == 0 or rec["errors"]:
                print(f"  {i}/{len(todo)} {ticker}: {len(rec['earnings'])} earnings, "
                      f"{len(rec['actions'])} analyst rows {rec['errors'] or ''} "
                      f"({time.time() - started:.0f} s)", flush=True)
            time.sleep(PAUSE)
    return cache


def _write(frame: pd.DataFrame, name: str) -> None:
    tmp = table_path(name).with_suffix(".tmp")
    frame.to_parquet(tmp, index=False)
    tmp.replace(table_path(name))


# --------------------------------------------------------------------------- chains

def build_chains(tickers: set[str], profiles: pd.DataFrame) -> dict[str, list[str]]:
    from mgterminal.config import get_config
    from mgterminal.store.db import Store, snapshot_database

    path, _ = snapshot_database(get_config().db_path, Path(tempfile.gettempdir()) / "mgterminal-query")
    store = Store(path, read_only=True)
    try:
        rows = store.relationships(min_confidence=0.3)
        companies = store.companies()
    finally:
        close = getattr(store, "close", None)
        if close:
            close()
    listed = {c["id"]: c for c in companies if c.get("ticker")}
    id_by_ticker = {}
    for c in listed.values():
        id_by_ticker.setdefault(c["ticker"].upper(), c["id"])
    for _, p in profiles.iterrows():  # profiles.company_id takes precedence
        if isinstance(p.get("company_id"), str) and p["company_id"] in listed:
            id_by_ticker[str(p["ticker"]).upper()] = p["company_id"]
    chains = {}
    for t in sorted(tickers):
        cid = id_by_ticker.get(t.upper())
        if not cid:
            continue
        members = [m["ticker"] for m in chain_members(rows, cid, listed)
                   if m["ticker"] in tickers and m["ticker"] != t]
        if members:
            chains[t] = members
    return chains


# --------------------------------------------------------------------------- analysis

def fmt(x, pct=True, digits=2):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "-"
    return f"{x * 100:.{digits}f} %" if pct else f"{x:.{digits}f}"


def md_table(summary: pd.DataFrame) -> str:
    lines = ["| group | h | n | mean | median | hit | t |", "|---|---|---|---|---|---|---|"]
    for _, r in summary.iterrows():
        lines.append(f"| {r['group']} | {r['horizon']} | {r['n']} | {fmt(r['mean'])} | "
                     f"{fmt(r['median'])} | {fmt(r['hit_rate'], digits=0)} | "
                     f"{fmt(r['t_stat'], pct=False, digits=1)} |")
    return "\n".join(lines)


def analyze(cache: dict[str, dict], tickers: list[str]) -> list[str]:
    close = load_table("prices_5y")
    close.index = pd.to_datetime(close.index).normalize()
    days = close.index
    first_day = days[0]
    profiles = load_table("profiles")
    report: list[str] = []

    earnings = earnings_frame({t: cache[t]["earnings"] for t in tickers if t in cache})
    _write(earnings, "earnings")
    actions = actions_frame({
        t: pd.DataFrame(cache[t]["actions"]).set_index("GradeDate")
        for t in tickers if t in cache and cache[t]["actions"]
    })
    _write(actions, "analyst_actions")
    n_err = sum(1 for t in tickers if t in cache and cache[t]["errors"])
    n_no_earn = sum(1 for t in tickers if t in cache and not cache[t]["earnings"])
    report.append(f"Data: {len(earnings)} release rows ({earnings['ticker'].nunique()} tickers, "
                  f"realized {int(earnings['eps_actual'].notna().sum())}), "
                  f"{len(actions)} analyst rows ({actions['ticker'].nunique()} tickers). "
                  f"Fetch errors for {n_err} tickers, no earnings data for {n_no_earn}.")
    bad = earnings["surprise_pct"].abs() > 100
    report.append(f"Yahoo surprise_pct beyond +-100% (dropped as error values): {int(bad.sum())} rows.")

    # ---- signaali 1
    ear = add_reaction_days(earnings, days)
    ear["start"] = [days[days.searchsorted(r) - 1] if pd.notna(r) and days.searchsorted(r) > 0 else pd.NaT
                    for r in ear["reaction_day"]]
    ear["reaction_ar"] = window_returns(close, ear["ticker"], ear["start"])
    chains = build_chains(set(earnings["ticker"]), profiles)
    report.append(f"Chains (focal with at least one S&P 500 member in the data): {len(chains)}; "
                  f"members on average {np.mean([len(v) for v in chains.values()]):.1f}.")
    ev = chain_season_events(ear, chains, days)
    ev = ev[ev["date"] >= first_day].reset_index(drop=True)
    ev["ar_0"] = window_returns(close, ev["ticker"], ev["date"])
    ev = forward_returns(close, ev, horizons=HORIZONS)
    _write(ev, "backtest_chain_events")

    pred = evaluate_chain_prediction(ev)
    pred_react = evaluate_chain_prediction(ev, signal="chain_reaction")
    hz = (0,) + HORIZONS
    overall = summarize(ev, horizons=hz, signed=True)
    pos_only = summarize(ev[ev["direction"] > 0], horizons=hz, signed=False)
    neg_only = summarize(ev[ev["direction"] < 0], horizons=hz, signed=False)
    quint = quintile_summary(ev, "chain_surprise", horizons=hz)
    quint_r = quintile_summary(ev, "chain_reaction", column="chain_reaction", horizons=hz)
    chain_summary = pd.concat([
        label_summary("chain_surprise", overall),
        label_summary("chain_surprise", pos_only).assign(group="chain+ (unsigned)"),
        label_summary("chain_surprise", neg_only).assign(group="chain- (unsigned)"),
        quint, quint_r,
    ], ignore_index=True)
    _write(chain_summary, "backtest_chain")

    report.append("\n## Signal 1: chain earnings season\n")
    report.append(f"Events {len(ev)} ({ev['ticker'].nunique()} focal companies), "
                  f"median members per event {ev['n_members'].median():.0f}. "
                  f"Chain surprise positive {int((ev['direction'] > 0).sum())}, "
                  f"negatiivinen {int((ev['direction'] < 0).sum())}.")
    report.append("\n**(a) Does the chain surprise predict the focal's own EPS surprise?**\n")
    for label, p in (("chain EPS surprise (median)", pred), ("chain price reaction (mean)", pred_react)):
        report.append(f"- {label}: n={p['n']}, hit rate {fmt(p['hit_rate'], digits=1)} "
                      f"vs naive (always the most common) {fmt(p['naive_hit'], digits=1)}; "
                      f"Pearson {fmt(p['pearson'], pct=False)}, Spearman {fmt(p['spearman'], pct=False)}; "
                      f"focal surprise mean when chain+ {fmt(p['mean_target_when_pos'], pct=False)}% "
                      f"(n={p['n_pos']}), when chain- {fmt(p['mean_target_when_neg'], pct=False)}% (n={p['n_neg']}).")
    report.append("\n**(b) Focal excess return** (horizon 0 = reaction window: reaction day + next; "
                  "signed = multiplied by the chain direction)\n")
    report.append(md_table(label_summary("chain_surprise", overall)))
    for h in (0, 21, 63):
        report.append(f"- verdict h={h}: {verdict(overall, h)}")
    for h in (21, 63):
        c = month_clustered_t(ev, f"ar_{h}")
        report.append(f"- month-clustered h={h}: {c['months']} months, mean {fmt(c['mean'])}, "
                      f"t={fmt(c['t_stat'], pct=False, digits=1)}")
    report.append("\nUnsigned, by chain direction:\n")
    report.append(md_table(pd.concat([
        label_summary("x", pos_only).assign(group="chain+"),
        label_summary("x", neg_only).assign(group="chain-")])))
    report.append("\nQuintiles of the chain surprise (Q1 = weakest, unsigned excess return):\n")
    report.append(md_table(quint))
    report.append("\nQuintiles of the chain price reaction:\n")
    report.append(md_table(quint_r))

    # ---- signaali 2
    aev = analyst_events(actions, start=first_day)
    aev = forward_returns(close, aev, horizons=HORIZONS)
    aev["ar_0"] = window_returns(close, aev["ticker"], [days[days.searchsorted(d) - 1]
                                 if 0 < days.searchsorted(d) else pd.NaT for d in aev["date"]], days=1)
    _write(aev, "backtest_analysts_events")
    a_all = summarize(aev, horizons=hz, signed=True)
    a_type = summarize(aev, by="type", horizons=hz, signed=True)
    parts = [label_summary("analysts", a_all), label_summary("analysts", a_type)]
    for kind in ("pt_raise", "pt_lower"):
        sub = aev[aev["type"] == kind]
        if len(sub) >= 5:
            parts.append(quintile_summary(sub, f"{kind}_size", horizons=hz)
                         .assign(group=lambda f, k=kind: k + " " + f["group"]))
    analyst_summary = pd.concat(parts, ignore_index=True)
    _write(analyst_summary, "backtest_analysts")

    report.append("\n## Signal 2: analysts\n")
    report.append(f"Events {len(aev)} (ticker-day-type, same-day firms combined): "
                  + ", ".join(f"{k} {v}" for k, v in aev["type"].value_counts().items()) + ".")
    report.append("Horizon 0 = announcement day (from the previous close to the announcement day close) "
                  "- NOT tradable, for comparison only. Signed by direction.\n")
    report.append(md_table(label_summary("analysts", a_type)))
    for kind in ("upgrade", "downgrade", "pt_raise", "pt_lower"):
        sub = aev[aev["type"] == kind]
        s = summarize(sub, horizons=HORIZONS, signed=True)
        cl = month_clustered_t(sub, "ar_21") if len(sub) else {"t_stat": None, "months": 0}
        cl63 = month_clustered_t(sub, "ar_63") if len(sub) else {"t_stat": None, "months": 0}
        report.append(f"- {kind}: verdict 21 pv: {verdict(s, 21)}; 63 pv: {verdict(s, 63)}; "
                      f"month-clustered t 21 = {fmt(cl['t_stat'], pct=False, digits=1)}, "
                      f"63 = {fmt(cl63['t_stat'], pct=False, digits=1)}")
    report.append(f"- all together: verdict 21 d: {verdict(a_all, 21)}; 63 d: {verdict(a_all, 63)}")
    if len(parts) > 2:
        report.append("\nSize of price target change (quintiles, unsigned):\n")
        report.append(md_table(pd.concat(parts[2:], ignore_index=True)))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-fetch", action="store_true")
    parser.add_argument("--retry-empty", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="only the first N (trial)")
    args = parser.parse_args()

    profiles = load_table("profiles")
    sp = profiles[profiles["in_sp500"].fillna(False).astype(bool)]
    tickers = sorted({str(t) for t in sp["ticker"].dropna()})
    if args.limit:
        tickers = tickers[:args.limit]
    started = time.time()
    cache = _read_cache() if args.no_fetch else fetch_all(tickers, retry_empty=args.retry_empty)
    fetched = time.time() - started
    report = analyze(cache, tickers)
    report.insert(0, f"Run time: fetch {fetched / 60:.1f} min, analysis {(time.time() - started - fetched):.0f} s.")
    text = "\n".join(report)
    out = DERIVED_DIR / "backtest_yahoo_report.txt"
    out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
