"""Company page financials: key metrics row, candlestick chart and annual table.

Pure functions, so formatting and chart structure can be tested without a
browser.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from mgterminal.ui import theme

UP = theme.UP
DOWN = theme.DOWN
CANVAS_BG = theme.BG
GRID = theme.GRID
INK = theme.INK
MUTED = theme.MUTED

# Table rows in order: (key, label, format).
TABLE_ROWS: tuple[tuple[str, str, str], ...] = (
    ("revenue", "Revenue", "money"),
    ("revenue_growth", "  growth", "pct"),
    ("gross_margin", "Gross margin", "pct"),
    ("operating_income", "Operating income", "money"),
    ("operating_margin", "  operating margin", "pct"),
    ("net_income", "Net income", "money"),
    ("net_margin", "  net margin", "pct"),
    ("rnd", "R&D expense", "money"),
    ("operating_cash_flow", "Operating cash flow", "money"),
    ("capex", "Capital expenditure", "money"),
    ("free_cash_flow", "Free cash flow", "money"),
    ("cash", "Cash", "money"),
    ("long_term_debt", "Long-term debt", "money"),
    ("equity", "Shareholders' equity", "money"),
    ("total_assets", "Total assets", "money"),
)


def format_money(value: float | None) -> str:
    """Dollars in readable form: 130497000000 -> '130.5B'."""
    if value is None:
        return "–"
    magnitude = abs(value)
    if magnitude >= 1e12:
        return f"{value / 1e12:,.2f}T"
    if magnitude >= 1e9:
        return f"{value / 1e9:,.1f}B"
    if magnitude >= 1e6:
        return f"{value / 1e6:,.0f}M"
    return f"{value:,.0f}"


def format_pct(value: float | None) -> str:
    if value is None:
        return "–"
    return f"{value * 100:.1f}%"


def _format(value: Any, kind: str) -> str:
    if kind == "pct":
        return format_pct(value)
    if kind == "mult":
        return format_multiple(value)
    return format_money(value)


LEVERAGE_ROWS: tuple[tuple[str, str, str], ...] = (
    ("total_debt", "Total debt", "money"),
    ("cash", "Cash", "money"),
    ("short_investments", "Short-term investments", "money"),
    ("net_debt", "Net debt", "money"),
    ("ebitda", "EBITDA", "money"),
    ("net_debt_ebitda", "Net debt / EBITDA", "mult"),
    ("interest_expense", "Interest expense", "money"),
    ("interest_coverage", "Interest coverage (EBIT / interest)", "mult"),
    ("debt_to_equity", "Debt / equity", "mult"),
)
PAYOUT_ROWS: tuple[tuple[str, str, str], ...] = (
    ("dividends_paid", "Dividends paid", "money"),
    ("buybacks", "Share buybacks", "money"),
    ("stock_issuance", "Share issuance (deducted)", "money"),
    ("shareholder_cash", "Total to shareholders", "money"),
    ("free_cash_flow", "Free cash flow", "money"),
)


def financials_table(rows: list[dict[str, Any]],
                     spec: tuple[tuple[str, str, str], ...] | None = None) -> pd.DataFrame:
    """Like a financial statement: metrics as rows, fiscal years as columns.

    A row is left out if the company does not report the metric in any year
    (banks have no gross margin or operating income).
    """
    if not rows:
        return pd.DataFrame()
    columns = [f"FY{r['fiscal_year']}" for r in rows]
    data = {}
    for key, label, kind in spec or TABLE_ROWS:
        values = [r.get(key) for r in rows]
        if all(v is None for v in values):
            continue
        data[label] = [_format(v, kind) for v in values]
    return pd.DataFrame.from_dict(data, orient="index", columns=columns)


def key_metrics(rows: list[dict[str, Any]]) -> list[tuple[str, str, str | None]]:
    """Key metrics for the latest fiscal year: (label, value, change)."""
    if not rows:
        return []
    latest = rows[-1]
    metrics = [
        ("Revenue", format_money(latest["revenue"]),
         format_pct(latest["revenue_growth"]) if latest["revenue_growth"] is not None else None),
        ("Operating margin", format_pct(latest["operating_margin"]), None),
        ("Net income", format_money(latest["net_income"]), None),
        ("Free cash flow", format_money(latest["free_cash_flow"]), None),
        ("Cash", format_money(latest["cash"]), None),
        ("Long-term debt", format_money(latest["long_term_debt"]), None),
    ]
    return [m for m in metrics if m[1] != "–"]


def sma(close: pd.Series, window: int) -> pd.Series:
    return close.rolling(window, min_periods=window).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    """Wilder's RSI: 0-100, above 70 overbought, below 30 oversold."""
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    return (100 - 100 / (1 + rs)).where(loss != 0, 100.0)


