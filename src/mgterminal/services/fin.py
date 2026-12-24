"""Calculations for the company figure views (phase 1, group A).

FA, RV, COMP, EARN, INSD, HDS, CMP and DCF. The functions return raw values
(numbers, ISO dates); formatting happens in the UI.

External fetches are wrapped here in ttl_cache wrappers. Tests replace the
module names (price_history, daily_history, history_batch,
quarterly_financials, company_segments, insider_trades) with canned responses.
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

import pandas as pd

from mgterminal.analyze.chain import supplier_index
from mgterminal.analyze.market_stats import (
    MARKET,
    correlation_matrix,
    event_study,
    lead_lag,
    spillover,
)
from mgterminal.analyze.valuation import (
    MIN_PEER_GROUP,
    counterparties,
    peer_median,
    peer_rows,
    valuation,
)
from mgterminal.fetch.derived import load_table, rows_for
from mgterminal.fetch.financials import quarterly_financials
from mgterminal.fetch.insiders import OPEN_MARKET, insider_summary, insider_trades
from mgterminal.fetch.prices import PERIODS, daily_history, history_batch, price_history
from mgterminal.fetch.profile import same_industry
from mgterminal.fetch.segments import company_segments
from mgterminal.services import data as svc
from mgterminal.services.cache import ttl_cache
from mgterminal.ui.finance import (
    LEVERAGE_ROWS,
    PAYOUT_ROWS,
    TABLE_ROWS,
    normalize,
    pe_history,
    period_return,
)

HOUR = 3600
PEER_LIMIT = 12  # at most this many peer companies
COMP_GROUPS = {"competitor": "Competitors", "supplier": "Suppliers", "customer": "Customers"}
EARN_LABELS = {"supplier": "supplier", "customer": "customer", "competitor": "competitor"}
SEGMENT_AXES = {"segment": ("Business segments", "#6aa8ff"),
                "product": ("Products and services", "#2ebd85"),
                "geography": ("Geography", "#bc8cff")}
FORMATS = {"money": "money", "pct": "pct", "mult": "multiple"}

Fetch = Callable[..., Any]  # Errors().fetch


# --- External fetches (cached) ------------------------------------------------

@ttl_cache(HOUR)
def load_prices(ticker: str, period: str) -> pd.DataFrame:
    return price_history(ticker, period)


@ttl_cache(HOUR)
def load_daily(ticker: str) -> pd.DataFrame:
    return daily_history(ticker, "5y")


@ttl_cache(HOUR)
def load_history_batch(tickers: tuple[str, ...], period: str = "5y") -> pd.DataFrame:
    return history_batch(list(tickers), period=period)


@ttl_cache(6 * HOUR)
def load_quarterly_long(cik: int) -> list[dict]:
    """Long quarterly series for P/E history: prebuilt data first, otherwise SEC (28 quarters)."""
    return rows_for("quarterly_long", cik) or quarterly_financials(cik, quarters=28)


@ttl_cache(24 * HOUR)
def load_segments(filing_url: str) -> dict:
    return company_segments(filing_url)


@ttl_cache(6 * HOUR)
def load_insiders(cik: int) -> list[dict]:
    return insider_trades(cik, limit=60)


@ttl_cache(600)
def load_supplier_index(store: Any) -> dict:
    return supplier_index(store.relationships(min_confidence=0.3))


def sic_of(cik: int) -> str:
    """SIC code from the prebuilt profiles; from SEC if missing."""
    profiles = load_table("profiles")
    if not profiles.empty and "sic" in profiles:
        hit = profiles.loc[profiles["cik"] == int(cik), "sic"]
        if not hit.empty and hit.iloc[0] == hit.iloc[0] and hit.iloc[0] is not None:
            return str(hit.iloc[0])
    return svc.load_profile(cik).get("sic", "") or ""


# --- Apufunktiot -------------------------------------------------------------

def num(value: Any) -> float | None:
    """numpy/pandas value made JSON-safe; NaN and inf -> None."""
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def iso(value: Any) -> str:
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    return str(value)[:10]


def series_points(series: pd.Series) -> list[list[Any]]:
    """[[ISO date, value], ...] for a chart; missing values dropped."""
    return [[iso(i), num(v)] for i, v in series.items() if num(v) is not None]


def statement(rows: list[dict], spec: tuple[tuple[str, str, str], ...], columns: list[str],
              extra: dict | None = None) -> dict | None:
    """ui/finance.financials_table as raw values: a row is dropped if it has no values.

    extra: an extra column (TTM) for every row from the same key.
    """
    if not rows:
        return None
    out = []
    for key, label, kind in spec:
        values = [num(r.get(key)) for r in rows]
        if extra is not None:
            values.append(num(extra.get(key)))
        if all(v is None for v in values):
            continue
        out.append({"key": key, "label": label.strip(), "indent": label.startswith("  "),
                    "format": FORMATS[kind], "values": values})
    return {"columns": columns, "rows": out} if out else None


def company_valuation(company: dict, fetch: Fetch) -> tuple[list, dict, dict]:
    """(annual figures, TTM, valuation): valuation(fin, quote, ttm)."""
    cik = int(company["cik"]) if company.get("cik") else None

    def sec() -> tuple[list, dict]:
        if not cik:
            return [], {}
        fin = fetch(svc.load_financials, cik, what="Financials", default=[]) or []
        ttm = fetch(svc.load_ttm, cik, what="TTM", default={}) or {}
        return fin, ttm

    with ThreadPoolExecutor(max_workers=2) as pool:
        sec_job = pool.submit(sec)
        quote_job = pool.submit(fetch, svc.load_quote, company["ticker"], what="Quote", default=None)
        fin, ttm = sec_job.result()
        quote = quote_job.result()
    return fin, ttm, valuation(fin, quote, ttm)


def relationships(store: Any) -> list[dict]:
    return store.relationships(min_confidence=0.3)


def listed_by_id(store: Any) -> dict[str, dict]:
    return {c["id"]: c for c in store.listed()}


# --- FA: financials ---------------------------------------------------------------

def fa(company: dict, fetch: Fetch) -> dict:
    fin, ttm, val = company_valuation(company, fetch)
    cik = int(company["cik"]) if company.get("cik") else None
    quarters = (fetch(svc.load_quarterly, cik, what="Quarters", default=[]) or []) if cik else []
    years = [f"FY{r['fiscal_year']}" for r in fin]
    q_columns = [str(r["period_end"])[:7] for r in quarters]
    with_ttm = bool(ttm) and ttm.get("basis") == "TTM"
    if with_ttm and quarters:
        q_columns.append("TTM")
    q_keys = ("revenue", "gross_margin", "operating_income", "operating_margin", "net_income",
              "net_margin", "operating_cash_flow", "free_cash_flow")
    q_spec = tuple(s for s in TABLE_ROWS if s[0] in q_keys)
    latest = fin[-1] if fin else {}
    shareholder_yield = None
    if latest.get("shareholder_cash") is not None and val.get("market_cap"):
        shareholder_yield = latest["shareholder_cash"] / val["market_cap"]
    chart_keys = ("revenue", "operating_income", "free_cash_flow", "net_debt", "ebitda",
                  "dividends_paid", "buybacks")
    return {
        "annual": statement(fin, TABLE_ROWS, years),
        "quarterly": statement(quarters, q_spec, q_columns, ttm if with_ttm else None),
        "leverage": statement(fin, LEVERAGE_ROWS, years),
        "payouts": statement(fin, PAYOUT_ROWS, years),
        "years": [{"label": f"FY{r['fiscal_year']}", **{k: num(r.get(k)) for k in chart_keys}}
                  for r in fin],
        "shareholder_yield": num(shareholder_yield),
    }


def latest_filing_url(store: Any, ticker: str) -> str | None:
    """URL of the latest 10-K from the database.

    LockedStore offers no general query, so the query runs under its lock.
    """
    sql = ("SELECT url FROM filings WHERE ticker = ? AND url IS NOT NULL "
           "ORDER BY fiscal_year DESC LIMIT 1")
    inner = getattr(store, "_store", store)
    lock = getattr(store, "_lock", None)
    if lock is None:
        rows = inner._rows(sql, [ticker])
    else:
        with lock:
            rows = inner._rows(sql, [ticker])
    return rows[0]["url"] if rows else None


def segments(company: dict, store: Any, fetch: Fetch) -> dict:
    url = latest_filing_url(store, company["ticker"])
    if not url:
        return {"axes": [], "fiscal_end": None, "message": "No 10-K for this company in the database."}
    data = fetch(load_segments, url, what="Segments", default={}) or {}
    if not data.get("fiscal_end"):
        return {"axes": [], "fiscal_end": None, "message": "No segment figures found in the filing."}
    total = num(data.get("total_revenue"))
    axes = []
    for axis, (title, color) in SEGMENT_AXES.items():
        items = data.get(axis) or []
        if not items:
            continue
        covered = sum(r["revenue"] for r in items)
        axes.append({
            "axis": axis, "title": title, "color": color,
            "coverage": covered / total if total else None,
            "items": [{"label": r["label"], "revenue": num(r["revenue"]), "previous": num(r.get("previous")),
                       "share": num(r.get("share")), "growth": num(r.get("growth")),
                       "operating_income": num(r.get("operating_income")) or None}
                      for r in items],
        })
    return {"axes": axes, "fiscal_end": data["fiscal_end"], "total_revenue": total,
            "message": None if axes else "No segment figures found in the filing."}


def pe(company: dict, fetch: Fetch) -> dict:
    empty = {"series": [], "now": None, "mean": None, "std": None, "z": None}
    if not company.get("cik"):
        return {**empty, "message": "The company has no CIK number."}
    cik = int(company["cik"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        val_job = pool.submit(company_valuation, company, fetch)
        daily_job = pool.submit(fetch, load_daily, company["ticker"], what="Daily prices",
                                default=pd.DataFrame())
        _, _, val = val_job.result()
        # SEC fetch only after the financials: one SEC job at a time.
        quarters = fetch(load_quarterly_long, cik, what="Quarters", default=[]) or []
        daily = daily_job.result()
    market_cap, price = val.get("market_cap"), val.get("price")
    if not market_cap or not price:
        return {**empty, "message": "No market cap, so P/E history cannot be calculated."}
    if not quarters or daily is None or daily.empty:
        return {**empty, "message": "The data needed for P/E history could not be fetched."}
    quarters = [{**q, "period_end": iso(q["period_end"])} for q in quarters]
    series = pe_history(daily["Close"], quarters, market_cap / price)
    if len(series) < 60:
        return {**empty, "message": "Too short a profitable period for P/E history."}
    mean, std = float(series.mean()), float(series.std())
    last_price = pd.Timestamp(daily.index[-1]).tz_localize(None) if getattr(daily.index[-1], "tzinfo", None)         else pd.Timestamp(daily.index[-1])
    if (last_price - series.index[-1]).days > 7:
        # The series ends when trailing earnings turned negative: the last value is not "now".
        return {"series": series_points(series), "now": None, "mean": mean, "std": num(std), "z": None,
                "message": "Trailing 12-month earnings are negative, so there is no P/E. The curve shows profitable periods."}
    now = float(series.iloc[-1])
    return {"series": series_points(series), "now": now, "mean": mean, "std": num(std),
            "z": (now - mean) / std if std else None, "message": None}


def payouts(company: dict, fetch: Fetch) -> dict:
    """Dividends by year (ui/finance.dividend_figure) and earnings releases (earnings_table)."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        div_job = pool.submit(fetch, svc.load_dividends, company["ticker"], what="Dividends", default=[])
        earn_job = pool.submit(fetch, svc.load_earnings_history, company["ticker"],
                               what="Earnings releases", default=[])
        history, earnings = div_job.result() or [], earn_job.result() or []
    by_year: dict[int, float] = {}
    for d in history:
        year = int(d["date"][:4])
        by_year[year] = by_year.get(year, 0.0) + d["amount"]
    done = [h for h in earnings if h.get("eps_actual") is not None][-8:]
    return {
        "dividends": [{"year": y, "amount": by_year[y]} for y in sorted(by_year)[-6:]],
        "last_dividend": ({"amount": history[-1]["amount"], "date": history[-1]["date"]}
                          if history else None),
        "earnings": [{"date": h["when"][:10], "eps_estimate": num(h.get("eps_estimate")),
                      "eps_actual": num(h["eps_actual"]), "surprise_pct": num(h.get("surprise_pct"))}
                     for h in reversed(done)],
    }


