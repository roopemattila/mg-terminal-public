// AG Grid table with the app theme. The phase 1 tables use this:
// columns are described with the FormatKind type, so sorting uses the raw value
// and display uses the app's number formatting (lib/format.ts).
import { useMemo } from "react";
import {
  AllCommunityModule,
  ModuleRegistry,
  colorSchemeDark,
  themeQuartz,
  type ColDef,
  type RowClickedEvent,
} from "ag-grid-community";
import { AgGridReact } from "ag-grid-react";

import { formatValue, type FormatKind } from "@/lib/format";

ModuleRegistry.registerModules([AllCommunityModule]);

const theme = themeQuartz.withPart(colorSchemeDark).withParams({
  backgroundColor: "#0f1216",
  foregroundColor: "#e4e7eb",
  headerBackgroundColor: "#13171c",
  headerTextColor: "#9aa3ae",
  headerFontSize: 10.5,
  headerFontWeight: 600,
  borderColor: "#1c2128",
  rowBorder: { color: "#161b21" },
  oddRowBackgroundColor: "#0f1216",
  rowHoverColor: "#171c22",
  selectedRowBackgroundColor: "rgba(245,166,35,0.12)",
  accentColor: "#f5a623",
  fontFamily: "IBM Plex Sans, Segoe UI, sans-serif",
  fontSize: 12,
  rowHeight: 30,
  headerHeight: 32,
  wrapperBorderRadius: 0,
  wrapperBorder: false,
  spacing: 6,
});

export interface Column {
  key: string;
  label: string;
  format?: FormatKind;
  /** Colour by the sign of the value (changes, returns). */
  tone?: boolean;
  width?: number;
  flex?: number;
  pinned?: "left" | "right";
}

export interface DataTableProps<T extends Record<string, unknown>> {
  rows: T[];
  columns: Column[];
  onRowClick?: (row: T) => void;
  /** Number of rows after which the table scrolls (otherwise height = content). */
  autoHeightLimit?: number;
  /** Per-row class, e.g. highlighting: (row) => "text-accent". */
  rowClassName?: (row: T) => string | undefined;
}

const NUMERIC: FormatKind[] = ["money", "pct", "multiple", "price", "int", "num"];

export function DataTable<T extends Record<string, unknown>>({
  rows,
  columns,
  onRowClick,
  autoHeightLimit = 0,
  rowClassName,
}: DataTableProps<T>) {
  const columnDefs = useMemo<ColDef<T>[]>(
    () =>
      columns.map((c) => {
        const kind = c.format ?? "text";
        const numeric = NUMERIC.includes(kind);
        return {
          field: c.key as ColDef<T>["field"],
          headerName: c.label,
          width: c.width,
          flex: c.width ? undefined : (c.flex ?? 1),
          minWidth: 70,
          pinned: c.pinned,
          sortable: true,
          resizable: true,
          type: numeric ? "rightAligned" : undefined,
          valueFormatter: (p) => formatValue(p.value, kind),
          cellClass: numeric ? "num" : undefined,
          cellClassRules: c.tone
            ? {
                "text-up": (p) => typeof p.value === "number" && p.value > 0,
                "text-down": (p) => typeof p.value === "number" && p.value < 0,
              }
            : undefined,
          comparator: numeric
            ? (a: unknown, b: unknown) => {
                const x = typeof a === "number" && Number.isFinite(a) ? a : -Infinity;
                const y = typeof b === "number" && Number.isFinite(b) ? b : -Infinity;
                return x === y ? 0 : x < y ? -1 : 1;
              }
            : undefined,
        } satisfies ColDef<T>;
      }),
    [columns],
  );

  const auto = autoHeightLimit > 0 && rows.length <= autoHeightLimit;
  return (
    <div className={auto ? "w-full" : "h-full w-full"}>
      <AgGridReact<T>
        theme={theme}
        rowData={rows}
        columnDefs={columnDefs}
        domLayout={auto ? "autoHeight" : "normal"}
        animateRows={false}
        suppressCellFocus
        onRowClicked={onRowClick ? (e: RowClickedEvent<T>) => e.data && onRowClick(e.data) : undefined}
        getRowClass={(p) =>
          [onRowClick ? "cursor-pointer" : "", p.data && rowClassName ? (rowClassName(p.data) ?? "") : ""].join(" ").trim() ||
          undefined
        }
      />
    </div>
  );
}