def align(series: pd.Series, index: pd.Index) -> pd.Series:
    """Values computed from long daily data, aligned to the displayed days (weekly candles too)."""
    src = series.copy()
    src.index = pd.to_datetime(src.index)
    if src.index.tz is not None:
        src.index = src.index.tz_localize(None)
    target = pd.to_datetime(index)
    if getattr(target, "tz", None) is not None:
        target = target.tz_localize(None)
    return pd.Series(src.reindex(src.index.union(target)).ffill().reindex(target).values, index=index)


MA_COLORS = {"MA50": "#f0b429", "MA200": "#bc8cff"}


def candlestick_figure(prices: pd.DataFrame, *, daily: bool = True,
                       overlays: dict[str, pd.Series] | None = None,
                       rsi_series: pd.Series | None = None) -> go.Figure:
    """Candlestick chart and volume on the same time axis.

    overlays: lines drawn over the price chart (moving averages).
    rsi_series: its own panel at the bottom.
    """
    with_rsi = rsi_series is not None
    fig = make_subplots(
        rows=3 if with_rsi else 2, cols=1, shared_xaxes=True,
        row_heights=[0.62, 0.15, 0.23] if with_rsi else [0.78, 0.22], vertical_spacing=0.03,
    )
    fig.add_trace(
        go.Candlestick(
            x=prices.index,
            open=prices["Open"], high=prices["High"],
            low=prices["Low"], close=prices["Close"],
            increasing=dict(line=dict(color=UP), fillcolor=UP),
            decreasing=dict(line=dict(color=DOWN), fillcolor=DOWN),
            name="Price",
        ),
        row=1, col=1,
    )
    volume_colors = [
        UP if close >= open_ else DOWN
        for open_, close in zip(prices["Open"], prices["Close"])
    ]
    fig.add_trace(
        go.Bar(x=prices.index, y=prices["Volume"], marker_color=volume_colors,
               marker_line_width=0, opacity=0.55, name="Volume"),
        row=2, col=1,
    )
    for name, line in (overlays or {}).items():
        fig.add_trace(go.Scatter(x=line.index, y=line.values, name=name, mode="lines",
                                 line=dict(width=1.4, color=MA_COLORS.get(name, MUTED))),
                      row=1, col=1)
    if with_rsi:
        fig.add_trace(go.Scatter(x=rsi_series.index, y=rsi_series.values, name="RSI 14",
                                 mode="lines", line=dict(width=1.3, color="#6aa8ff")), row=3, col=1)
        for level in (30, 70):
            fig.add_hline(y=level, line=dict(color=MUTED, width=1, dash="dot"), row=3, col=1)
        fig.update_yaxes(range=[0, 100], tickvals=[30, 70], row=3, col=1)
    fig.update_layout(
        height=560 if with_rsi else 460,
        margin=dict(l=10, r=10, t=10, b=10),
        paper_bgcolor=CANVAS_BG, plot_bgcolor=CANVAS_BG,
        font=dict(color=INK, size=12),
        showlegend=False,
        xaxis_rangeslider_visible=False,
        hovermode="x unified",
    )
    fig.update_xaxes(gridcolor=GRID, linecolor=GRID, color=MUTED)
    fig.update_yaxes(gridcolor=GRID, linecolor=GRID, color=MUTED, side="right")
    fig.update_yaxes(title_text="", tickprefix="$", row=1, col=1)
    fig.update_yaxes(showticklabels=False, row=2, col=1)
    if daily:
        # Skip weekends, otherwise the chart has a gap every week.
        fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