# --- RV: relative valuation ---------------------------------------------------------

def _prefetch_quotes(tickers: list[str]) -> None:
    def one(ticker: str) -> None:
        try:
            svc.load_quote(ticker)
        except Exception:  # noqa: BLE001 - the loop fetches again and handles the error
            pass

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, tickers))


def _peer_valuation(peer: dict) -> tuple[dict, str, bool]:
    """(valuation, SIC, has SEC figures). 20-F filers have no figures."""
    if not peer.get("cik"):
        return valuation([], svc.load_quote(peer["ticker"])), "", False
    cik = int(peer["cik"])
    fin = svc.load_financials(cik)
    return valuation(fin, svc.load_quote(peer["ticker"]), svc.load_ttm(cik)), sic_of(cik), bool(fin)


VAL_KEYS = ("market_cap", "pe", "ev_sales", "fcf_yield", "revenue_growth", "gross_margin",
            "operating_margin", "net_margin")


def _val_row(kind: str, ticker: str, name: str, mentions: int | None, val: dict) -> dict:
    return {"kind": kind, "ticker": ticker, "name": name, "mentions": mentions,
            **{k: num(val.get(k)) for k in VAL_KEYS}}


def rv(company: dict, store: Any, fetch: Fetch, *, min_mentions: int = 1,
       same_sic_only: bool = True) -> dict:
    peers = counterparties(peer_rows(relationships(store)), company["id"], "competitor",
                           listed=listed_by_id(store))
    if not peers:
        return {"rows": [], "max_mentions": 0, "note": None,
                "message": "The network has no reliable listed competitors for this "
                           "company. The peer group accepts only competitors with "
                           "confidence of at least 0.9 that do not come from the "
                           "notes to the financial statements."}
    most = max(p["mentions"] for p in peers)
    peers = [p for p in peers if p["mentions"] >= max(1, min_mentions)]
    _, _, val = company_valuation(company, fetch)
    own_sic = sic_of(int(company["cik"])) if company.get("cik") else ""
    _prefetch_quotes([p["ticker"] for p in peers])
    fetched = []
    for peer in peers:  # SEC fetches one at a time: EDGAR rate limit
        try:
            peer_val, sic, has_sec = _peer_valuation(peer)
        except Exception:  # noqa: BLE001 - one missing company does not break the table
            peer_val, sic, has_sec = valuation([], None), "", False
        fetched.append({"peer": peer, "val": peer_val, "sic": sic, "has_sec": has_sec})

    no_sec = [r["peer"]["ticker"] for r in fetched if not r["has_sec"]]
    usable = [r for r in fetched if r["has_sec"]]
    same = [r for r in usable if same_industry(own_sic, r["sic"])]
    expanded = False
    if same_sic_only and len(same) >= MIN_PEER_GROUP:
        other_industry = [r["peer"]["ticker"] for r in usable if r not in same]
        group = same
    else:
        other_industry = []
        group = usable
        expanded = same_sic_only and bool(own_sic)
    group = group[:PEER_LIMIT]

    rows = [_val_row("self", company["ticker"], company["name"], None, val)]
    if len(group) >= MIN_PEER_GROUP:
        median = peer_median([r["val"] for r in group])
        rows.append(_val_row("median", "Median", f"{len(group)} peers", None, median))
    rows += [_val_row("peer", r["peer"]["ticker"], r["peer"]["name"], r["peer"]["mentions"], r["val"])
             for r in group]

    small = (f" Fewer than {MIN_PEER_GROUP} companies in the group, so no median is shown."
             if len(group) < MIN_PEER_GROUP else "")
    if expanded:
        small += (f" Fewer than {MIN_PEER_GROUP} companies found in the same industry, so "
                  "the group was widened to all industries.")
    if other_industry:
        small += f" Different industry, excluded: {', '.join(other_industry)}."
    if no_sec:
        small += f" No SEC annual figures (e.g. 20-F), excluded: {', '.join(no_sec)}."
    note = ("Peer group = listed competitors in the network (confidence at least 0.9, "
            f"not from the notes to the financial statements), most mentioned first, at most {PEER_LIMIT}. "
            "Multiples from trailing 12-month figures (TTM), growth and margins from the fiscal year; "
            "P/E is empty for loss-making companies. EV/sales and gross margin do not apply "
            f"to banks. Market cap from Yahoo Finance, the rest from SEC XBRL.{small}")
    return {"rows": rows, "max_mentions": most, "expanded": expanded,
            "other_industry": other_industry, "no_sec": no_sec, "note": note, "message": None}


