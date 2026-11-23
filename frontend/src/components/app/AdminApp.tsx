import { useCallback, useEffect, useState } from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { motion } from "motion/react";
import { api, errorText, shortDate, type AdminEvent, type AdminOwner, type DatasetStats, type SqlRun, type User } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ComparePanel } from "./ComparePanel";
import { AppBanner, AppHeader, Card, DataTable, ErrorNote, riseIn, SqlDetails } from "./shared";

type Counts = { owners: number; datasets: number; questions: number; queries_run: number; refused: number; errors: number };
type OwnerData = { owner: User; file_name: string; stats: DatasetStats; columns: string[]; rows: (string | number | null)[][] };

const TILES: [keyof Counts, string][] = [
  ["owners", "Owners"],
  ["datasets", "Files uploaded"],
  ["questions", "Questions"],
  ["queries_run", "Queries run"],
  ["refused", "Refused"],
  ["errors", "Errors"],
];
const KIND_LABEL: Record<string, string> = {
  signup: "Sign-up",
  login: "Login",
  upload: "Upload",
  question: "Question",
  query_run: "Query run",
  error: "Error",
  admin_view: "Admin view",
  compare: "Comparison",
};

function EventDetail({ event }: { event: AdminEvent }) {
  const d = event.detail;
  const sql = Array.isArray(d.sql) ? (d.sql as SqlRun[]) : [];
  const columns = Array.isArray(d.columns) ? (d.columns as string[]) : [];
  const rows = Array.isArray(d.rows) ? (d.rows as (string | number | null)[][]) : [];
  const suggestions = Array.isArray(d.suggestions) ? (d.suggestions as string[]) : [];
  return (
    <div className="mt-3 space-y-3 border-t border-(color:--brand-ink)/10 pt-3 text-sm">
      {typeof d.question === "string" && <p><strong>Question:</strong> {d.question}</p>}
      {typeof d.route === "string" && (
        <p>
          <strong>Router:</strong> {d.route}, risk {String(d.risk)} (threshold {String(d.threshold)}), result: {String(d.kind)}
        </p>
      )}
      {typeof d.message === "string" && d.message && <p><strong>Reply:</strong> {d.message}</p>}
      {suggestions.length > 0 && <p><strong>Suggested:</strong> {suggestions.join(" | ")}</p>}
      {typeof d.headline === "string" && <p><strong>Answer:</strong> {d.headline}</p>}
      {rows.length > 0 && columns.length > 0 && <DataTable columns={columns} rows={rows} />}
      {sql.length > 0 && <SqlDetails queries={sql} />}
      {typeof d.error === "string" && <p className="break-words font-mono text-xs text-red-800">{d.error}</p>}
    </div>
  );
}