def format_multiple(value: float | None) -> str:
    """Valuation multiple: 38.24 -> '38.2x'."""
    if value is None:
        return "–"
    return f"{value:.1f}x"


def format_price(value: float | None) -> str:
    if value is None:
        return "–"
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


def format_date(iso: str | None) -> str:
    """Date for display: ISO date without the time part, '2026-08-26'."""
    if not iso:
        return "–"
    return str(iso)[:10]


def format_dividend(amount: float) -> str:
    """Dividend per share: small amounts with three decimals ($0.004)."""
    return f"{amount:.3f}" if amount < 0.1 else f"{amount:.2f}"


def _dark_layout(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=10, b=10),
        paper_bgcolor=CANVAS_BG, plot_bgcolor=CANVAS_BG,
        font=dict(color=INK, size=12),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, bgcolor="rgba(0,0,0,0)"),
    )
    fig.update_xaxes(gridcolor=GRID, linecolor=GRID, color=MUTED)
    fig.update_yaxes(gridcolor=GRID, linecolor=GRID, color=MUTED, side="right")
    return fig


# Comparison chart lines: the selected company always in the same highlight
# color, the others in more muted tones.
HIGHLIGHT = "#f0b429"
SERIES_COLORS = ("#6aa8ff", "#2ebd85", "#bc8cff", "#f778ba", "#f0883e",
                 "#39c5cf", "#d29922", "#a5d6ff", "#7ee787", "#ff7b72")


def normalize(close: pd.Series) -> pd.Series:
    """Price indexed: the period's first close = 100."""
    close = close.dropna()
    if close.empty or close.iloc[0] == 0:
        return close
    return close / close.iloc[0] * 100


def comparison_figure(series: dict[str, pd.Series], highlight: str) -> go.Figure:
    """Price performance side by side, all indexed to 100."""
    fig = go.Figure()
    others = [name for name in series if name != highlight]
    for i, name in enumerate(others):
        fig.add_trace(go.Scatter(
            x=series[name].index, y=normalize(series[name]), name=name, mode="lines",
            line=dict(width=1.4, color=SERIES_COLORS[i % len(SERIES_COLORS)]),
        ))
    if highlight in series:
        fig.add_trace(go.Scatter(
            x=series[highlight].index, y=normalize(series[highlight]), name=highlight,
            mode="lines", line=dict(width=3, color=HIGHLIGHT),
        ))
    fig.add_hline(y=100, line=dict(color=MUTED, width=1, dash="dot"))
    fig.update_layout(hovermode="x unified")
    return _dark_layout(fig, 480)


def period_return(close: pd.Series) -> float | None:
    close = close.dropna()
    if len(close) < 2 or close.iloc[0] == 0:
        return None
    return close.iloc[-1] / close.iloc[0] - 1


def financials_bar_figure(rows: list[dict[str, Any]]) -> go.Figure:
    """Revenue, operating income and free cash flow by year."""
    years = [f"FY{r['fiscal_year']}" for r in rows]
    fig = go.Figure()
    for key, label, color in (("revenue", "Revenue", "#6aa8ff"),
                              ("operating_income", "Operating income", "#2ebd85"),
                              ("free_cash_flow", "Free cash flow", "#bc8cff")):
        values = [r.get(key) for r in rows]
        if all(v is None for v in values):
            continue
        fig.add_trace(go.Bar(
            x=years, y=[None if v is None else v / 1e9 for v in values],
            name=label, marker_color=color,
        ))
    fig.update_layout(barmode="group")
    fig.update_yaxes(tickprefix="$", ticksuffix="B")
    return _dark_layout(fig, 380)