# --- COMP: price comparison and correlations --------------------------------------

def comp(company: dict, store: Any, fetch: Fetch, *, group: str = "competitor",
         period: str = "1 v", tickers: list[str] | None = None) -> dict:
    if group not in COMP_GROUPS:
        group = "competitor"
    if period not in PERIODS:
        period = "1 v"
    candidates = counterparties(peer_rows(relationships(store)), company["id"], group,
                                listed=listed_by_id(store))
    base = {"group": group, "period": period,
            "candidates": [{"ticker": p["ticker"], "name": p["name"], "mentions": p["mentions"]}
                           for p in candidates],
            "chosen": [], "series": [], "returns": [], "correlation": None, "lead_lag": [],
            "message": None}
    if not candidates:
        return {**base, "message": f"No listed {COMP_GROUPS[group].lower()} in the network."}
    options = [p["ticker"] for p in candidates]
    chosen = [t for t in (tickers if tickers is not None else options[:5]) if t in options]
    wanted = [company["ticker"], *chosen]

    def prices(ticker: str) -> pd.DataFrame | None:
        return fetch(load_prices, ticker, period, what=ticker)

    def batch() -> pd.DataFrame:
        return fetch(load_history_batch, tuple(sorted({*wanted, MARKET})), PERIODS[period][0],
                     what="Prices", default=pd.DataFrame())

    with ThreadPoolExecutor(max_workers=5) as pool:
        close_job = pool.submit(batch) if len(wanted) >= 2 else None
        frames = list(pool.map(prices, wanted))
        close = close_job.result() if close_job else None
    series = {t: f["Close"] for t, f in zip(wanted, frames) if f is not None and not f.empty}
    message = None if company["ticker"] in series else "No price for the selected company."
    returns = sorted(((t, period_return(s)) for t, s in series.items()),
                     key=lambda x: -(x[1] if x[1] is not None else -9))
    out = {**base, "chosen": chosen, "message": message,
           "series": [{"ticker": t, "points": series_points(normalize(s))} for t, s in series.items()],
           "returns": [{"ticker": t, "return": num(r)} for t, r in returns]}
    if len(series) >= 2:
        if close is None or close.empty or MARKET not in close:
            out["correlation_message"] = "No prices available."
        else:
            close = close[[c for c in close.columns if c in series or c == MARKET]]
            matrix = correlation_matrix(close)
            out["correlation"] = {"labels": [str(c) for c in matrix.columns],
                                  "matrix": [[num(v) for v in row] for row in matrix.values]}
            out["lead_lag"] = [{"ticker": r["ticker"], "same_day": num(r["same_day"]),
                                "leads": num(r["leads"]), "lags": num(r["lags"])}
                               for r in lead_lag(close, company["ticker"])]
    return out


