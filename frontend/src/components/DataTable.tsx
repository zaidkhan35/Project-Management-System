import { useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import type {
  ColumnDef,
  SortingState,
  VisibilityState,
  RowSelectionState,
} from "@tanstack/react-table";
import {
  ArrowDownUp,
  ChevronLeft,
  ChevronRight,
  Columns3,
  Download,
  Bookmark,
  Trash2,
} from "lucide-react";
import { csv, storage, remember } from "../lib/utils";
import { EmptyState, SearchBox, useToast } from "./ui";
import type { Row } from "../services/types";
export function DataTable({
  name,
  rows,
  columns,
  bulk,
  emptyAction,
}: {
  name: string;
  rows: Row[];
  columns: ColumnDef<Row, any>[];
  bulk?: (selected: Row[]) => void;
  emptyAction?: React.ReactNode;
}) {
  const displayName = name.replace(/-\d+$/, "");
  const saved = storage<{
    sorting: SortingState;
    visibility: VisibilityState;
    search: string;
  }>(`orbit-view:${name}`, { sorting: [], visibility: {}, search: "" });
  const [sorting, setSorting] = useState<SortingState>(saved.sorting),
    [visibility, setVisibility] = useState<VisibilityState>(saved.visibility),
    [selection, setSelection] = useState<RowSelectionState>({}),
    [search, setSearch] = useState(saved.search);
  const toast = useToast();
  const allColumns: ColumnDef<Row, any>[] = [
    {
      id: "select",
      header: ({ table }) => (
        <input
          type="checkbox"
          aria-label="Select this page"
          checked={table.getIsAllPageRowsSelected()}
          onChange={table.getToggleAllPageRowsSelectedHandler()}
        />
      ),
      cell: ({ row }) => (
        <input
          type="checkbox"
          aria-label={`Select row ${row.index + 1}`}
          checked={row.getIsSelected()}
          onChange={row.getToggleSelectedHandler()}
        />
      ),
      enableHiding: false,
      enableSorting: false,
    },
    ...columns,
  ];
  const table = useReactTable({
    data: rows,
    columns: allColumns,
    getRowId: (row, i) =>
      String(
        row.id ?? row.entry_id ?? row.requirement_id ?? row.revision_id ?? i,
      ),
    state: {
      sorting,
      columnVisibility: visibility,
      rowSelection: selection,
      globalFilter: search,
    },
    onSortingChange: setSorting,
    onColumnVisibilityChange: setVisibility,
    onRowSelectionChange: setSelection,
    onGlobalFilterChange: setSearch,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 8 } },
    enableRowSelection: true,
  });
  const selected = table
    .getFilteredSelectedRowModel()
    .rows.map((r) => r.original);
  return (
    <div className="data-table">
      <div className="table-toolbar">
        <SearchBox
          value={search}
          onChange={setSearch}
          placeholder={`Search ${displayName.toLowerCase()}…`}
        />
        <div className="toolbar-actions">
          <details className="column-picker">
            <summary className="button secondary">
              <Columns3 size={15} />
              Columns
            </summary>
            <div>
              {table
                .getAllLeafColumns()
                .filter((c) => c.getCanHide())
                .map((c) => (
                  <label key={c.id}>
                    <input
                      type="checkbox"
                      checked={c.getIsVisible()}
                      onChange={c.getToggleVisibilityHandler()}
                    />
                    {typeof c.columnDef.header === "string"
                      ? c.columnDef.header
                      : c.id}
                  </label>
                ))}
            </div>
          </details>
          <button
            className="button secondary"
            onClick={() => {
              remember(`orbit-view:${name}`, { sorting, visibility, search });
              toast("View saved on this device.");
            }}
          >
            <Bookmark size={15} />
            Save view
          </button>
        </div>
      </div>
      {selected.length > 0 && (
        <div className="bulk-bar">
          <strong>{selected.length} selected</strong>
          <button
            className="button ghost"
            onClick={() => csv(selected, `${displayName.toLowerCase()}.csv`)}
          >
            <Download size={14} />
            Export selected
          </button>
          {bulk && (
            <button
              className="button ghost danger"
              onClick={() => bulk(selected)}
            >
              <Trash2 size={14} />
              Archive selected
            </button>
          )}
          <button className="button ghost" onClick={() => setSelection({})}>
            Clear
          </button>
        </div>
      )}
      {!rows.length ? (
        <EmptyState
          title={`No ${displayName.toLowerCase()} yet`}
          description="Your records will appear here when they are available."
          action={emptyAction}
        />
      ) : (
        <>
          <div className="table-scroll">
            <table>
              <thead>
                {table.getHeaderGroups().map((g) => (
                  <tr key={g.id}>
                    {g.headers.map((h) => (
                      <th key={h.id}>
                        {h.column.getCanSort() ? (
                          <button onClick={h.column.getToggleSortingHandler()}>
                            {flexRender(
                              h.column.columnDef.header,
                              h.getContext(),
                            )}
                            <ArrowDownUp size={12} />
                            {h.column.getIsSorted() === "asc"
                              ? " ↑"
                              : h.column.getIsSorted() === "desc"
                                ? " ↓"
                                : ""}
                          </button>
                        ) : (
                          flexRender(h.column.columnDef.header, h.getContext())
                        )}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody>
                {table.getRowModel().rows.map((r) => (
                  <tr key={r.id} data-selected={r.getIsSelected()}>
                    {r.getVisibleCells().map((c) => (
                      <td key={c.id}>
                        {flexRender(c.column.columnDef.cell, c.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!table.getFilteredRowModel().rows.length && (
            <EmptyState
              title="No matches"
              description="Try another search or clear your filters."
            />
          )}
          <div className="table-footer">
            <span>
              {table.getFilteredRowModel().rows.length} records ·{" "}
              {selected.length} selected
            </span>
            <div>
              <label className="sr-only" htmlFor={`size-${name}`}>
                Rows per page
              </label>
              <select
                id={`size-${name}`}
                value={table.getState().pagination.pageSize}
                onChange={(e) => table.setPageSize(Number(e.target.value))}
              >
                {[8, 20, 50].map((n) => (
                  <option value={n} key={n}>
                    {n} / page
                  </option>
                ))}
              </select>
              <button
                className="icon-button"
                aria-label="Previous page"
                disabled={!table.getCanPreviousPage()}
                onClick={() => table.previousPage()}
              >
                <ChevronLeft size={17} />
              </button>
              <span>
                Page {table.getState().pagination.pageIndex + 1} of{" "}
                {Math.max(1, table.getPageCount())}
              </span>
              <button
                className="icon-button"
                aria-label="Next page"
                disabled={!table.getCanNextPage()}
                onClick={() => table.nextPage()}
              >
                <ChevronRight size={17} />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
