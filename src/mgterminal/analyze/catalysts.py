"""Catalyst calendar: upcoming events for a company and its supply chain.

An event is a dict:

    {date (ISO), ticker, type, label, detail, source,
     certainty: "confirmed" | "estimate"}

Extra fields (relation, url, days) are optional.

The pure parsers and calculations (parse_*, filing_deadlines, market_events,
chain_catalysts, calendar_for) fetch nothing. Only company_catalysts fetches:
SEC submissions (1), the IPO prospectus if needed (1), the proxy statement (1)
and Yahoo's calendar (1).
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta
from typing import Any, Iterable

import pandas as pd

CONFIRMED = "confirmed"
ESTIMATE = "estimate"

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_RE = (r"(?:January|February|March|April|May|June|July|August|September|October|"
             r"November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?")
DATE_RE = rf"({_MONTH_RE})\s+(\d{{1,2}}),?\s+(\d{{4}})"

# Filing deadlines in days after period end: (10-K, 10-Q).
DEADLINES = {
    "large accelerated": (60, 40),
    "accelerated": (75, 40),
    "other": (90, 45),
}

# How far back to look for an IPO prospectus.
IPO_LOOKBACK_DAYS = 500
# A proxy statement is fetched only if filed within this window: the meeting is
# typically 4-8 weeks after the notice, an older notice is about a past meeting.
PROXY_LOOKBACK_DAYS = 120


# --------------------------------------------------------------- helpers

def _as_date(value: Any) -> date:
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _parse_date_match(month: str, day: str, year: str) -> date | None:
    num = MONTHS.get(month.lower().rstrip("."))
    if not num:
        return None
    try:
        return date(int(year), num, int(day))
    except ValueError:
        return None


def _norm(text: str) -> str:
    """Normalize whitespace, quotes and hyphenated "lock- up" words."""
    text = (text.replace("’", "'").replace("“", '"').replace("”", '"')
            .replace(" ", " ").replace("\xa0", " ")
            .replace("–", "-").replace("—", "-").replace("�", '"'))
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"(?i)lock-\s+up", "lock-up", text)


def _event(day: date, ticker: str, kind: str, label: str, detail: str, source: str,
           certainty: str, **extra: Any) -> dict[str, Any]:
    out = {"date": day.isoformat(), "ticker": ticker, "type": kind, "label": label,
           "detail": detail, "source": source, "certainty": certainty}
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def _in_window(day: date, today: date, horizon_days: int) -> bool:
    return today <= day <= today + timedelta(days=horizon_days)


def _sorted(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    order = {"earnings": 0, "chain_earnings": 1}
    return sorted(events, key=lambda e: (e["date"], order.get(e["type"], 5), e["ticker"],
                                         e["type"]))


# -------------------------------------------------------------- holidays

def _easter(year: int) -> date:
    """Gregorian Easter (anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    return date(year, month, (h + m - 7 * n + 114) % 31 + 1)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """The n-th weekday of the month (0=Mon); n=-1 is the last."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def us_federal_holidays(year: int) -> set[date]:
    """Federal holidays (SEC closed), moved to observed weekdays."""
    days = {
        _observed(date(year, 1, 1)),
        _nth_weekday(year, 1, 0, 3),     # Martin Luther King
        _nth_weekday(year, 2, 0, 3),     # Presidents Day
        _nth_weekday(year, 5, 0, -1),    # Memorial Day
        _observed(date(year, 6, 19)),    # Juneteenth
        _observed(date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),     # Labor Day
        _nth_weekday(year, 10, 0, 2),    # Columbus Day
        _observed(date(year, 11, 11)),   # Veterans Day
        _nth_weekday(year, 11, 3, 4),    # Thanksgiving
        _observed(date(year, 12, 25)),
    }
    # Next year's New Year's Day can be observed on this year's Dec 31.
    days.add(_observed(date(year + 1, 1, 1)))
    return days


def nyse_holidays(year: int) -> set[date]:
    """NYSE holidays: federal holidays without Columbus/Veterans + Good Friday."""
    days = us_federal_holidays(year) - {_nth_weekday(year, 10, 0, 2),
                                        _observed(date(year, 11, 11))}
    days.add(_easter(year) - timedelta(days=2))
    # NYSE does not move a Saturday New Year's Day to Friday.
    days.discard(date(year, 12, 31))
    return days


def _is_business_day(day: date, holidays_fn=us_federal_holidays) -> bool:
    return day.weekday() < 5 and day not in holidays_fn(day.year)


def next_business_day(day: date) -> date:
    """An SEC deadline moves from a weekend or holiday to the next business day."""
    while not _is_business_day(day):
        day += timedelta(days=1)
    return day


def add_trading_days(day: date, n: int) -> date:
    """The n-th NYSE trading day after `day`."""
    while n > 0:
        day += timedelta(days=1)
        if _is_business_day(day, nyse_holidays):
            n -= 1
    return day


# ---------------------------------------------------------------- lock-up

_WORD_NUM = r"(?:[a-z][a-z\- ]{0,40}\()?(\d{2,3})\)?"


def parse_lockup_days(text: str) -> int | None:
    """The IPO's main lock-up period in days, from the prospectus text.

    Recognizes "180-day lock-up", "a period of 180 days after the date of this
    prospectus" and "one hundred eighty (180) days ...". Overallotment options
    ("option ... for 30 days") and staged release days ("the date that is 280
    days after", "70th day after") are skipped. Returns the most common value.
    """
    text = _norm(text)
    votes: Counter[int] = Counter()
    for m in re.finditer(r"(?i)\b(\d{2,3})[- ]day (?:lock-?up|market stand-?off|restricted period)",
                         text):
        votes[int(m.group(1))] += 2
    pattern = (rf"(?i){_WORD_NUM} days (?:after|following|from) the date of "
               r"(?:this|the final|the) prospectus")
    for m in re.finditer(pattern, text):
        before = text[max(0, m.start() - 300):m.start()].lower()
        near = text[max(0, m.start() - 80):m.start()].lower()
        if "option" in near or "date that is" in near:
            continue
        if not re.search(r"lock-?up|stand-?off|without the prior written consent", before):
            continue
        votes[int(m.group(1))] += 1
    votes = Counter({n: v for n, v in votes.items() if 60 <= n <= 730})
    if not votes:
        return None
    best = max(votes.values())
    return min(n for n, v in votes.items() if v == best)


def parse_prospectus_date(text: str) -> str | None:
    """Prospectus date ("Prospectus dated June 11, 2026")."""
    text = _norm(text[:200_000])
    m = re.search(rf"(?i)(?:prospectus dated|the date of this prospectus is)\s+{DATE_RE}", text)
    if not m:
        return None
    day = _parse_date_match(*m.groups())
    return day.isoformat() if day else None


def lockup_has_partial_releases(text: str) -> bool:
    """Whether staged or early releases are mentioned."""
    text = _norm(text).lower()
    return bool(re.search(
        r"early release|partial release|released from (?:the )?(?:lock-up|restrictions)|"
        r"\d+th day after the date of this prospectus|"
        r"the date that is \d+ days after the date of this prospectus", text))


def _stage_detail(text: str, start: int) -> str:
    window = text[start:start + 450]
    parts = []
    shares = re.search(r"(?i)up to (?:\(i\) )?([\d.,]+ (?:million|billion)) (?:additional )?shares",
                       window)
    pct = re.search(r"(?i)(?:representing |additional )?(\d{1,3})% of the shares", window)
    if shares:
        parts.append(f"up to {shares.group(1)} shares")
    if pct:
        parts.append(f"{pct.group(1)}% of locked shares")
    return ", ".join(parts)


def parse_lockup_schedule(text: str) -> list[dict[str, Any]]:
    """Staged releases from the prospectus.

    Returns a list of:
      {"date": ISO, "day": n, "detail": str}  for dated stages
      {"after_period": ISO, "detail": str}    for stages tied to an earnings release
    (the latter = "second full trading day following the public release of
    our quarterly financial results for the quarter ended <date>").
    """
    text = _norm(text)
    dated: dict[str, dict[str, Any]] = {}
    pattern = (rf"{DATE_RE},? \((?:the date that is |the )?(\d{{2,3}})(?:st|nd|rd|th)? "
               r"days? (?:after|following) the date of this prospectus\)")
    for m in re.finditer(pattern, text):
        day = _parse_date_match(m.group(1), m.group(2), m.group(3))
        if not day:
            continue
        entry = dated.setdefault(day.isoformat(), {"date": day.isoformat(), "day": int(m.group(4)),
                                                   "detail": ""})
        if not entry["detail"]:
            entry["detail"] = _stage_detail(text, m.end())
    linked: dict[str, dict[str, Any]] = {}
    pattern = (r"(?i)following the (?:public release|announcement) of (?:our|the company's) "
               r"(?:quarterly |annual )?(?:financial |earnings )?results[^.]{0,120}?for the "
               rf"(?:quarter|fiscal quarter|fiscal year|year) ended {DATE_RE}")
    for m in re.finditer(pattern, text):
        day = _parse_date_match(m.group(1), m.group(2), m.group(3))
        if not day:
            continue
        entry = linked.setdefault(day.isoformat(), {"after_period": day.isoformat(), "detail": ""})
        if not entry["detail"]:
            entry["detail"] = _stage_detail(text, m.end())
    return sorted(dated.values(), key=lambda e: e["date"]) + sorted(
        linked.values(), key=lambda e: e["after_period"])


# --------------------------------------------------------- annual meeting

def parse_meeting_date(text: str, *, today: str | date) -> str | None:
    """Shareholder meeting date from the proxy, only if it is today or later."""
    text = _norm(text[:300_000])
    now = _as_date(today)
    patterns = [
        rf"(?i)(?:will|to|shall) be held\b[^.;]{{0,120}}?{DATE_RE}",
        rf"(?i)(?:annual|special) meeting of (?:share|stock)holders[^;]{{0,80}}?\bon "
        rf"(?:[A-Z][a-z]+day,? )?{DATE_RE}",
        rf"(?i)\bdate(?: and time)?:\s*(?:[A-Z][a-z]+day,? )?{DATE_RE}",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if m:
            day = _parse_date_match(*m.groups()[-3:])
            if day:
                return day.isoformat() if day >= now else None
    return None


# ------------------------------------------------------- filing deadlines

def _category_key(category: str | None) -> str:
    c = (category or "").lower()
    if "large accelerated" in c:
        return "large accelerated"
    if "accelerated" in c and "non-accelerated" not in c:
        return "accelerated"
    return "other"


def _month_end(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def _is_month_end(day: date) -> bool:
    return (day + timedelta(days=1)).day == 1


def _next_period(prev: date) -> date:
    """End of the next quarter: month end +3 months, or +13 weeks for a 52/53-week year."""
    if _is_month_end(prev):
        month = prev.month + 3
        return _month_end(prev.year + (month - 1) // 12, (month - 1) % 12 + 1)
    return prev + timedelta(weeks=13)


def _is_fiscal_year_end(period: date, fiscal_year_end: str | None) -> bool:
    if not fiscal_year_end or len(fiscal_year_end) != 4:
        return False
    month, day = int(fiscal_year_end[:2]), int(fiscal_year_end[2:])
    for year in (period.year - 1, period.year, period.year + 1):
        try:
            fye = date(year, month, min(day, 28) if month == 2 and day > 28 else day)
        except ValueError:
            continue
        if abs((period - fye).days) <= 7:
            return True
    return False


def filings_from_submissions(submissions: dict[str, Any]) -> list[dict[str, Any]]:
    """The submissions JSON recent table as rows {form, filing_date, report_date, ...}."""
    recent = (submissions.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    rows = []
    for i, form in enumerate(forms):
        def pick(key: str) -> Any:
            values = recent.get(key) or []
            return values[i] if i < len(values) else None
        rows.append({"form": form, "filing_date": pick("filingDate"),
                     "report_date": pick("reportDate"), "accession": pick("accessionNumber"),
                     "primary_document": pick("primaryDocument")})
    return rows


def filing_deadlines(fiscal_year_end: str | None, category: str | None, *,
                     today: str | date, last_filings: Iterable[dict[str, Any]],
                     horizon_days: int = 120, ticker: str = "") -> list[dict[str, Any]]:
    """Statutory deadlines for the next 10-Q/10-K filings.

    The starting point is the latest 10-Q/10-K filed (its reporting period);
    the following periods are counted from it. Without earlier filings the
    periods are derived from the fiscal year end. A deadline moves from a
    weekend or federal holiday to the next business day. Always "estimate":
    companies usually file before the deadline.
    """
    now = _as_date(today)
    k_days, q_days = DEADLINES[_category_key(category)]
    periods = []
    for f in last_filings:
        form = (f.get("form") or "").upper()
        report = f.get("report_date") or f.get("reportDate")
        if form in ("10-K", "10-Q", "10-KT", "20-F") and report:
            periods.append(_as_date(report))
    if periods:
        period = max(periods)
    elif fiscal_year_end and len(fiscal_year_end) == 4:
        month, day = int(fiscal_year_end[:2]), int(fiscal_year_end[2:])
        period = date(now.year - 1, month, min(day, 28) if month == 2 else day)
        while _next_period(period) <= now - timedelta(days=k_days):
            period = _next_period(period)
    else:
        return []
    out = []
    end = now + timedelta(days=horizon_days)
    for _ in range(12):
        period = _next_period(period)
        is_k = _is_fiscal_year_end(period, fiscal_year_end)
        form = "10-K" if is_k else "10-Q"
        deadline = next_business_day(period + timedelta(days=k_days if is_k else q_days))
        if deadline > end:
            break
        if deadline < now:
            continue
        out.append(_event(
            deadline, ticker, "filing_deadline", f"{form} deadline",
            f"Period ends {period.isoformat()}; {k_days if is_k else q_days} days "
            f"({(category or 'unknown category').replace('<br>', ', ')})",
            "SEC submissions", ESTIMATE, period=period.isoformat()))
    return out


# ---------------------------------------------------------- market-wide

def _third_friday(year: int, month: int) -> date:
    return _nth_weekday(year, month, 4, 3)


def market_events(start: str | date, end: str | date) -> list[dict[str, Any]]:
    """Options expirations and quarterly S&P index rebalancings.

    Both fall on the third Friday of the month (rebalancing in Mar/Jun/Sep/Dec,
    effective after Friday's close). If that Friday is an exchange holiday
    (Good Friday, Juneteenth on June 19), they move to the previous trading day.
    """
    first, last = _as_date(start), _as_date(end)
    out = []
    year, month = first.year, first.month
    while date(year, month, 1) <= last:
        day = _third_friday(year, month)
        while not _is_business_day(day, nyse_holidays):
            day -= timedelta(days=1)
        if first <= day <= last:
            quarterly = month in (3, 6, 9, 12)
            out.append(_event(
                day, "", "options",
                "Triple witching" if quarterly else "Options expiration",
                "Stock and index options and futures expire" if quarterly
                else "Monthly stock and index options expire",
                "calculated", CONFIRMED))
            if quarterly:
                out.append(_event(
                    day, "", "index", "S&P index rebalancing",
                    "Quarterly rebalancing effective after the day's close",
                    "calculated", CONFIRMED))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


# -------------------------------------------------------------- earnings

def _earnings_rows(earnings: Any, ticker: str | None = None) -> list[dict[str, Any]]:
    """Normalize an earnings.parquet DataFrame or a list into rows {ticker, when, eps_estimate}."""
    if earnings is None:
        return []
    if isinstance(earnings, pd.DataFrame):
        if earnings.empty:
            return []
        frame = earnings
        if ticker is not None and "ticker" in frame.columns:
            frame = frame[frame["ticker"].astype(str).str.upper() == ticker.upper()]
        rows = frame.to_dict("records")
    else:
        rows = [dict(r) for r in earnings]
        if ticker is not None:
            rows = [r for r in rows if str(r.get("ticker", ticker)).upper() == ticker.upper()]
    out = []
    for r in rows:
        when = r.get("when") or r.get("date") or r.get("earnings_date")
        if when is None or (isinstance(when, float) and when != when):
            continue
        out.append({**r, "ticker": str(r.get("ticker") or ticker or "").upper(),
                    "when": when if isinstance(when, str) else pd.Timestamp(when).isoformat()})
    return out


def _clean(value: Any) -> Any:
    try:
        return None if value is None or value != value else value
    except (TypeError, ValueError):
        return value


def _session(stamp: pd.Timestamp) -> str:
    """Release time relative to market hours.

    Classified in UTC: Yahoo gives a future summer-time 16:00 release on a
    winter-time date as 15:00-05:00 (the same instant, 20:00 UTC), where the
    local hour would read "at 15:00" although the release is after the close.
    NYSE closes at 20:00 or 21:00 UTC and opens at 13:30 or 14:30 UTC.
    """
    if stamp.tzinfo is None:
        local = stamp
        after = local.hour >= 16
        before = local.hour < 9 or (local.hour == 9 and local.minute < 30)
    else:
        utc = stamp.tz_convert("UTC")
        minutes = utc.hour * 60 + utc.minute
        after = minutes >= 20 * 60
        before = minutes < 14 * 60 + 30
        local = stamp.tz_convert("America/New_York")
    if after:
        return "after close"
    if before:
        return "before open"
    return f"at {local:%H:%M}"


def _earnings_event(row: dict[str, Any], ticker: str, source: str) -> dict[str, Any]:
    stamp = pd.Timestamp(row["when"])
    timed = stamp.hour or stamp.minute
    detail = []
    eps = _clean(row.get("eps_estimate"))
    rev = _clean(row.get("revenue_estimate"))
    if eps is not None:
        detail.append(f"EPS estimate {float(eps):.2f}")
    if rev is not None:
        detail.append(f"revenue estimate ${float(rev) / 1e9:.2f}B")
    if timed:
        detail.append(_session(stamp))
    certainty = row.get("certainty") or (CONFIRMED if timed else ESTIMATE)
    return _event(stamp.date(), ticker, "earnings", "Earnings release", ", ".join(detail), source,
                  certainty)


def upcoming_earnings(rows: list[dict[str, Any]], ticker: str, *, today: date,
                      horizon_days: int, source: str = "earnings.parquet") -> list[dict[str, Any]]:
    events = []
    seen = set()
    for row in sorted(rows, key=lambda r: r["when"]):
        day = pd.Timestamp(row["when"]).date()
        if not _in_window(day, today, horizon_days) or day in seen:
            continue
        # A reported result is not an upcoming event.
        if _clean(row.get("eps_actual")) is not None:
            continue
        seen.add(day)
        events.append(_earnings_event(row, ticker, source))
    return events


def load_earnings() -> pd.DataFrame | None:
    """data/derived/earnings.parquet, if it has been built."""
    try:
        from mgterminal.fetch.derived import DERIVED_DIR
    except ImportError:  # pragma: no cover
        return None
    path = DERIVED_DIR / "earnings.parquet"
    if not path.exists():
        return None
    try:
        return pd.read_parquet(path)
    except Exception:  # noqa: BLE001 - file still being written
        return None


def calendar_events(cal: dict[str, Any], ticker: str, *, today: date,
                    horizon_days: int) -> list[dict[str, Any]]:
    """Yahoo's calendar() dict as events (earnings and dividend dates)."""
    out = []
    if cal.get("earnings_date"):
        row = {"when": cal["earnings_date"], "eps_estimate": cal.get("eps_estimate"),
               "revenue_estimate": cal.get("revenue_estimate"), "certainty": ESTIMATE}
        day = _as_date(cal["earnings_date"])
        if _in_window(day, today, horizon_days):
            out.append(_earnings_event(row, ticker, "Yahoo"))
    for key, kind, label, detail in (
        ("ex_dividend_date", "ex_dividend", "Ex-dividend date",
         "Buyers of the stock are no longer entitled to the next dividend"),
        ("dividend_date", "dividend_payment", "Dividend payment date", "Dividend is paid"),
    ):
        if cal.get(key):
            day = _as_date(cal[key])
            if _in_window(day, today, horizon_days):
                out.append(_event(day, ticker, kind, label, detail, "Yahoo", CONFIRMED))
    return out


# -------------------------------------------------------- company fetch

def _latest(filings: list[dict[str, Any]], forms: tuple[str, ...], *, since: date) -> dict | None:
    for f in filings:  # submissions are newest first
        if f["form"] in forms and f.get("filing_date") and _as_date(f["filing_date"]) >= since:
            return f
    return None


def _document_text(client: Any, cik: int, filing: dict[str, Any]) -> str:
    from mgterminal.fetch.edgar import ARCHIVE_BASE
    from mgterminal.parse.sections import html_to_text

    url = (f"{ARCHIVE_BASE}/{int(cik)}/{filing['accession'].replace('-', '')}/"
           f"{filing['primary_document']}")
    return html_to_text(client.get(url))


def lockup_events(text: str, *, ticker: str, filing_date: str, today: date, horizon_days: int,
                  earnings_events: list[dict[str, Any]] | None = None,
                  url: str | None = None) -> list[dict[str, Any]]:
    """Lock-up events from an IPO prospectus (end of the main period and stages)."""
    days = parse_lockup_days(text)
    prospectus = parse_prospectus_date(text) or filing_date
    start = _as_date(prospectus)
    partial = lockup_has_partial_releases(text)
    schedule = parse_lockup_schedule(text) if partial else []
    out = []
    main_day = start + timedelta(days=days) if days else None
    if main_day and _in_window(main_day, today, horizon_days):
        detail = f"{days} days from the prospectus date {start.isoformat()}"
        if partial:
            detail += "; partial releases earlier"
        same = [st for st in schedule if st.get("date") == main_day.isoformat() and st["detail"]]
        if same:
            detail += f"; {same[0]['detail']}"
        out.append(_event(main_day, ticker, "lockup", "IPO lock-up expires",
                          detail, "424B4", ESTIMATE if partial else CONFIRMED, url=url, days=days))
    for stage in schedule:
        if "date" in stage:
            day = _as_date(stage["date"])
            if day == main_day or not _in_window(day, today, horizon_days):
                continue
            weekend = (f"; weekend, trading {add_trading_days(day, 1).isoformat()}"
                       if day.weekday() >= 5 else "")
            out.append(_event(day, ticker, "lockup_stage", "Lock-up: partial release",
                              f"day {stage['day']} after the prospectus"
                              + (f"; {stage['detail']}" if stage["detail"] else "") + weekend,
                              "424B4", CONFIRMED, url=url))
            continue
        # Stage tied to an earnings release: the 2nd trading day after the release.
        period = _as_date(stage["after_period"])
        for e in earnings_events or []:
            report = _as_date(e["date"])
            if period < report <= period + timedelta(days=100):
                day = add_trading_days(report, 2)
                if _in_window(day, today, horizon_days):
                    out.append(_event(
                        day, ticker, "lockup_stage", "Lock-up: release after earnings",
                        f"2nd trading day after results for the period {period.isoformat()}"
                        + (f"; {stage['detail']}" if stage["detail"] else ""),
                        "424B4", ESTIMATE, url=url))
                break
    return out


def company_catalysts(ticker: str, cik: int | None, *, today: str | date,
                      horizon_days: int = 120, client: Any = None, earnings: Any = None,
                      cal: dict[str, Any] | None = None, fetch_yahoo: bool = True,
                      include_market: bool = True) -> list[dict[str, Any]]:
    """The company's upcoming catalysts sorted by date.

    earnings: an earnings.parquet DataFrame or a list of rows (None = read
    data/derived/earnings.parquet if present). cal: a prefetched Yahoo
    calendar() (None + fetch_yahoo = fetch it). client: EdgarClient (None =
    create one; cik None = skip the SEC part).

    At most: Yahoo 1, SEC submissions 1, 424B4 1, DEF 14A 1 requests.
    Errors do not fail the call: the affected part is left out.
    """
    now = _as_date(today)
    ticker = ticker.upper()
    events: list[dict[str, Any]] = []

    if earnings is None:
        earnings = load_earnings()
    earn = upcoming_earnings(_earnings_rows(earnings, ticker), ticker, today=now,
                             horizon_days=horizon_days)
    if cal is None and fetch_yahoo:
        try:
            from mgterminal.fetch.prices import calendar
            cal = calendar(ticker)
        except Exception:  # noqa: BLE001 - Yahoo is unofficial, do not fail
            cal = {}
    from_cal = calendar_events(cal or {}, ticker, today=now, horizon_days=horizon_days)
    if earn:  # parquet is more precise (time of day); take only dividends from the calendar
        from_cal = [e for e in from_cal if e["type"] != "earnings"]
    events += earn + from_cal
    earnings_events = [e for e in events if e["type"] == "earnings"]

    if cik:
        own_client = client is None
        try:
            if own_client:
                from mgterminal.fetch.edgar import EdgarClient
                client = EdgarClient()
            events += _sec_catalysts(client, int(cik), ticker, now, horizon_days, earnings_events)
        except Exception:  # noqa: BLE001
            pass
        finally:
            if own_client and client is not None:
                client.close()

    if include_market:
        events += market_events(now, now + timedelta(days=horizon_days))
    return _sorted(events)


def _sec_catalysts(client: Any, cik: int, ticker: str, now: date, horizon_days: int,
                   earnings_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from mgterminal.fetch.edgar import ARCHIVE_BASE, SUBMISSIONS_URL

    # Submissions change daily, so the disk cache is not used.
    subs = client.get_json(SUBMISSIONS_URL.format(cik=cik), use_cache=False, store=False)
    filings = filings_from_submissions(subs)
    out = filing_deadlines(subs.get("fiscalYearEnd"), subs.get("category"), today=now,
                           last_filings=filings, horizon_days=horizon_days, ticker=ticker)

    ipo = _latest(filings, ("424B4", "424B1"), since=now - timedelta(days=IPO_LOOKBACK_DAYS))
    if ipo:
        try:
            text = _document_text(client, cik, ipo)
            url = (f"{ARCHIVE_BASE}/{cik}/{ipo['accession'].replace('-', '')}/"
                   f"{ipo['primary_document']}")
            out += lockup_events(text, ticker=ticker, filing_date=ipo["filing_date"], today=now,
                                 horizon_days=horizon_days, earnings_events=earnings_events,
                                 url=url)
        except Exception:  # noqa: BLE001
            pass

    proxy = _latest(filings, ("DEF 14A",), since=now - timedelta(days=PROXY_LOOKBACK_DAYS))
    if proxy:
        try:
            meeting = parse_meeting_date(_document_text(client, cik, proxy), today=now)
            if meeting and _in_window(_as_date(meeting), now, horizon_days):
                out.append(_event(_as_date(meeting), ticker, "annual_meeting", "Shareholder meeting",
                                  f"Proxy filed {proxy['filing_date']}", "DEF 14A",
                                  CONFIRMED))
        except Exception:  # noqa: BLE001
            pass
    return out


# ------------------------------------------------------------- chain

def chain_catalysts(members: Iterable[dict[str, Any]], earnings_by_ticker: Any, *,
                    today: str | date, horizon_days: int = 120) -> list[dict[str, Any]]:
    """Upcoming earnings releases of chain members.

    members: [{ticker, relation}] (e.g. chain_events.chain_members).
    earnings_by_ticker: {ticker: [rows]} or an earnings.parquet DataFrame.
    Rows: {when, eps_estimate, ...} or Yahoo's calendar() dict.
    """
    now = _as_date(today)
    out = []
    for member in members:
        ticker = str(member.get("ticker") or "").upper()
        if not ticker:
            continue
        relation = member.get("relation") or "chain"
        if isinstance(earnings_by_ticker, pd.DataFrame):
            rows = _earnings_rows(earnings_by_ticker, ticker)
        else:
            raw = (earnings_by_ticker or {}).get(ticker) or []
            if isinstance(raw, dict):  # calendar() format
                raw = [{"when": raw["earnings_date"], "eps_estimate": raw.get("eps_estimate"),
                        "certainty": ESTIMATE}] if raw.get("earnings_date") else []
            rows = _earnings_rows(raw, None)
        for e in upcoming_earnings(rows, ticker, today=now, horizon_days=horizon_days):
            e.update(type="chain_earnings", label=f"{relation} {ticker} reports",
                     relation=relation)
            out.append(e)
    return _sorted(out)


# ----------------------------------------------------- whole-market view

def calendar_for(tickers: Iterable[str] | None, earnings_df: pd.DataFrame | None, *,
                 today: str | date, days: int = 30,
                 include_market: bool = True) -> list[dict[str, Any]]:
    """Earnings releases for all (or the given) companies from earnings.parquet.

    No fetches. tickers=None = every company in the table.
    """
    now = _as_date(today)
    out: list[dict[str, Any]] = []
    if earnings_df is not None and not earnings_df.empty:
        frame = earnings_df
        if tickers is not None:
            wanted = {t.upper() for t in tickers}
            frame = frame[frame["ticker"].astype(str).str.upper().isin(wanted)]
        for ticker, group in frame.groupby(frame["ticker"].astype(str).str.upper()):
            out += upcoming_earnings(_earnings_rows(group, ticker), ticker, today=now,
                                     horizon_days=days)
    if include_market:
        out += market_events(now, now + timedelta(days=days))
    return _sorted(out)