# --- EARN: earnings impact -------------------------------------------------------

def chain_of(rows: list[dict], company_id: str, listed: dict[str, dict]) -> dict[str, str]:
    """Listed counterparties -> relationship name."""
    out: dict[str, str] = {}
    for kind, label in EARN_LABELS.items():
        source_rows = peer_rows(rows) if kind == "competitor" else rows
        for p in counterparties(source_rows, company_id, kind, listed=listed):
            out.setdefault(p["ticker"], label)
    return out


def earn(company: dict, store: Any, fetch: Fetch) -> dict:
    base = {"stats": [], "events": [], "n_events": 0, "message": None}
    chain = chain_of(relationships(store), company["id"], listed_by_id(store))
    if not chain:
        return {**base, "message": "No listed counterparties in the network."}
    tickers = tuple(sorted({company["ticker"], *chain, MARKET}))
    with ThreadPoolExecutor(max_workers=2) as pool:
        hist_job = pool.submit(fetch, svc.load_earnings_history, company["ticker"],
                               what="Earnings releases", default=[])
        close_job = pool.submit(fetch, load_history_batch, tickers, what="Prices",
                                default=pd.DataFrame())
        history, close = hist_job.result() or [], close_job.result()
    events = [h["when"] for h in history if h.get("eps_actual") is not None]
    if len(events) < 4:
        return {**base, "message": "Too few earnings releases for analysis (fewer than 4)."}
    if close is None or close.empty or company["ticker"] not in close or MARKET not in close:
        return {**base, "message": "No prices available."}
    cars = event_study(close, company["ticker"], events)
    stats = spillover(cars, company["ticker"], [t for t in chain if t in close])
    if not stats:
        return {**base, "message": "Too few overlapping observations."}
    surprise = {h["when"][:10]: h.get("surprise_pct") for h in history}
    own = cars[company["ticker"]]
    return {
        "stats": [{"ticker": s["ticker"], "relation": chain.get(s["ticker"], ""), "beta": num(s["beta"]),
                   "corr": num(s["corr"]), "same_sign": num(s["same_sign"]),
                   "mean_abs": num(s["mean_abs"]), "n": s["n"]} for s in stats],
        "events": [{"date": str(idx), "surprise_pct": num(surprise.get(idx)), "car": num(v)}
                   for idx, v in own.items()][::-1],
        "n_events": len(cars),
        "message": None,
    }