def valuation_scatter(rows: list[dict[str, Any]], highlight: str) -> go.Figure:
    """EV/sales vs. growth: a higher multiple should be explained by growth.

    Marker size shows market cap. Companies missing either figure are
    left out.
    """
    points = [r for r in rows if r.get("ev_sales") is not None and r.get("revenue_growth") is not None]
    fig = go.Figure()
    if points:
        caps = [r.get("market_cap") or 0 for r in points]
        biggest = max(caps) or 1
        fig.add_trace(go.Scatter(
            x=[r["revenue_growth"] * 100 for r in points],
            y=[r["ev_sales"] for r in points],
            text=[r["label"] for r in points],
            mode="markers+text", textposition="top center",
            marker=dict(
                size=[12 + 38 * (c / biggest) ** 0.5 for c in caps],
                color=[HIGHLIGHT if r["label"] == highlight else "#6aa8ff" for r in points],
                opacity=0.85, line=dict(width=0),
            ),
            hovertemplate="%{text}<br>growth %{x:.1f}%<br>EV/sales %{y:.1f}x<extra></extra>",
        ))
    fig.update_xaxes(title_text="Revenue growth, %", ticksuffix="%")
    fig.update_yaxes(title_text="EV / sales", ticksuffix="x", side="left")
    fig.update_layout(showlegend=False)
    return _dark_layout(fig, 420)


def quarterly_table(rows: list[dict[str, Any]], ttm: dict[str, Any] | None = None) -> pd.DataFrame:
    """Quarters as columns (the month the quarter ended) + TTM."""
    if not rows:
        return pd.DataFrame()
    columns = [r["period_end"][:7] for r in rows]
    keys = ("revenue", "gross_margin", "operating_income", "operating_margin", "net_income",
            "net_margin", "operating_cash_flow", "free_cash_flow")
    data = {}
    for key, label, kind in TABLE_ROWS:
        if key not in keys:
            continue
        values = [r.get(key) for r in rows]
        if ttm and ttm.get("basis") == "TTM":
            values.append(ttm.get(key))
        if all(v is None for v in values):
            continue
        data[label] = [_format(v, kind) for v in values]
    if ttm and ttm.get("basis") == "TTM":
        columns.append("TTM")
    return pd.DataFrame.from_dict(data, orient="index", columns=columns)


def dividend_figure(history: list[dict[str, Any]], *, years: int = 6) -> go.Figure:
    """Dividends by year (total) - shows raises and cuts."""
    by_year: dict[int, float] = {}
    for d in history:
        year = int(d["date"][:4])
        by_year[year] = by_year.get(year, 0.0) + d["amount"]
    shown = sorted(by_year)[-years:]
    fig = go.Figure(go.Bar(x=[str(y) for y in shown], y=[by_year[y] for y in shown],
                           marker_color="#d29922",
                           hovertemplate="%{x}: $%{y:.2f}<extra></extra>"))
    fig.update_yaxes(tickprefix="$")
    fig.update_layout(showlegend=False)
    return _dark_layout(fig, 260)


def earnings_table(history: list[dict[str, Any]], *, limit: int = 8) -> pd.DataFrame:
    """Past earnings releases: estimate, actual and surprise."""
    done = [h for h in history if h.get("eps_actual") is not None][-limit:]
    return pd.DataFrame([{
        "Release": h["when"][:10],
        "EPS estimate": "–" if h["eps_estimate"] is None else f"{h['eps_estimate']:.2f}",
        "EPS actual": f"{h['eps_actual']:.2f}",
        "Surprise": "–" if h["surprise_pct"] is None else f"{h['surprise_pct']:+.1f}%",
    } for h in reversed(done)])


