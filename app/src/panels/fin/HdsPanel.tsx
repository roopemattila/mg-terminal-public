// HDS: institutional holders from 13F data (formerly ui/views/hds.py).
import { usePanelTicker } from "../common";
import { Empty, FinBody, Note, QueryState, Stat, StatGrid, TableBox, type FinPanelProps } from "./ui";
import { useHds } from "@/api/fin";
import { DataTable, type Column } from "@/components/DataTable";
import { formatMoney, formatNumber, formatPct } from "@/lib/format";
import { fmtDate } from "@/lib/utils";

const COLUMNS: Column[] = [
  { key: "rank", label: "#", format: "int", width: 60 },
  { key: "manager", label: "Manager", flex: 3 },
  { key: "value", label: "Value", format: "money" },
  { key: "shares", label: "Shares", format: "int" },
  { key: "share_of_shares", label: "% of shares", format: "pct" },
  { key: "share_of_institutions", label: "% of institutions", format: "pct" },
];

export function HdsPanel(props: FinPanelProps) {
  const ticker = usePanelTicker(props.params);
  const query = useHds(ticker);
  return (
    <FinBody>
      <QueryState query={query} rows={6}>
        {(d) =>
          !d.summary ? (
            <Empty>{d.message}</Empty>
          ) : (
            <>
              <StatGrid min={160}>
                <Stat label="Institutional holders" value={formatNumber(d.summary.holders)} />
                <Stat label="Total value of holdings" value={formatMoney(d.summary.total_value)} />
                {d.summary.share_of_cap !== null && (
                  <Stat
                    label="Share of market cap"
                    value={formatPct(d.summary.share_of_cap)}
                    title="Combined holdings of 13F filers relative to the current market cap. Values are at period-end prices, so the comparison is indicative."
                  />
                )}
              </StatGrid>
              <TableBox share={78} min={240}>
                <DataTable rows={d.rows} columns={COLUMNS} />
              </TableBox>
              <Note>
                Period {fmtDate(d.period)}. Source: SEC Form 13F dataset: asset managers with over $100M
                report their holdings with a 45-day delay. Options and amendments are not included.
              </Note>
            </>
          )
        }
      </QueryState>
    </FinBody>
  );
}
