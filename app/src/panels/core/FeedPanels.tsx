import type { IDockviewPanelProps } from "dockview-react";
import { ExternalLink } from "lucide-react";

import { useFilings, useNews } from "@/api/hooks";
import { cn, fmtDate, fmtDateTime } from "@/lib/utils";
import type { PanelParams } from "@/workspace/links";
import { ErrorNote, Loading, PanelBody, usePanelTicker } from "../common";

export function NewsPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useNews(ticker);
  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={6} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : data.length === 0 ? (
        <p className="text-[12px] text-faint">No news.</p>
      ) : (
        <ul className="divide-y divide-border">
          {data.map((n) => (
            <li key={n.url} className="py-2.5 first:pt-0">
              <a
                href={n.url}
                target="_blank"
                rel="noreferrer"
                className="group/news block text-[13px] leading-snug text-ink hover:text-link"
              >
                {n.title}
                <ExternalLink size={11} className="ml-1 inline opacity-0 group-hover/news:opacity-60" />
              </a>
              <div className="mt-1 text-[11px] text-faint">
                {n.publisher} · {fmtDateTime(n.published)}
              </div>
            </li>
          ))}
        </ul>
      )}
    </PanelBody>
  );
}

export function FilingsPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const ticker = usePanelTicker(params);
  const { data, error, isPending } = useFilings(ticker);
  return (
    <PanelBody>
      {isPending ? (
        <Loading rows={6} />
      ) : error ? (
        <ErrorNote error={error} />
      ) : data.length === 0 ? (
        <p className="text-[12px] text-faint">No 8-K filings.</p>
      ) : (
        <ul className="divide-y divide-border">
          {data.map((f) => (
            <li key={f.url + f.date} className="flex items-start justify-between gap-3 py-2.5 first:pt-0">
              <div className="min-w-0">
                <div className="flex flex-wrap gap-1">
                  {f.labels.map((l) => (
                    <span
                      key={l}
                      className={cn(
                        "rounded border px-1.5 py-px text-[10.5px] font-medium",
                        f.important
                          ? "border-accent/35 bg-accent/10 text-accent"
                          : "border-border bg-surface-2 text-muted",
                      )}
                    >
                      {l}
                    </span>
                  ))}
                </div>
                <div className="num mt-1 text-[11px] text-faint">
                  {fmtDate(f.date)} · {f.form}
                </div>
              </div>
              <a
                href={f.url}
                target="_blank"
                rel="noreferrer"
                className="shrink-0 text-[11.5px] text-link hover:underline"
              >
                Open
              </a>
            </li>
          ))}
        </ul>
      )}
    </PanelBody>
  );
}