# --- INSD: insider trades ---------------------------------------------------------

def insd(company: dict, fetch: Fetch) -> dict:
    base = {"summary": None, "monthly": [], "trades": [], "oldest": None}
    if not company.get("cik"):
        return {**base, "message": "The company has no CIK number."}
    trades = fetch(load_insiders, int(company["cik"]), what="Insider trades", default=[]) or []
    if not trades:
        return {**base, "message": "No Form 4 filings found."}
    summary = insider_summary(trades)
    buys: dict[str, float] = {}
    sells: dict[str, float] = {}
    for t in trades:  # ui/finance.insider_figure
        if t.get("code") not in ("P", "S") or not t.get("value") or not t.get("date"):
            continue
        target = buys if t["code"] == "P" else sells
        month = t["date"][:7]
        target[month] = target.get(month, 0.0) + t["value"]
    months = sorted(set(buys) | set(sells))
    return {
        "summary": {k: (num(v) if k in ("bought", "sold", "net", "discretionary_sold") else v)
                    for k, v in summary.items()},
        "oldest": min((t["date"] for t in trades if t["date"]), default=None),
        "monthly": [{"month": m, "buys": buys.get(m, 0.0), "sells": sells.get(m, 0.0)} for m in months],
        "trades": [{"date": t["date"], "owner": t["owner"], "role": t["role"], "code": t["code"],
                    "label": t["label"], "shares": num(t["shares"]) or None,
                    "price": num(t["price"]) or None, "value": num(t["value"]) or None,
                    "plan_10b5_1": bool(t["plan_10b5_1"]), "shares_after": num(t["shares_after"]) or None,
                    "open_market": t["code"] in OPEN_MARKET, "url": t.get("url") or None}
                   for t in trades],
        "message": None,
    }


