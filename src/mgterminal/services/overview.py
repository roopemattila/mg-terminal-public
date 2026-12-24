"""Overview rows, preformatted for the API.

Formatting uses the ui/finance.py functions, so every view shows exactly
the same text.
"""

from __future__ import annotations

from datetime import date

from typing import Any

from mgterminal.fetch.prices import dividend_summary
from mgterminal.ui.finance import (
    format_date,
    format_dividend,
    format_money,
    format_multiple,
    format_pct,
    format_price,
)


def events_row(cal: dict, divs: list[dict], analysts: dict, price: float | None) -> list[dict[str, Any]]:
    """Next earnings, dividend, price target and recommendations (EVTS / DVD / ANR).

    Returns a list of four rows: {label, text, delta, delta_color, help}.
    delta_color and help follow the usual metric-widget parameters.
    """
    summary = dividend_summary(divs, price)
    out: list[dict[str, Any]] = []

    eps = cal.get("eps_estimate")
    when = cal.get("earnings_date")
    if when and str(when)[:10] < date.today().isoformat():
        # Yahoo keeps the past date in the calendar until the next one is confirmed:
        # a past date and its estimate are not the "next earnings".
        out.append({"label": "Next earnings", "text": "Not confirmed",
                    "delta": f"previous {format_date(when)}", "delta_color": "off", "help": None})
    else:
        out.append({"label": "Next earnings", "text": format_date(when),
                    "delta": f"EPS estimate {eps:.2f}" if eps is not None else None,
                    "delta_color": "off", "help": None})

    if summary["forward_yield"]:
        change, growth = summary["last_change"], summary["growth"]
        if change:
            # A change in the rate says more than the ratio of 12-month totals.
            word = "raised" if change["change"] > 0 else "cut"
            delta = (f"{word} ${format_dividend(change['from'])} -> ${format_dividend(change['to'])} "
                     f"({format_date(change['date'])})")
            color = "normal"
        elif growth is not None:
            delta, color = f"{format_pct(growth)} vs. prior 12 months", "normal"
        else:
            delta, color = None, "off"
        out.append({"label": "Dividend yield", "text": format_pct(summary["forward_yield"]),
                    "delta": delta, "delta_color": color,
                    "help": "Latest dividend annualized / price. Trailing 12-month "
                            f"yield {format_pct(summary['yield'])}."})
    else:
        out.append({"label": "Dividend yield", "text": "no dividend", "delta": None,
                    "delta_color": "normal", "help": None})

    target = analysts.get("target_mean")
    upside = target / price - 1 if target and price else None
    out.append({"label": "Price target (mean)", "text": format_price(target),
                "delta": f"{format_pct(upside)} from current price" if upside is not None else None,
                "delta_color": "normal", "help": None})

    recs = analysts.get("recommendations") or {}
    if recs:
        buy = recs.get("strongBuy", 0) + recs.get("buy", 0)
        sell = recs.get("sell", 0) + recs.get("strongSell", 0)
        text = f"{buy} buy · {recs.get('hold', 0)} hold · {sell} sell"
    else:
        text = "–"
    out.append({"label": "Analysts", "text": text, "delta": None,
                "delta_color": "normal", "help": None})
    return out


def quote_row(val: dict) -> list[dict[str, Any]]:
    """Price and valuation figures for the company header."""
    change = val.get("day_change")
    change_text = "–"
    if change is not None:
        change_text = ("+" if change >= 0 else "") + format_pct(change)
    return [
        {"key": "price", "label": "price", "value": val.get("price"),
         "text": format_price(val.get("price"))},
        {"key": "day_change", "label": "day change", "value": change, "text": change_text},
        {"key": "market_cap", "label": "market cap", "value": val.get("market_cap"),
         "text": format_money(val.get("market_cap"))},
        {"key": "pe", "label": f"P/E ({val.get('basis', 'FY')})", "value": val.get("pe"),
         "text": format_multiple(val.get("pe"))},
        {"key": "ev_sales", "label": "EV / sales", "value": val.get("ev_sales"),
         "text": format_multiple(val.get("ev_sales"))},
        {"key": "fcf_yield", "label": "FCF yield", "value": val.get("fcf_yield"),
         "text": format_pct(val.get("fcf_yield"))},
    ]