RELATION_ACCENTS = {"supplier": "#2ebd85", "customer": "#6aa8ff", "competitor": "#f0883e"}


def spillover_figure(stats: list[dict[str, Any]], chain: dict[str, str]) -> go.Figure:
    """Counterparty beta to the selected company's earnings releases, colored by relationship type."""
    shown = [s for s in stats if s.get("beta") is not None]
    fig = go.Figure(go.Bar(
        x=[s["ticker"] for s in shown],
        y=[s["beta"] for s in shown],
        marker_color=[RELATION_ACCENTS.get(chain.get(s["ticker"], ""), MUTED) for s in shown],
        customdata=[[chain.get(s["ticker"], ""), s["n"], s["corr"] or 0] for s in shown],
        hovertemplate="%{x} (%{customdata[0]})<br>beta %{y:.2f}<br>correlation "
                      "%{customdata[2]:.2f}<br>%{customdata[1]} releases<extra></extra>",
    ))
    fig.add_hline(y=0, line=dict(color=MUTED, width=1))
    fig.update_yaxes(title_text="beta", side="left")
    fig.update_layout(showlegend=False)
    return _dark_layout(fig, 340)


def correlation_figure(matrix: pd.DataFrame) -> go.Figure:
    """Correlation matrix as a heatmap, -1 red ... +1 blue."""
    fig = go.Figure(go.Heatmap(
        z=matrix.values, x=list(matrix.columns), y=list(matrix.index),
        zmin=-1, zmax=1, colorscale=[[0, "#f0524d"], [0.5, CANVAS_BG], [1, "#6aa8ff"]],
        text=[[f"{v:.2f}" for v in row] for row in matrix.values],
        texttemplate="%{text}", hovertemplate="%{y} / %{x}: %{z:.2f}<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed", side="left")
    return _dark_layout(fig, 420)


def insider_figure(trades: list[dict[str, Any]]) -> go.Figure:
    """Open-market purchases and sales by month in dollars."""
    buys: dict[str, float] = {}
    sells: dict[str, float] = {}
    for t in trades:
        if t.get("code") not in ("P", "S") or not t.get("value") or not t.get("date"):
            continue
        month = t["date"][:7]
        target = buys if t["code"] == "P" else sells
        target[month] = target.get(month, 0.0) + t["value"]
    months = sorted(set(buys) | set(sells))
    fig = go.Figure()
    fig.add_trace(go.Bar(x=months, y=[buys.get(m, 0) / 1e6 for m in months], name="Purchases",
                         marker_color=UP))
    fig.add_trace(go.Bar(x=months, y=[-sells.get(m, 0) / 1e6 for m in months], name="Sales",
                         marker_color=DOWN))
    fig.update_layout(barmode="relative")
    fig.update_yaxes(tickprefix="$", ticksuffix="M", side="left")
    return _dark_layout(fig, 300)


def market_treemap(frame: pd.DataFrame) -> go.Figure:
    """S&P 500 as a heatmap: area = market cap, color = daily change."""
    data = frame.dropna(subset=["market_cap", "day_change"])
    data = data[data["market_cap"] > 0]
    labels, parents, values, colors, texts = [], [], [], [], []
    for sector, group in data.groupby("sector"):
        labels.append(sector)
        parents.append("")
        values.append(float(group["market_cap"].sum()))
        weights = group["market_cap"] / group["market_cap"].sum()
        colors.append(float((group["day_change"] * weights).sum() * 100))
        texts.append("")
        for _, row in group.iterrows():
            labels.append(row["ticker"])
            parents.append(sector)
            values.append(float(row["market_cap"]))
            colors.append(float(row["day_change"] * 100))
            texts.append(f"{row['day_change'] * 100:+.1f}%")
    fig = go.Figure(go.Treemap(
        labels=labels, parents=parents, values=values, branchvalues="total",
        text=texts, textinfo="label+text",
        marker=dict(colors=colors, cmin=-3, cmid=0, cmax=3,
                    colorscale=[[0, "#da3633"], [0.5, "#30363d"], [1, "#2ea043"]],
                    line=dict(color=CANVAS_BG, width=1)),
        hovertemplate="%{label}<br>%{color:+.2f}%<extra></extra>",
        pathbar=dict(visible=False),
    ))
    fig.update_layout(height=640, margin=dict(l=0, r=0, t=0, b=0),
                      paper_bgcolor=CANVAS_BG, font=dict(color=INK, size=12))
    return fig


def segment_figure(rows: list[dict[str, Any]], color: str = "#6aa8ff") -> go.Figure:
    """Horizontal bars: the latest fiscal year, the previous one faded for comparison."""
    shown = list(reversed(rows[:10]))
    fig = go.Figure()
    fig.add_trace(go.Bar(y=[r["label"] for r in shown],
                         x=[(r["previous"] or 0) / 1e9 for r in shown],
                         orientation="h", name="previous", marker_color=GRID))
    fig.add_trace(go.Bar(y=[r["label"] for r in shown], x=[r["revenue"] / 1e9 for r in shown],
                         orientation="h", name="latest", marker_color=color))
    fig.update_layout(barmode="overlay", showlegend=False, bargap=0.25)
    fig.update_xaxes(tickprefix="$", ticksuffix="B")
    fig.update_yaxes(side="left")
    return _dark_layout(fig, 60 + 34 * max(len(shown), 2))


def pe_history(close: pd.Series, quarters: list[dict[str, Any]], shares: float,
               *, report_lag_days: int = 45) -> pd.Series:
    """Daily P/E: market cap / trailing 12-month net income at that time.

    The share count is assumed constant (current), because SEC's historical
    share counts are not split-adjusted. A quarter's earnings are used only
    `report_lag_days` days after the quarter ends, once they are public.
    Loss-making periods have no P/E.
    """
    rows = sorted((q for q in quarters if q.get("net_income") is not None), key=lambda q: q["period_end"])
    points = {}
    for i in range(3, len(rows)):
        window = rows[i - 3:i + 1]
        known = pd.Timestamp(window[-1]["period_end"]) + pd.Timedelta(days=report_lag_days)
        points[known] = sum(q["net_income"] for q in window)
    if not points or not shares:
        return pd.Series(dtype=float)
    ttm = pd.Series(points).sort_index()
    prices = close.copy()
    prices.index = pd.to_datetime(prices.index)
    if prices.index.tz is not None:
        prices.index = prices.index.tz_localize(None)
    earnings = ttm.reindex(ttm.index.union(prices.index)).ffill().reindex(prices.index)
    pe = prices * shares / earnings
    return pe.where(earnings > 0).dropna()


def pe_band_figure(pe: pd.Series) -> go.Figure:
    """P/E curve with the mean and +-1 standard deviation."""
    mean, std = float(pe.mean()), float(pe.std())
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=pe.index, y=pe.values, mode="lines", name="P/E",
                             line=dict(color=HIGHLIGHT, width=2)))
    for level, label, dash in ((mean, "mean", "solid"), (mean + std, "+1 sd", "dot"),
                               (mean - std, "-1 sd", "dot")):
        fig.add_hline(y=level, line=dict(color=MUTED, width=1, dash=dash),
                      annotation_text=f"{label} {level:.1f}x",
                      annotation_font_color=MUTED)
    fig.update_yaxes(ticksuffix="x")
    fig.update_layout(showlegend=False)
    return _dark_layout(fig, 360)


