"""Stock prices for the candlestick chart.

SEC has no price data, so prices come from Yahoo Finance (yfinance). It is
free and needs no key, but it is an unofficial API: if a fetch fails, the
view leaves the chart out instead of failing.
"""

from __future__ import annotations

import pandas as pd

# Range -> (yfinance period, candle length). Long ranges use weekly candles:
# five years of daily candles are too dense to read.
PERIODS: dict[str, tuple[str, str]] = {
    "3M": ("3mo", "1d"),
    "6M": ("6mo", "1d"),
    "1Y": ("1y", "1d"),
    "5Y": ("5y", "1wk"),
}


def yahoo_symbol(ticker: str) -> str:
    """SEC uses a dot (BRK.B), Yahoo a hyphen (BRK-B)."""
    return ticker.upper().replace(".", "-")


def price_history(ticker: str, period: str = "1Y") -> pd.DataFrame:
    """OHLCV table with columns Open/High/Low/Close/Volume. Empty if nothing was fetched."""
    import yfinance as yf  # slow to import; only when a chart is actually requested

    yf_period, interval = PERIODS[period]
    frame = yf.Ticker(yahoo_symbol(ticker)).history(
        period=yf_period, interval=interval, auto_adjust=True
    )
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    return frame[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])


def quote(ticker: str) -> dict:
    """Latest price, previous close and market cap.

    Market cap comes from Yahoo, not from the SEC share count: multi-class
    companies (GOOGL) report the count per class, and it is missing from SEC's
    companyfacts data entirely.
    """
    import yfinance as yf

    info = yf.Ticker(yahoo_symbol(ticker)).fast_info

    def field(name: str) -> float | None:
        try:
            value = info[name]
        except (KeyError, TypeError, ValueError):
            return None
        return float(value) if value is not None and value == value else None

    return {
        "price": field("lastPrice"),
        "previous_close": field("previousClose"),
        "market_cap": field("marketCap"),
        "shares": field("shares"),
        "currency": getattr(info, "currency", None) or "USD",
    }


def company_news(ticker: str, *, count: int = 10) -> list[dict]:
    """Yahoo news headlines. `Ticker.news` returns nothing, search works.

    Search also returns related stories; keep those whose tickers include the
    company, and all of them if filtering would leave the list empty.
    """
    import yfinance as yf

    symbol = yahoo_symbol(ticker)
    raw = yf.Search(symbol, news_count=count * 2).news or []
    items = [
        {
            "title": n.get("title", ""),
            "publisher": n.get("publisher", ""),
            "url": n.get("link", ""),
            "published": n.get("providerPublishTime"),
            "tickers": n.get("relatedTickers") or [],
        }
        for n in raw
        if n.get("title") and n.get("link")
    ]
    own = [n for n in items if symbol in n["tickers"]]
    return (own or items)[:count]


# --- Dividends, earnings calendar, analysts (DVD / EVTS / ANR) -------------


def _plain(value):
    """numpy/pandas values as plain values, NaN -> None (for caching)."""
    if value is None:
        return None
    try:
        if value != value:  # NaN
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        return value.item()
    return value


def dividends(ticker: str) -> list[dict]:
    """Dividend history: [{date, amount}], oldest to newest."""
    import yfinance as yf

    series = yf.Ticker(yahoo_symbol(ticker)).dividends
    if series is None or series.empty:
        return []
    return [{"date": ts.date().isoformat(), "amount": float(v)} for ts, v in series.items()]


def dividend_summary(history: list[dict], price: float | None, *, today: str | None = None) -> dict:
    """Trailing 12-month dividends, yield and growth over the previous 12 months."""
    from datetime import date, timedelta

    now = date.fromisoformat(today) if today else date.today()
    year_ago, two_years = now - timedelta(days=365), now - timedelta(days=730)
    last = sum(d["amount"] for d in history if date.fromisoformat(d["date"]) > year_ago)
    prev = sum(d["amount"] for d in history
               if two_years < date.fromisoformat(d["date"]) <= year_ago)
    payments = sum(1 for d in history if date.fromisoformat(d["date"]) > year_ago)
    per_year = min(max(payments, 1), 12)
    forward = history[-1]["amount"] * per_year if history and payments else None
    return {
        "ttm": last or None,
        "yield": last / price if last and price else None,
        "growth": last / prev - 1 if last and prev else None,
        "last_date": history[-1]["date"] if history else None,
        "last_amount": history[-1]["amount"] if history else None,
        "payments_ttm": payments,
        # Current dividend annualized: latest payment x payments per year. The 12-month
        # total shows too low a yield and huge growth after a raise
        # (NVDA 2026: $0.01 -> $0.25 per quarter = "+1,200%").
        "forward": forward,
        "forward_yield": forward / price if forward and price else None,
        "last_change": _last_change(history, year_ago),
    }


def _last_change(history: list[dict], since) -> dict | None:
    """Latest change in the dividend rate (raise or cut) after the given date."""
    from datetime import date

    for prev, cur in zip(reversed(history[:-1]), reversed(history[1:])):
        if date.fromisoformat(cur["date"]) <= since:
            return None
        if prev["amount"] > 0 and abs(cur["amount"] / prev["amount"] - 1) > 0.005:
            return {"date": cur["date"], "from": prev["amount"], "to": cur["amount"],
                    "change": cur["amount"] / prev["amount"] - 1}
    return None


