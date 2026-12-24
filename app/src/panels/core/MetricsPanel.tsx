import type { IDockviewPanelProps } from "dockview-react";

import { useMetrics } from "@/api/hooks";
import type { MetricItem } from "@/api/types";
import { cn } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, SectionLabel, SourceErrors, usePanelTicker } from "../common";

function deltaTone(delta: string): string {
  const t = delta.trim();
  if (/^[-–−]/.test(t) || /\blasku\b/.test(t)) return "text-down bg-down/10";
  if (/^\+|\bkorotus\b|^\d/.test(t)) return "text-up bg-up/10";
  return "text-muted bg-surface-2";
}

function Tile({ item }: { item: MetricItem }) {
  return (
    <div className="flex min-w-0 flex-col justify-start rounded-lg border border-border bg-surface px-3 py-2.5">
      <div className="truncate text-[10px] font-semibold uppercase tracking-[0.1em] text-faint">{item.label}</div>
      <div
        className={cn("num mt-1 font-medium text-ink", item.text.length > 14 ? "text-[13px] leading-snug" : "truncate text-[17px]")}
        title={item.text}
      >
        {item.text}
      </div>
      {item.delta && (
        <div className={cn("num mt-1.5 w-fit max-w-full truncate rounded px-1.5 py-0.5 text-[10.5px]", deltaTone(item.delta))}>
          {item.delta}
        </div>
      )}
    </div>
  );
}

export function MetricsPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useMetrics(ticker);

  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={5} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : (
        <div className="space-y-4">
          <section>
            <SectionLabel>Financials</SectionLabel>
            <div className="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-2">
              {data.metrics.map((m) => (
                <Tile key={m.label} item={m} />
              ))}
            </div>
          </section>
          <section>
            <SectionLabel>Events and expectations</SectionLabel>
            <div className="grid grid-cols-[repeat(auto-fill,minmax(190px,1fr))] gap-2">
              {data.events.map((m) => (
                <Tile key={m.label} item={m} />
              ))}
            </div>
          </section>
          <SourceErrors errors={data.errors} />
        </div>
      )}
    </PanelBody>
  );
}
