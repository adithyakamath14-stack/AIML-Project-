import { useEffect, useState, type FormEvent } from "react";
import { Download } from "lucide-react";
import { api, errorText, type AdminOwner, type DatabasePage, type DatabaseTable } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Card, DataTable, ErrorNote } from "./shared";

const TABLES: { key: DatabaseTable; label: string; dated: string }[] = [
  { key: "activity", label: "Activity log", dated: "activity" },
  { key: "owners", label: "Shop summary", dated: "joined" },
];
const HEADINGS: Record<string, string> = {
  record_id: "Record",
  time_utc: "Time",
  owner_id: "Owner ID",
  shop_name: "Shop",
  email: "Email",
  activity: "Activity",
  details: "Details",
  question: "Question",
  answer: "Answer",
  sql_query: "SQL",
  joined_utc: "Joined",
  last_login_utc: "Last login",
  logins: "Logins",
  failed_logins: "Failed logins",
  uploads: "Uploads",
  questions: "Questions",
  queries_run: "Queries run",
  errors: "Errors",
  last_activity_utc: "Last activity",
  dataset_file: "Dataset file",
  dataset_uploaded_utc: "Dataset uploaded",
};
const CONTROL = "min-h-11 w-full rounded-lg border border-(color:--brand-ink)/20 bg-white px-3 text-sm";
const PILL = "min-h-11 rounded-full border border-(color:--brand-ink)/20 px-4 text-sm font-semibold";
const LINK = "min-h-11 rounded-full px-3 font-semibold underline-offset-2 hover:underline disabled:opacity-40 disabled:hover:no-underline";

const shown = (column: string, value: string | number | null) => {
  if (value === null) return null;
  if (column.endsWith("_utc")) return new Date(String(value)).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  const text = String(value);
  return text.length > 90 ? `${text.slice(0, 90)}...` : value;
};

/** Midnight at the start of a chosen day on this computer, so "From" and "To" mean local days. */
const dayStart = (day: string, plusDays = 0) => {
  const [year, month, date] = day.split("-").map(Number);
  return new Date(year, month - 1, date + plusDays).toISOString();
};

export function AdminDatabase({ owners, refreshKey }: { owners: AdminOwner[]; refreshKey: number }) {
  const [table, setTable] = useState<DatabaseTable>("activity");
  const [ownerId, setOwnerId] = useState("");
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<DatabasePage | null>(null);
  const [error, setError] = useState("");

  const filters = new URLSearchParams();
  if (ownerId) filters.set("owner_id", ownerId);
  if (search) filters.set("search", search);
  if (from) filters.set("since", dayStart(from));
  if (to) filters.set("until", dayStart(to, 1));
  const query = filters.toString();

  useEffect(() => {
    let current = true;
    setError("");
    api<DatabasePage>(`/api/admin/database/${table}?${query}${query ? "&" : ""}offset=${offset}`)
      .then((next) => current && setPage(next))
      .catch((failure) => current && setError(errorText(failure)));
    return () => {
      current = false;
    };
  }, [table, query, offset, refreshKey]);

  /** Changing a filter always goes back to the first page. */
  const change = (setter: (next: string) => void) => (next: string) => {
    setter(next);
    setOffset(0);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change(setSearch)(typed.trim());
  };
  const clear = () => {
    setOwnerId("");
    setTyped("");
    setSearch("");
    setFrom("");
    setTo("");
    setOffset(0);
  };

  const current = page && page.table === table ? page : null;
  const last = current ? current.offset + current.rows.length : 0;
  const dated = TABLES.find((item) => item.key === table)!.dated;

  return (
    <Card
      title="Activity database"
      action={
        <a href={`/api/admin/database/${table}/export?${query}`} download className="inline-flex min-h-11 items-center gap-2 rounded-full border border-(color:--brand-ink)/20 px-4 text-sm font-semibold hover:bg-(color:--brand-bg)">
          <Download aria-hidden className="size-4" />
          Download CSV
        </a>
      }
    >
      <div role="group" aria-label="Which table to show" className="mb-3 flex flex-wrap gap-2">
        {TABLES.map((item) => (
          <button
            key={item.key}
            type="button"
            aria-pressed={table === item.key}
            onClick={() => {
              setTable(item.key);
              setOffset(0);
            }}
            className={cn(PILL, table === item.key ? "bg-(color:--brand-ink) text-white" : "hover:bg-(color:--brand-bg)")}
          >
            {item.label}
          </button>
        ))}
      </div>

      <form onSubmit={submit} className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <label className="text-sm font-semibold">
          Shop
          <select value={ownerId} onChange={(event) => change(setOwnerId)(event.target.value)} className={cn(CONTROL, "mt-1 font-normal")}>
            <option value="">All shops</option>
            {owners.map((owner) => (
              <option key={owner.id} value={owner.id}>{owner.shop_name} ({owner.email})</option>
            ))}
          </select>
        </label>
        <label className="text-sm font-semibold">
          From ({dated} date)
          <input type="date" value={from} max={to || undefined} onChange={(event) => change(setFrom)(event.target.value)} className={cn(CONTROL, "mt-1 font-normal")} />
        </label>
        <label className="text-sm font-semibold">
          To ({dated} date)
          <input type="date" value={to} min={from || undefined} onChange={(event) => change(setTo)(event.target.value)} className={cn(CONTROL, "mt-1 font-normal")} />
        </label>
        <label className="text-sm font-semibold">
          Search words
          <input type="search" value={typed} maxLength={100} onChange={(event) => setTyped(event.target.value)} className={cn(CONTROL, "mt-1 font-normal")} />
        </label>
        <div className="flex items-end gap-2">
          <button type="submit" className={cn(PILL, "bg-(color:--brand-ink) text-white")}>Search</button>
          <button type="button" onClick={clear} className={cn(PILL, "hover:bg-(color:--brand-bg)")}>Clear filters</button>
        </div>
      </form>

      <ErrorNote text={error} />
      {!current && !error && <p role="status" className="text-sm">Loading...</p>}
      {current && (
        <>
          <p role="status" className="mb-3 text-sm text-(color:--brand-ink)/65">
            {current.total === 0 ? "No records match these filters." : `Records ${(current.offset + 1).toLocaleString()} to ${last.toLocaleString()} of ${current.total.toLocaleString()}.`}
          </p>
          {current.rows.length > 0 && (
            <div className="max-h-96 overflow-y-auto">
              <DataTable columns={current.columns.map((column) => HEADINGS[column] ?? column)} rows={current.rows.map((row) => row.map((value, i) => shown(current.columns[i], value)))} />
            </div>
          )}
          <div className="mt-3 flex gap-2 text-sm">
            <button type="button" disabled={current.offset === 0} onClick={() => setOffset(Math.max(0, current.offset - current.page_size))} className={LINK}>Show previous records</button>
            <button type="button" disabled={last >= current.total} onClick={() => setOffset(current.offset + current.page_size)} className={LINK}>Show next records</button>
          </div>
        </>
      )}
    </Card>
  );
}
