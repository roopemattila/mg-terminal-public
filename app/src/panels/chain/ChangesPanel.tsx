import type { IDockviewPanelProps } from "dockview-react";

import { useChanges, type ChangeItem } from "@/api/chain";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, SectionLabel, setPanelTicker, usePanelTicker } from "../common";
import { Empty, Note, Stat, Stats } from "./ui";

/** Changes: counterparties that appeared or disappeared compared with the previous 10-K. */
export function ChangesPanel({ params, api }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useChanges(ticker);
  if (isPending) return <PanelBody><Loading rows={6} /></PanelBody>;
  if (error) return <PanelBody><ErrorNote error={error} /></PanelBody>;

  const List = ({ items, tone }: { items: ChangeItem[]; tone: "up" | "down" }) =>
    items.length === 0 ? (
      <Empty>No changes.</Empty>
    ) : (
      <ul className="divide-y divide-border">
        {items.map((c) => (
          <li key={`${c.type}-${c.target}`} className="py-2 first:pt-0" title={c.evidence}>
            <div className="flex items-center gap-2">
              <span className={cn("num text-[13px] font-semibold", tone === "up" ? "text-up" : "text-down")}>
                {tone === "up" ? "+" : "−"}
              </span>
              {c.ticker ? (
                <button type="button" onClick={() => setPanelTicker(params, api, c.ticker!)}
                  className="text-[12.5px] font-medium text-ink hover:text-accent">
                  {c.target}
                </button>
              ) : (
                <span className="text-[12.5px] text-ink">{c.target}</span>
              )}
              <span className="text-[11px] text-faint">{c.type_label}</span>
              {c.share_pct != null && <span className="num ml-auto text-[11.5px] text-muted">{c.share_pct} %</span>}
            </div>
            <p className="mt-0.5 line-clamp-2 text-[11px] leading-snug text-faint">{c.evidence}</p>
          </li>
        ))}
      </ul>
    );

  return (
    <PanelBody>
      {data.note ? (
        <Empty>{data.note}{data.years.length ? ` Years in the database: ${data.years.join(", ")}.` : ""}</Empty>
      ) : (
        <>
          <Stats>
            <Stat label="Comparison" value={`FY${data.previous_year} → FY${data.latest_year}`} />
            <Stat label="New" value={data.added.length} tone="text-up" />
            <Stat label="Removed" value={data.removed.length} tone="text-down" />
            <Stat label="Unchanged" value={data.kept} />
          </Stats>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <div>
              <SectionLabel>New counterparties</SectionLabel>
              <List items={data.added} tone="up" />
            </div>
            <div>
              <SectionLabel>Removed counterparties</SectionLabel>
              <List items={data.removed} tone="down" />
            </div>
          </div>
          <Note>Comparison between read 10-K filings; subsidiaries are not included. Removed can also mean the filing no longer names the counterparty.</Note>
        </>
      )}
    </PanelBody>
  );
}