def leverage_figure(rows: list[dict[str, Any]]) -> go.Figure:
    years = [f"FY{r['fiscal_year']}" for r in rows]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=years, y=[(r.get("net_debt") or 0) / 1e9 for r in rows],
                         name="Net debt", marker_color="#bc8cff"))
    fig.add_trace(go.Bar(x=years, y=[(r.get("ebitda") or 0) / 1e9 for r in rows],
                         name="EBITDA", marker_color="#2ebd85"))
    fig.update_layout(barmode="group")
    fig.update_yaxes(tickprefix="$", ticksuffix="B")
    return _dark_layout(fig, 300)


def payout_figure(rows: list[dict[str, Any]]) -> go.Figure:
    years = [f"FY{r['fiscal_year']}" for r in rows]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=years, y=[(r.get("dividends_paid") or 0) / 1e9 for r in rows],
                         name="Dividends", marker_color="#d29922"))
    fig.add_trace(go.Bar(x=years, y=[(r.get("buybacks") or 0) / 1e9 for r in rows],
                         name="Share buybacks", marker_color="#6aa8ff"))
    fig.update_layout(barmode="stack")
    fig.update_yaxes(tickprefix="$", ticksuffix="B")
    return _dark_layout(fig, 300)


def country_map(counts: dict[str, int], iso3: dict[str, str], names: dict[str, str]) -> go.Figure:
    """Supplier countries on a world map (color intensity = count)."""
    known = {c: n for c, n in counts.items() if c in iso3}
    fig = go.Figure(go.Choropleth(
        locations=[iso3[c] for c in known], z=list(known.values()),
        text=[names.get(c, c) for c in known],
        colorscale=[[0, "#1f3b57"], [1, "#6aa8ff"]], showscale=False,
        marker_line_color=CANVAS_BG,
        hovertemplate="%{text}: %{z}<extra></extra>",
    ))
    # fitbounds crops the map to countries with suppliers: on the whole world
    # Taiwan showed up as a single dot (QA 2026-10-12).
    fig.update_geos(bgcolor=CANVAS_BG, showcountries=True, countrycolor=GRID,
                    showcoastlines=False, showland=True, landcolor="#10141b",
                    showframe=False, projection_type="natural earth",
                    fitbounds="locations" if known else False)
    fig.update_layout(height=320, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor=CANVAS_BG)
    return fig