def calendar(ticker: str) -> dict:
    """Next earnings release, dividend dates and estimates."""
    import yfinance as yf

    raw = yf.Ticker(yahoo_symbol(ticker)).calendar or {}
    earnings = raw.get("Earnings Date") or []
    first = earnings[0] if isinstance(earnings, list) and earnings else earnings or None
    iso = lambda d: d.isoformat() if hasattr(d, "isoformat") else None  # noqa: E731
    return {
        "earnings_date": iso(first),
        "ex_dividend_date": iso(raw.get("Ex-Dividend Date")),
        "dividend_date": iso(raw.get("Dividend Date")),
        "eps_estimate": _plain(raw.get("Earnings Average")),
        "revenue_estimate": _plain(raw.get("Revenue Average")),
    }


def earnings_history(ticker: str, *, limit: int = 24) -> list[dict]:
    """Earnings releases with time of day: [{when, eps_estimate, eps_actual, surprise}].

    The time decides the reaction day: 16:00 = after the close, so the reaction
    shows only on the next trading day.
    """
    import yfinance as yf

    frame = yf.Ticker(yahoo_symbol(ticker)).get_earnings_dates(limit=limit)
    if frame is None or frame.empty:
        return []
    out = []
    for ts, row in frame.iterrows():
        out.append({
            "when": ts.isoformat(),
            "eps_estimate": _plain(row.get("EPS Estimate")),
            "eps_actual": _plain(row.get("Reported EPS")),
            "surprise_pct": _plain(row.get("Surprise(%)")),
        })
    return sorted(out, key=lambda r: r["when"])


def analyst_view(ticker: str) -> dict:
    """Price targets and rating distribution (latest month)."""
    import yfinance as yf

    t = yf.Ticker(yahoo_symbol(ticker))
    targets = t.analyst_price_targets or {}
    recs = {}
    summary = t.recommendations_summary
    if summary is not None and not summary.empty:
        first = summary.iloc[0]
        recs = {k: int(first.get(k, 0) or 0) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")}
    return {
        "target_mean": _plain(targets.get("mean")),
        "target_median": _plain(targets.get("median")),
        "target_high": _plain(targets.get("high")),
        "target_low": _plain(targets.get("low")),
        "current": _plain(targets.get("current")),
        "recommendations": recs,
    }


def history_batch(tickers: list[str], period: str = "5y", interval: str = "1d") -> pd.DataFrame:
    """Closing prices for many tickers in one request; columns = SEC tickers."""
    import yfinance as yf

    if not tickers:
        return pd.DataFrame()
    symbols = {yahoo_symbol(t): t for t in tickers}
    frame = yf.download(list(symbols), period=period, interval=interval, auto_adjust=True,
                        progress=False, group_by="column", threads=True)
    if frame is None or frame.empty:
        return pd.DataFrame()
    close = frame["Close"] if isinstance(frame.columns, pd.MultiIndex) else frame[["Close"]]
    if not isinstance(frame.columns, pd.MultiIndex):
        close.columns = list(symbols)[:1]
    close = close.rename(columns=symbols)
    close.index = pd.to_datetime(close.index).tz_localize(None) if close.index.tz is not None else close.index
    return close.dropna(how="all")


RECENT_CLOSES = "closes_recent"   # data/derived/closes_recent.parquet
RECENT_MAX_AGE_HOURS = 12.0


def recent_closes(tickers: list[str], *, max_age_hours: float = RECENT_MAX_AGE_HOURS,
                  force: bool = False) -> tuple[pd.DataFrame, float]:
    """Five days of closing prices for everyone, via the disk cache.

    The market view needs prices for ~950 companies; a Yahoo batch request takes
    30-60 s. The result is saved to disk, so the next open (also after a
    restart) is instant. Returns (prices, save time in epoch seconds).
    """
    import time

    from mgterminal.fetch.derived import DERIVED_DIR, table_path

    path = table_path(RECENT_CLOSES)
    if not force and path.exists() and time.time() - path.stat().st_mtime < max_age_hours * 3600:
        cached = pd.read_parquet(path)
        if set(tickers) <= set(cached.columns) | _missing_ok(path):
            return cached, path.stat().st_mtime
    close = history_batch(tickers, period="5d")
    if close.empty:
        if path.exists():  # Yahoo did not answer: old data is better than nothing
            return pd.read_parquet(path), path.stat().st_mtime
        return close, 0.0
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    close.to_parquet(tmp)
    tmp.replace(path)
    # Tickers Yahoo returned no price for: do not fetch again because of them.
    path.with_suffix(".missing").write_text(" ".join(sorted(set(tickers) - set(close.columns))),
                                            encoding="utf-8")
    return close, path.stat().st_mtime


def _missing_ok(path) -> set[str]:
    missing = path.with_suffix(".missing")
    return set(missing.read_text(encoding="utf-8").split()) if missing.exists() else set()


def daily_history(ticker: str, period: str = "5y") -> pd.DataFrame:
    """Daily prices over a long period for indicators and P/E history."""
    import yfinance as yf

    frame = yf.Ticker(yahoo_symbol(ticker)).history(period=period, interval="1d", auto_adjust=True)
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    return frame[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