# --- HDS: holders (13F) ---------------------------------------------------------------

def hds(company: dict, fetch: Fetch) -> dict:
    base = {"summary": None, "rows": [], "period": None}
    holders = load_table("holders")
    if holders.empty:
        return {**base, "message": "13F holdings have not been built. Run: python scripts/build_holders.py"}
    own = holders[holders["ticker"] == company["ticker"]].sort_values("rank")
    if own.empty:
        return {**base, "message": "Company not found in the 13F data (name matching failed "
                                   "or the company has no institutional holders)."}
    _, _, val = company_valuation(company, fetch)
    first = own.iloc[0]
    # Share count from market cap / price: the SEC cover page figure is wrong for some companies.
    shares_out = (val["market_cap"] / val["price"]) if val.get("market_cap") and val.get("price") else None
    total = float(first["total_value"])
    return {
        "summary": {"holders": int(first["holders"]), "total_value": total,
                    "share_of_cap": total / val["market_cap"] if val.get("market_cap") else None},
        "period": iso(first["period"]),
        "rows": [{"rank": int(r["rank"]), "manager": r["manager"], "value": num(r["value"]),
                  "shares": num(r["shares"]),
                  "share_of_shares": num(r["shares"] / shares_out) if shares_out else None,
                  "share_of_institutions": num(r["value"] / r["total_value"])}
                 for _, r in own.iterrows()],
        "message": None,
    }


# --- CMP: comparing two companies ---------------------------------------------------

