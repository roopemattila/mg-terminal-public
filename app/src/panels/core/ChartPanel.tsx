import { useRef } from "react";
import type { IDockviewPanelProps } from "dockview-react";

import { useHeader } from "@/api/hooks";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, usePanelTicker } from "../common";

/**
 * TradingView's Advanced Chart widget in its own frame, as in the
 * old Streamlit version (ui/tradingview.py). Embedded directly in the page, the widget's
 * script looked for its host element, which React had already removed
 * (the double render in development mode), and the data did not load.
 */
function widgetHtml(symbol: string): string {
  const config = {
    autosize: true,
    symbol,
    interval: "D",
    timezone: "America/New_York",
    theme: "dark",
    style: "1",
    locale: "en",
    backgroundColor: "#0a0c0f",
    gridColor: "rgba(26, 32, 43, 1)",
    allow_symbol_change: false,
    hide_side_toolbar: false,
    withdateranges: true,
    details: false,
    calendar: false,
    support_host: "https://www.tradingview.com",
  };
  return `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;padding:0;height:100%;background:#0a0c0f;overflow:hidden}
.tradingview-widget-container,.tradingview-widget-container__widget{height:100%;width:100%}
</style></head><body>
<div class="tradingview-widget-container"><div class="tradingview-widget-container__widget"></div>
<script type="text/javascript" src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" async>
${JSON.stringify(config).replace(/</g, "\\u003c")}
</script></div></body></html>`;
}

export function ChartPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useHeader(ticker);
  const frame = useRef<HTMLIFrameElement>(null);

  // On load the widget takes keyboard focus, so a typed
  // ticker went to the chart instead of the command line. Focus is returned to the page
  // for a few seconds after loading.
  const releaseFocus = () => {
    const until = Date.now() + 4000;
    const tick = () => {
      if (document.activeElement === frame.current) frame.current?.blur();
      if (Date.now() < until) setTimeout(tick, 200);
    };
    tick();
  };

  if (isPending) {
    return (
      <div className="h-full bg-bg p-3">
        <Loading rows={2} />
      </div>
    );
  }
  if (error) {
    return (
      <div className="h-full bg-bg p-3">
        <ErrorNote error={error} />
      </div>
    );
  }
  const symbol = data.tv_symbol || ticker;
  return (
    <iframe
      ref={frame}
      onLoad={releaseFocus}
      key={symbol}
      title={`Price ${symbol}`}
      srcDoc={widgetHtml(symbol)}
      sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"
      className="block h-full w-full border-0 bg-bg"
    />
  );
}
