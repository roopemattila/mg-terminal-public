"""TradingView chart for the company page (free Advanced Chart widget).

The widget is loaded from TradingView's servers in the browser, so it needs
a network connection. Free use requires the widget's own logo and link.
"""

from __future__ import annotations

import html
import json

# SEC exchange name -> TradingView exchange code.
EXCHANGES = {
    "nasdaq": "NASDAQ",
    "nyse": "NYSE",
    "nyse american": "AMEX",
    "nyse mkt": "AMEX",
    "amex": "AMEX",
    "nyse arca": "AMEX",
    "cboe": "CBOE",
    "otc": "OTC",
}


def tv_symbol(ticker: str, exchanges: list[str] | None = None) -> str:
    """'BRK-B' + ['NYSE'] -> 'NYSE:BRK.B'. Without an exchange, just the ticker.

    TradingView uses a dot for share classes (BRK.B), SEC and Yahoo a hyphen.
    """
    symbol = ticker.upper().replace("-", ".")
    for exchange in exchanges or []:
        prefix = EXCHANGES.get(exchange.strip().lower())
        if prefix:
            return f"{prefix}:{symbol}"
    return symbol


def tradingview_html(symbol: str, *, height: int = 560, interval: str = "D") -> str:
    """Embeddable Advanced Chart widget with a dark theme."""
    # autosize sizes the chart to its container. In an embedding frame
    # html/body are not full height, and the chart ended up ~100 px tall:
    # so html, body and the container get 100% height below. (A fixed
    # "width": "100%" + "height" stopped the data from loading at all.)
    config = {
        "autosize": True,
        "symbol": symbol,
        "interval": interval,
        "timezone": "America/New_York",
        "theme": "dark",
        "style": "1",
        "locale": "en",
        "backgroundColor": "#0a0d12",
        "gridColor": "rgba(33, 38, 45, 1)",
        "allow_symbol_change": False,
        "hide_side_toolbar": False,
        "withdateranges": True,
        "details": False,
        "calendar": False,
        "support_host": "https://www.tradingview.com",
    }
    return f"""
<style>
  html, body {{ margin: 0; padding: 0; height: 100%; background: #0a0d12; overflow: hidden; }}
  .tradingview-widget-container {{ height: 100%; width: 100%; }}
  .tradingview-widget-container__widget {{ height: calc(100% - 20px); width: 100%; }}
</style>
<div class="tradingview-widget-container" style="height:{height}px">
  <div class="tradingview-widget-container__widget"></div>
  <div class="tradingview-widget-copyright" style="font:11px sans-serif;color:#8a94a6;height:20px;line-height:20px">
    <a href="https://www.tradingview.com/symbols/{html.escape(symbol.replace(':', '-'))}/"
       rel="noopener nofollow" target="_blank" style="color:#6aa8ff">{html.escape(symbol)}</a>
    · TradingView
  </div>
  <script type="text/javascript"
    src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" async>
  {json.dumps(config)}
  </script>
</div>
"""
