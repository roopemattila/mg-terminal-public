import { useMemo } from "react";
import type { IDockviewPanelProps } from "dockview-react";
import type { Options } from "vis-network/standalone";

import { useTheme, type ThemeMember, type ThemeView } from "@/api/chain";
import { DataTable, type Column } from "@/components/DataTable";
import { CHART_COLORS, EChart } from "@/components/EChart";
import { formatMoney, formatPct } from "@/lib/format";
import { fmtDate } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, SectionLabel, SourceErrors, setPanelTicker } from "../common";
import { Toggle } from "./GraphPanel";
import { RELATION_COLORS, RELATION_LABEL, THEME_OPTIONS, themeEdges, themeNodes } from "./graph";
import { VisNetwork, type Hover } from "./VisNetwork";
import { Empty, Note, Stat, Stats } from "./ui";

const COLUMNS: Column[] = [
  { key: "ticker", label: "Company", width: 80 },
  { key: "name", label: "Name", flex: 2 },
  { key: "role", label: "Role", flex: 2 },
  { key: "market_cap", label: "Market cap", format: "money", width: 120 },
  { key: "return_1y", label: "1Y return", format: "pct", tone: true, width: 100 },
];

const CAP = "cap-weighted";

function indexOption(theme: ThemeView) {
  const names = Object.keys(theme.index);
  return {
    tooltip: {
      trigger: "axis",
      valueFormatter: (v: number) => (typeof v === "number" ? v.toFixed(1) : "–"),
    },
    legend: { top: 0, left: 0 },
    grid: { left: 8, right: 12, top: 30, bottom: 8, containLabel: true },
    xAxis: { type: "time" },
    yAxis: { type: "value", scale: true },
    series: names.map((name, i) => ({
      name,
      type: "line",
      showSymbol: false,
      data: theme.index[name],
      lineStyle: { width: name === CAP ? 2.6 : 1.4 },
      color: name === CAP ? "#f5a623" : CHART_COLORS[i === 0 ? 0 : i + 1],
      z: name === CAP ? 3 : 2,
      markLine:
        i === 0
          ? { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: "#5d6779", type: "dotted" }, data: [{ yAxis: 100 }] }
          : undefined,
    })),
  };
}

