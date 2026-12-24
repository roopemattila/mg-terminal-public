// ECharts chart with the app theme. All phase 1 charts use
// this so colours, fonts and tooltips are consistent. The chart adapts
// to the panel size (ResizeObserver).
import { useEffect, useRef } from "react";
import * as echarts from "echarts";

export const CHART_COLORS = ["#65b2f1", "#d79f4c", "#66c189", "#b699eb", "#e38ab5", "#25c2c2", "#eb9070", "#9aa3ae"];
export const CHART_UP = "#5ec386";
export const CHART_DOWN = "#ea6a64";

const AXIS = {
  axisLine: { lineStyle: { color: "#1c2128" } },
  axisTick: { lineStyle: { color: "#1c2128" } },
  axisLabel: { color: "#9aa3ae", fontSize: 11, fontFamily: "IBM Plex Mono, monospace" },
  splitLine: { lineStyle: { color: "#161b21" } },
  nameTextStyle: { color: "#6b7480", fontSize: 11 },
};

echarts.registerTheme("mgt", {
  color: CHART_COLORS,
  backgroundColor: "transparent",
  textStyle: { fontFamily: "IBM Plex Sans, Segoe UI, sans-serif", color: "#e4e7eb" },
  categoryAxis: AXIS,
  valueAxis: AXIS,
  timeAxis: AXIS,
  logAxis: AXIS,
  legend: { textStyle: { color: "#9aa3ae", fontSize: 11 }, icon: "roundRect", itemWidth: 10, itemHeight: 10 },
  tooltip: {
    backgroundColor: "#13171c",
    borderColor: "#2a3038",
    textStyle: { color: "#e4e7eb", fontSize: 12 },
    extraCssText: "box-shadow:0 8px 24px rgba(0,0,0,.5);border-radius:6px;",
  },
  grid: { left: 8, right: 12, top: 28, bottom: 8, containLabel: true },
});

export interface EChartProps {
  option: echarts.EChartsCoreOption;
  className?: string;
  /** A clicked series point (e.g. a company ticker from the map). */
  onClick?: (params: echarts.ECElementEvent) => void;
}

export function EChart({ option, className, onClick }: EChartProps) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const clickRef = useRef(onClick);
  clickRef.current = onClick;

  useEffect(() => {
    if (!host.current) return;
    const instance = echarts.init(host.current, "mgt", { renderer: "canvas" });
    chart.current = instance;
    instance.on("click", (p) => clickRef.current?.(p as echarts.ECElementEvent));
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(host.current);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true });
  }, [option]);

  // Minimum height: a flex container child's percentage height can end up 0 px,
  // making the chart invisible (the market map was empty).
  return <div ref={host} className={className ?? "h-full min-h-[220px] w-full"} />;
}
