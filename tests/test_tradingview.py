"""TradingView widget symbol and HTML."""

from __future__ import annotations

import json
import re

from mgterminal.ui.tradingview import tradingview_html, tv_symbol


def test_symbol_with_exchange_and_share_class():
    assert tv_symbol("NVDA", ["Nasdaq"]) == "NASDAQ:NVDA"
    assert tv_symbol("BRK-B", ["NYSE"]) == "NYSE:BRK.B"
    assert tv_symbol("XYZ", ["Unknown", "NYSE American"]) == "AMEX:XYZ"
    assert tv_symbol("spcx", None) == "SPCX"


def test_html_carries_config():
    page = tradingview_html("NASDAQ:NVDA", height=500)
    config = json.loads(re.search(r"async>\s*(\{.*?\})\s*</script>", page, re.S).group(1))
    assert config["symbol"] == "NASDAQ:NVDA" and config["theme"] == "dark"
    assert "embed-widget-advanced-chart.js" in page and "height:500px" in page