/** Themes (formerly ui/views/themes.py): theme network, theme index vs S&P 500 and members. */
export function ThemesPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const name = typeof params.theme === "string" ? params.theme : undefined;
  const competitors = typeof params.competitors === "boolean" ? params.competitors : undefined;
  const { data, error, isPending, isFetching } = useTheme(name, competitors);
  const theme = data?.theme ?? null;

  const set = (patch: Record<string, unknown>) => api.updateParameters({ ...params, ...patch });
  const nodes = useMemo(() => (theme ? themeNodes(theme.nodes) : []), [theme]);
  const edges = useMemo(() => (theme ? themeEdges(theme.edges) : []), [theme]);
  const option = useMemo(() => (theme ? indexOption(theme) : null), [theme]);
  const byId = useMemo(() => new Map((theme?.nodes ?? []).map((n) => [n.id, n])), [theme]);
  const edgeById = useMemo(() => new Map((theme?.edges ?? []).map((e) => [e.id, e])), [theme]);

  const hint = (h: Hover) => {
    if (h.kind === "node") {
      const n = byId.get(h.id);
      if (!n) return null;
      return `${n.name}\n${n.role}${n.market_cap ? `\nMarket cap $${formatMoney(n.market_cap)}` : ""}`;
    }
    const e = edgeById.get(h.id);
    return e ? `${RELATION_LABEL[e.type] ?? e.type}: ${e.evidence}` : null;
  };
  const open = (id: string) => {
    const t = byId.get(id)?.ticker;
    if (t) setPanelTicker(params, api, t);
  };

  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={5} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : !theme ? (
        <Empty>No themes found in data/themes.csv.</Empty>
      ) : (
        <div className="@container space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={theme.name}
              onChange={(e) => set({ theme: e.target.value })}
              className="max-w-full min-w-0 rounded border border-border bg-surface px-1.5 py-0.5 text-[12px] text-ink outline-none"
            >
              {theme.themes.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
            <Toggle on={theme.competitors} onChange={(v) => set({ competitors: v })} label="competitor links" />
            {isFetching && <span className="text-[11px] text-faint">updating...</span>}
          </div>
          <p className="text-[11.5px] leading-snug text-muted">{theme.description}</p>
          <Stats>
            <Stat label="Members" value={theme.summary.members} />
            <Stat label="Total market cap" value={formatMoney(theme.summary.market_cap)} />
            <Stat label="1Y (cap-weighted)" value={formatPct(theme.summary.return_cap)} />
            <Stat label="1Y (equal-weighted)" value={formatPct(theme.summary.return_equal)} />
          </Stats>
          <div className="grid grid-cols-1 gap-3 @3xl:grid-cols-5">
            <section className="@3xl:col-span-3">
              <SectionLabel>Theme network</SectionLabel>
              <div className="h-[380px] overflow-hidden rounded-md border border-border">
                <VisNetwork nodes={nodes} edges={edges} options={THEME_OPTIONS as Options} hint={hint} onDoubleClick={open} />
              </div>
              <div className="mt-1.5 flex flex-wrap gap-x-2.5 gap-y-0.5 text-[10.5px] text-muted">
                {(
                  [
                    ["supplier", "supplier → buyer"],
                    ["customer", "seller → customer"],
                    ["competitor", "competitor (dashed)"],
                    ["investment", "stake"],
                    ["owner", "owner"],
                  ] as const
                ).map(([k, label]) => (
                  <span key={k} className="flex items-center gap-1">
                    <span className="h-[3px] w-3 rounded" style={{ background: RELATION_COLORS[k] }} />
                    {label}
                  </span>
                ))}
              </div>
              <Note>
                {theme.summary.edges} relationships between members, of which {theme.summary.commercial} commercial. Box size =
                market cap. Double-click a listed company to open it.
              </Note>
            </section>
            <section className="@3xl:col-span-2">
              <SectionLabel>Theme index vs S&P 500 (1Y)</SectionLabel>
              {option && Object.keys(theme.index).length ? (
                <div className="h-[300px]">
                  <EChart option={option} />
                </div>
              ) : (
                <Empty>No prices available.</Empty>
              )}
              <p className="mt-2 text-[12px] text-muted">
                <span className="font-semibold text-ink">Most central: </span>
                {theme.hubs.length
                  ? theme.hubs.map((h, i) => (
                      <span key={h.id}>
                        {i > 0 && ", "}
                        {h.label} ({h.degree})
                      </span>
                    ))
                  : "–"}
              </p>
              {theme.lonely.length > 0 && <Note>No relationships with other members in the database: {theme.lonely.join(", ")}</Note>}
              {theme.upcoming.length > 0 && (
                <div className="mt-3">
                  <SectionLabel>Upcoming earnings releases</SectionLabel>
                  <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11.5px]">
                    {theme.upcoming.map((u) => (
                      <button key={u.ticker} type="button" onClick={() => setPanelTicker(params, api, u.ticker)} className="hover:text-accent">
                        <span className="num font-semibold text-ink">{u.ticker}</span> <span className="num text-muted">{fmtDate(u.date)}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </section>
          </div>
          <section>
            <SectionLabel>Members</SectionLabel>
            <DataTable<ThemeMember>
              rows={theme.members}
              columns={COLUMNS}
              autoHeightLimit={60}
              onRowClick={(r) => r.ticker && setPanelTicker(params, api, r.ticker)}
            />
          </section>
          <SourceErrors errors={data?.errors} />
        </div>
      )}
    </PanelBody>
  );
}