CMP_SPEC = (("Market cap", "market_cap", "money"), ("P/E", "pe", "multiple"),
            ("EV/sales", "ev_sales", "multiple"), ("FCF yield", "fcf_yield", "pct"),
            ("Growth", "revenue_growth", "pct"), ("Gross margin", "gross_margin", "pct"),
            ("Operating margin", "operating_margin", "pct"), ("Net margin", "net_margin", "pct"))


def default_other(company: dict, store: Any) -> str | None:
    """Default comparison: the most mentioned competitor, otherwise the first alphabetically."""
    peers = counterparties(peer_rows(relationships(store)), company["id"], "competitor",
                           listed=listed_by_id(store))
    if peers:
        return peers[0]["ticker"]
    options = sorted(c["ticker"] for c in store.listed() if c["ticker"] != company["ticker"])
    return options[0] if options else None


def cmp(company: dict, other: dict, store: Any, fetch: Fetch) -> dict:
    pair = [company, other]

    def one(c: dict) -> tuple[list, dict, dict]:
        return company_valuation(c, fetch)

    def prices(c: dict) -> pd.DataFrame | None:
        return fetch(load_prices, c["ticker"], "1 v", what=c["ticker"])

    def reaction() -> dict | None:
        history = fetch(svc.load_earnings_history, company["ticker"], what="Earnings releases",
                        default=[]) or []
        events = [h["when"] for h in history if h.get("eps_actual") is not None]
        close = fetch(load_history_batch, tuple(sorted({company["ticker"], other["ticker"], MARKET})),
                      what="Prices", default=pd.DataFrame())
        if len(events) < 4 or close is None or close.empty or MARKET not in close:
            return None
        stats = spillover(event_study(close, company["ticker"], events), company["ticker"],
                          [other["ticker"]])
        if not stats:
            return None
        s = stats[0]
        return {"beta": num(s["beta"]), "corr": num(s["corr"]), "n": s["n"]}

    with ThreadPoolExecutor(max_workers=4) as pool:
        # Both companies' SEC figures in the same job, one after the other (rate limit).
        vals_job = pool.submit(lambda: [one(c) for c in pair])
        price_jobs = [pool.submit(prices, c) for c in pair]
        reaction_job = pool.submit(reaction)
        vals = vals_job.result()
        frames = [j.result() for j in price_jobs]
        beta = reaction_job.result()

    index = load_supplier_index(store)
    names = {c["id"]: c for c in store.companies()}
    shared = sorted(set(index.get(company["id"], {})) & set(index.get(other["id"], {})))

    def label(cid: str) -> dict:
        info = names.get(cid, {})
        return {"id": cid, "ticker": info.get("ticker"), "name": info.get("name", cid)}

    return {
        "tickers": [company["ticker"], other["ticker"]],
        "names": [company["name"], other["name"]],
        "metrics": [{"label": lbl, "key": key, "format": fmt,
                     "values": [num(v[2].get(key)) for v in vals]} for lbl, key, fmt in CMP_SPEC],
        "margins": [{"ticker": c["ticker"],
                     "points": [[f"FY{r['fiscal_year']}", num(r.get("operating_margin"))] for r in v[0]]}
                    for c, v in zip(pair, vals)],
        "prices": [{"ticker": c["ticker"], "points": series_points(normalize(f["Close"]))}
                   for c, f in zip(pair, frames) if f is not None and not f.empty],
        "shared_suppliers": [label(s) for s in shared],
        "reaction": beta,
    }


# --- DCF -------------------------------------------------------------------------

def dcf_inputs(company: dict, fetch: Fetch) -> dict:
    """Calculator inputs; the calculation itself runs in the UI (same formula as
    ui/finance.dcf_value, tested with the same numbers)."""
    _, ttm, val = company_valuation(company, fetch)
    fcf = (ttm or {}).get("free_cash_flow")
    price, market_cap = val.get("price"), val.get("market_cap")
    if not fcf or fcf <= 0 or not price or not market_cap:
        return {"fcf": num(fcf), "price": num(price), "market_cap": num(market_cap), "shares": None,
                "net_debt": None, "net_debt_missing": False,
                "message": "DCF needs positive free cash flow (12 months) and a market cap."}
    net_debt = (ttm or {}).get("net_debt")
    return {"fcf": num(fcf), "price": num(price), "market_cap": num(market_cap),
            "shares": market_cap / price, "net_debt": num(net_debt) if net_debt is not None else 0.0,
            "net_debt_missing": net_debt is None, "message": None}