export function AdminApp({ user }: { user: User }) {
  const [counts, setCounts] = useState<Counts | null>(null);
  const [owners, setOwners] = useState<AdminOwner[]>([]);
  const [events, setEvents] = useState<AdminEvent[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [data, setData] = useState<OwnerData | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async (ownerId: number | null) => {
    setBusy(true);
    setError("");
    try {
      const [overview, activity] = await Promise.all([
        api<{ counts: Counts; owners: AdminOwner[] }>("/api/admin/overview"),
        api<{ events: AdminEvent[] }>(`/api/admin/activity?limit=150${ownerId ? `&user_id=${ownerId}` : ""}`),
      ]);
      setCounts(overview.counts);
      setOwners(overview.owners);
      setEvents(activity.events);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    refresh(selected);
  }, [refresh, selected]);

  const viewData = async (ownerId: number) => {
    setError("");
    try {
      setData(await api<OwnerData>(`/api/admin/owners/${ownerId}/data`));
    } catch (failure) {
      setData(null);
      setError(errorText(failure));
    }
  };

  const selectedOwner = owners.find((owner) => owner.id === selected);

  return (
    <div className="min-h-dvh">
      <AppHeader user={user} label="Admin" />
      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <AppBanner
          eyebrow="Admin control room"
          title="What's happening"
          text="Watch shops, questions, answers and errors as they move through StockQL."
          running={busy}
          action={
            <button
              type="button"
              onClick={() => refresh(selected)}
              disabled={busy}
              aria-label="Refresh"
              className="inline-flex size-11 shrink-0 items-center justify-center gap-2 rounded-full border border-white/25 text-sm font-semibold transition-colors hover:bg-white hover:text-(color:--brand-ink) sm:w-auto sm:px-4"
            >
              <RefreshCw aria-hidden className={cn("size-4", busy && "animate-spin motion-reduce:animate-none")} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          }
        />
        <ErrorNote text={error} />

        {counts && (
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {TILES.map(([key, label], i) => (
              <motion.div {...riseIn(i * 0.03)} key={key} className="rounded-xl border border-(color:--brand-ink)/10 bg-white p-4 transition-colors hover:border-(color:--brand-accent)">
                <dt className="text-sm text-(color:--brand-ink)/65">{label}</dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums">{counts[key].toLocaleString()}</dd>
              </motion.div>
            ))}
          </dl>
        )}

        <ComparePanel onCompared={() => refresh(selected)} />

        <Card title="Inventory owners">
          {owners.length === 0 ? (
            <p className="text-sm text-(color:--brand-ink)/65">No shops yet. Each shop appears here after its owner creates an account.</p>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-(color:--brand-ink)/10">
              <table className="w-full text-left text-sm">
                <thead className="bg-(color:--brand-bg)">
                  <tr>
                    {["Shop", "Email", "Last login", "File", "Sales rows", "Questions", "Actions"].map((column) => (
                      <th key={column} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">{column}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {owners.map((owner) => (
                    <tr key={owner.id} className={cn("border-t border-(color:--brand-ink)/10", selected === owner.id && "bg-(color:--brand-accent)/10")}>
                      <td className="whitespace-nowrap px-3 py-2 font-medium">{owner.shop_name}</td>
                      <td className="whitespace-nowrap px-3 py-2">{owner.email}</td>
                      <td className="whitespace-nowrap px-3 py-2">{shortDate(owner.last_login)}</td>
                      <td className="max-w-48 truncate px-3 py-2">{owner.file_name ?? "None"}</td>
                      <td className="px-3 py-2 tabular-nums">{owner.stats ? owner.stats.rows_sales.toLocaleString() : "-"}</td>
                      <td className="px-3 py-2 tabular-nums">{owner.questions}</td>
                      <td className="whitespace-nowrap px-3 py-1">
                        <button type="button" onClick={() => setSelected(selected === owner.id ? null : owner.id)} className="min-h-11 rounded-full px-3 font-semibold underline-offset-2 hover:underline">
                          {selected === owner.id ? "Show all" : "View history"}
                        </button>
                        <button type="button" onClick={() => viewData(owner.id)} disabled={!owner.file_name} className="min-h-11 rounded-full px-3 font-semibold underline-offset-2 hover:underline disabled:opacity-40">
                          View data
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {data && (
          <Card
            title={`${data.owner.shop_name}: latest uploaded sales`}
            action={<button type="button" onClick={() => setData(null)} className="min-h-11 px-2 text-sm font-semibold underline underline-offset-2">Close</button>}
          >
            <p className="mb-3 text-sm text-(color:--brand-ink)/65">
              {data.file_name}, {data.stats.rows_sales.toLocaleString()} sales from {data.stats.date_min} to {data.stats.date_max}. Showing the latest {data.rows.length}.
            </p>
            <div className="max-h-96 overflow-y-auto">
              <DataTable columns={data.columns} rows={data.rows} />
            </div>
          </Card>
        )}

        <Card title={selectedOwner ? `History: ${selectedOwner.shop_name}` : "All activity"}>
          {events.length === 0 ? (
            <p className="text-sm text-(color:--brand-ink)/65">Nothing has happened yet.</p>
          ) : (
            <ul className="space-y-2">
              {events.map((event) => (
                <li key={event.id} className="rounded-lg border border-(color:--brand-ink)/10">
                  <details className="group/event px-3 py-1 open:pb-3">
                    <summary className="flex min-h-11 cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1 py-1 text-sm [&::-webkit-details-marker]:hidden">
                      <span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold", event.kind === "error" ? "bg-red-100 text-red-800" : "bg-(color:--brand-bg)")}>
                        {KIND_LABEL[event.kind] ?? event.kind}
                      </span>
                      <span className="min-w-0 grow basis-40 break-words font-medium">{event.summary}</span>
                      <span className="text-xs text-(color:--brand-ink)/65">{event.shop_name} · {shortDate(event.created_at)}</span>
                      <ChevronDown aria-hidden className="size-4 shrink-0 transition-transform group-open/event:rotate-180 motion-reduce:transition-none" />
                    </summary>
                    <EventDetail event={event} />
                  </details>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </main>
    </div>
  );
}
