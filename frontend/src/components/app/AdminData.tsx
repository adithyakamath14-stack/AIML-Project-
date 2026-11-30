import { useEffect, useRef, useState } from "react";
import { api, errorText, shortDate, type AdminOwner, type DataTableName, type OwnerData } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Card, DataTable, ErrorNote } from "./shared";

const TABLES: { key: DataTableName; label: string }[] = [
  { key: "sales", label: "Sales" },
  { key: "returns", label: "Returns" },
  { key: "products", label: "Products" },
];
const ACTION = "min-h-11 rounded-full px-3 font-semibold underline-offset-2 hover:underline disabled:opacity-40 disabled:hover:no-underline";
const joined = (value: string) => new Date(value).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

function Table({ columns, children }: { columns: string[]; children: React.ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-(color:--brand-ink)/10">
      <table className="w-full text-left text-sm">
        <thead className="bg-(color:--brand-bg)">
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">{column}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

const ROW = "border-t border-(color:--brand-ink)/10";
const CELL = "whitespace-nowrap px-3 py-2 tabular-nums";

/** The newest shop accounts, newest first. */
export function NewOwners({ owners }: { owners: AdminOwner[] }) {
  const newest = [...owners].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 5);
  return (
    <Card title="Recently added shops">
      {newest.length === 0 ? (
        <p className="text-sm text-(color:--brand-ink)/65">No shops yet. Each shop appears here after its owner creates an account.</p>
      ) : (
        <Table columns={["Joined", "Shop", "Email", "Data uploaded"]}>
          {newest.map((owner) => (
            <tr key={owner.id} className={ROW}>
              <td className={CELL}>{joined(owner.created_at)}</td>
              <td className={cn(CELL, "font-medium")}>{owner.shop_name}</td>
              <td className={CELL}>{owner.email}</td>
              <td className={CELL}>{owner.uploaded_at ? shortDate(owner.uploaded_at) : "Not yet"}</td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

/** One line per uploaded file, with a button to open its rows. */
export function ShopDatasets({ owners, onView }: { owners: AdminOwner[]; onView: (ownerId: number) => void }) {
  const withData = owners.filter((owner) => owner.stats);
  return (
    <Card title="Shop datasets">
      {withData.length === 0 ? (
        <p className="text-sm text-(color:--brand-ink)/65">No files yet. A dataset appears here after a shop owner imports a CSV file.</p>
      ) : (
        <Table columns={["Shop", "File", "Uploaded", "Sales", "Returns", "Products", "Skipped", "Dates covered", "Actions"]}>
          {withData.map((owner) => (
            <tr key={owner.id} className={ROW}>
              <td className={cn(CELL, "font-medium")}>{owner.shop_name}</td>
              <td className="max-w-48 truncate px-3 py-2">{owner.file_name}</td>
              <td className={CELL}>{shortDate(owner.uploaded_at)}</td>
              <td className={CELL}>{owner.stats!.rows_sales.toLocaleString()}</td>
              <td className={CELL}>{owner.stats!.rows_returns.toLocaleString()}</td>
              <td className={CELL}>{owner.stats!.rows_products.toLocaleString()}</td>
              <td className={CELL}>{owner.stats!.rows_skipped.toLocaleString()}</td>
              <td className={CELL}>{owner.stats!.date_min} to {owner.stats!.date_max}</td>
              <td className="whitespace-nowrap px-3 py-1">
                <button type="button" onClick={() => onView(owner.id)} className={ACTION}>View data</button>
              </td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

/** The rows of one shop's data, 50 at a time. */
export function DataBrowser({ ownerId, onClose }: { ownerId: number; onClose: () => void }) {
  const [table, setTable] = useState<DataTableName>("sales");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<OwnerData | null>(null);
  const [error, setError] = useState("");
  const top = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setTable("sales");
    setOffset(0);
    top.current?.scrollIntoView({ block: "start" });
  }, [ownerId]);

  useEffect(() => {
    let current = true;
    setError("");
    api<OwnerData>(`/api/admin/owners/${ownerId}/data?table=${table}&offset=${offset}`)
      .then((next) => current && setData(next))
      .catch((failure) => current && setError(errorText(failure)));
    return () => {
      current = false;
    };
  }, [ownerId, table, offset]);

  const shown = data && data.owner.id === ownerId && data.table === table ? data : null;
  const last = shown ? Math.min(shown.offset + shown.rows.length, shown.total) : 0;

  return (
    <div ref={top} className="scroll-mt-20">
      <Card
        title={data && data.owner.id === ownerId ? `Data: ${data.owner.shop_name}` : "Data"}
        action={<button type="button" onClick={onClose} className="min-h-11 px-2 text-sm font-semibold underline underline-offset-2">Close</button>}
      >
        <div role="group" aria-label="Which data to show" className="mb-3 flex flex-wrap gap-2">
          {TABLES.map((item) => (
            <button
              key={item.key}
              type="button"
              aria-pressed={table === item.key}
              onClick={() => {
                setTable(item.key);
                setOffset(0);
              }}
              className={cn("min-h-11 rounded-full border border-(color:--brand-ink)/20 px-4 text-sm font-semibold", table === item.key ? "bg-(color:--brand-ink) text-white" : "hover:bg-(color:--brand-bg)")}
            >
              {item.label}
            </button>
          ))}
        </div>
        <ErrorNote text={error} />
        {!shown && !error && <p role="status" className="text-sm">Loading...</p>}
        {shown && (
          <>
            <p className="mb-3 text-sm text-(color:--brand-ink)/65">
              {shown.file_name}. {shown.total === 0 ? `This file has no ${table}.` : `Rows ${(shown.offset + 1).toLocaleString()} to ${last.toLocaleString()} of ${shown.total.toLocaleString()}${table === "products" ? "" : ", newest first"}.`}
            </p>
            {shown.rows.length > 0 && (
              <div className="max-h-96 overflow-y-auto">
                <DataTable columns={shown.columns} rows={shown.rows} />
              </div>
            )}
            <div className="mt-3 flex gap-2 text-sm">
              <button type="button" disabled={shown.offset === 0} onClick={() => setOffset(Math.max(0, shown.offset - shown.page_size))} className={ACTION}>Show newer rows</button>
              <button type="button" disabled={last >= shown.total} onClick={() => setOffset(shown.offset + shown.page_size)} className={ACTION}>Show more rows</button>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