def margin_chain_figure(groups: list[tuple[str, list[dict[str, Any]]]]) -> go.Figure:
    """Operating margins along the chain by group, left to right (suppliers -> customers)."""
    colors = {"Suppliers": "#2ebd85", "Selected": HIGHLIGHT, "Customers": "#6aa8ff"}
    fig = go.Figure()
    for group, rows in groups:
        shown = [r for r in rows if r.get("operating_margin") is not None]
        fig.add_trace(go.Bar(
            x=[f"{r['ticker']}" for r in shown], y=[r["operating_margin"] * 100 for r in shown],
            name=group, marker_color=colors.get(group, MUTED),
            hovertemplate="%{x}: %{y:.1f}%<extra>" + group + "</extra>",
        ))
    fig.add_hline(y=0, line=dict(color=MUTED, width=1))
    fig.update_yaxes(ticksuffix="%", side="left")
    return _dark_layout(fig, 340)


def dcf_value(fcf: float, growth: float, years: int, terminal_growth: float,
              discount: float, net_debt: float, shares: float) -> dict[str, float] | None:
    """Two-stage DCF: `years` years of growth, then perpetual growth.

    Returns enterprise value, equity value and value per share.
    """
    if discount <= terminal_growth or shares <= 0:
        return None
    pv, flow = 0.0, fcf
    for year in range(1, years + 1):
        flow *= 1 + growth
        pv += flow / (1 + discount) ** year
    terminal = flow * (1 + terminal_growth) / (discount - terminal_growth)
    pv_terminal = terminal / (1 + discount) ** years
    enterprise = pv + pv_terminal
    equity = enterprise - net_debt
    return {"enterprise": enterprise, "equity": equity, "per_share": equity / shares,
            "terminal_share": pv_terminal / enterprise if enterprise else 0.0}
