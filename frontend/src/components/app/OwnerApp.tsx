import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { CircleAlert, FileUp, Send, Sparkles } from "lucide-react";
import { motion } from "motion/react";
import { api, errorText, shortDate, type AskResult, type Dataset, type QueryAnswer, type UploadPreview, type User } from "@/lib/api";
import { cn } from "@/lib/utils";
import { AppBanner, AppHeader, Card, DataTable, ErrorNote, PrimaryButton, riseIn, SqlDetails } from "./shared";

const ROLE_LABEL: Record<string, string> = {
  date: "Date",
  product: "Product name",
  quantity: "Quantity",
  price: "Selling price",
  code: "Product code",
  invoice: "Invoice / bill no.",
  customer: "Customer",
  country: "Country",
};
const EXAMPLES = ["What sold the most last month?", "Total sales this year", "Which items are not selling?", "How is my shop doing?"];
const selectClass = "mt-1 block h-11 w-full rounded-lg border border-(color:--brand-ink)/25 bg-white px-2 text-sm";

function MapColumns({ preview, onDone, onCancel }: { preview: UploadPreview; onDone: (dataset: Dataset) => void; onCancel: () => void }) {
  const [mapping, setMapping] = useState(preview.mapping);
  const [dayFirst, setDayFirst] = useState(preview.day_first);
  const [currency, setCurrency] = useState(preview.currency);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const missing = preview.required.filter((role) => !mapping[role]);
  const missingText = missing.length ? `Choose a column for: ${missing.map((role) => ROLE_LABEL[role]).join(", ")}.` : "";

  const confirm = async () => {
    if (missing.length) {
      const first = document.getElementById(`map-${missing[0]}`);
      first?.scrollIntoView({ block: "center" });
      first?.focus({ preventScroll: true });
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api<{ dataset: Dataset }>(`/api/owner/upload/${preview.token}/confirm`, { json: { mapping, day_first: dayFirst, currency } });
      onDone(result.dataset);
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm text-(color:--brand-ink)/70">
        Check that each item points to the right column in <strong className="break-all">{preview.file_name}</strong>.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        {[...preview.required, ...preview.optional].map((role) => (
          <label key={role} className="block text-sm font-medium">
            {ROLE_LABEL[role]} {preview.required.includes(role) ? <span className="text-red-700">(required)</span> : <span className="font-normal text-(color:--brand-ink)/60">(optional)</span>}
            <select
              id={`map-${role}`}
              aria-invalid={missing.includes(role)}
              className={cn(selectClass, missing.includes(role) && "border-red-600 ring-1 ring-red-600")}
              value={mapping[role] ?? ""}
              onChange={(e) => setMapping({ ...mapping, [role]: e.target.value || null })}
            >
              <option value="">Not in my file</option>
              {preview.columns.map((column) => (
                <option key={column} value={column}>
                  {column}
                </option>
              ))}
            </select>
          </label>
        ))}
        <label className="block text-sm font-medium">
          Date format
          <select className={selectClass} value={dayFirst ? "day" : "month"} onChange={(e) => setDayFirst(e.target.value === "day")}>
            <option value="day">Day first (31/03)</option>
            <option value="month">Month first (03/31)</option>
          </select>
        </label>
        <label className="block text-sm font-medium">
          Currency
          <select className={selectClass} value={currency} onChange={(e) => setCurrency(e.target.value)}>
            {preview.currencies.map((symbol) => (
              <option key={symbol} value={symbol}>
                {symbol}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div>
        <p className="mb-2 text-sm font-medium">First rows of your file</p>
        <DataTable columns={preview.columns} rows={preview.sample} />
      </div>
      <ErrorNote text={missingText || error} />
      {busy && <p role="status" className="text-sm text-(color:--brand-ink)/70">Large files can take up to a minute. Please keep this page open.</p>}
      <div className="flex flex-col gap-2 sm:flex-row">
        <PrimaryButton type="button" onClick={confirm} disabled={busy}>
          {busy ? "Importing your data..." : "Import my data"}
        </PrimaryButton>
        <button type="button" onClick={onCancel} disabled={busy} className="min-h-11 rounded-full border border-(color:--brand-ink)/20 px-5 font-semibold hover:bg-(color:--brand-bg)">
          Cancel
        </button>
      </div>
    </div>
  );
}

function DataPanel({ dataset, onChange }: { dataset: Dataset | null; onChange: (dataset: Dataset) => void }) {
  const [preview, setPreview] = useState<UploadPreview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const choose = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      setPreview(await api<UploadPreview>("/api/owner/upload", { form }));
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  if (preview) {
    return (
      <Card title="Match your columns">
        <MapColumns
          preview={preview}
          onCancel={() => setPreview(null)}
          onDone={(next) => {
            setPreview(null);
            onChange(next);
          }}
        />
      </Card>
    );
  }
  const stats = dataset?.stats;
  return (
    <Card title="Your data">
      {stats ? (
        <div className="mb-4 space-y-2 text-sm">
          <p className="break-all font-semibold">{dataset.file_name}</p>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-2">
            {[["Sales rows", stats.rows_sales], ["Returns", stats.rows_returns], ["Products", stats.rows_products], ["Rows skipped", stats.rows_skipped]].map(([label, value]) => (
              <div key={label}>
                <dt className="text-xs text-(color:--brand-ink)/65">{label}</dt>
                <dd className="font-bold tabular-nums">{Number(value).toLocaleString()}</dd>
              </div>
            ))}
          </dl>
          <p className="text-xs text-(color:--brand-ink)/65">
            Covers {stats.date_min} to {stats.date_max}. "Today" means {stats.date_max}.
          </p>
          {stats.rows_skipped > 0 && (
            <p className="text-xs text-(color:--brand-ink)/65">
              Skipped: {Object.entries(stats.skipped).map(([reason, n]) => `${n.toLocaleString()} ${reason}`).join(", ")}.
            </p>
          )}
        </div>
      ) : (
        <p className="mb-4 text-sm leading-relaxed text-(color:--brand-ink)/70">
          Upload a CSV of your sales. It needs a date, product, quantity and selling price for each sale.
        </p>
      )}
      <ErrorNote text={error} />
      <label
        className={cn(
          "mt-2 flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-full border border-(color:--brand-ink)/25 px-4 py-2 text-sm font-semibold transition-colors hover:bg-(color:--brand-bg) focus-within:ring-2 focus-within:ring-(color:--brand-accent)",
          busy && "pointer-events-none opacity-50",
        )}
      >
        <FileUp aria-hidden className="size-4" />
        {busy ? "Reading your file..." : stats ? "Replace CSV file" : "Choose CSV file"}
        <input type="file" accept=".csv,text/csv" onChange={choose} disabled={busy} className="sr-only" />
      </label>
    </Card>
  );
}

function AnswerView({ answer }: { answer: QueryAnswer }) {
  return (
    <div className="space-y-4">
      <p className="text-lg font-semibold leading-snug">{answer.headline}</p>
      {answer.rows.length > 0 && <DataTable columns={answer.columns} rows={answer.rows} />}
      <div className="grid gap-4 text-sm md:grid-cols-2">
        <div>
          <h3 className="mb-1 font-semibold">What I used</h3>
          <ul className="list-inside list-disc space-y-1 text-(color:--brand-ink)/70">
            {answer.used.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
        {answer.notes.length > 0 && (
          <div>
            <h3 className="mb-1 font-semibold">Please note</h3>
            <ul className="list-inside list-disc space-y-1 text-(color:--brand-ink)/70">
              {answer.notes.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      <SqlDetails queries={answer.sql} />
    </div>
  );
}

export function OwnerApp({ user }: { user: User }) {
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AskResult | null>(null);
  const [answer, setAnswer] = useState<QueryAnswer | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [history, setHistory] = useState<{ id: number; question: string; created_at: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadHistory = useCallback(() => {
    api<{ events: { id: number; question: string; created_at: string }[] }>("/api/owner/history").then((r) => setHistory(r.events)).catch(() => undefined);
  }, []);

  useEffect(() => {
    api<{ dataset: Dataset | null }>("/api/owner/dataset")
      .then((r) => setDataset(r.dataset))
      .catch((failure) => setError(errorText(failure)))
      .finally(() => setLoaded(true));
    loadHistory();
  }, [loadHistory]);

  const ask = async (text: string) => {
    const clean = text.trim();
    if (!dataset) {
      setError("Upload your CSV file first, then ask your question.");
      return;
    }
    if (!clean) {
      setError("Type a question first.");
      document.getElementById("question")?.focus();
      return;
    }
    setQuestion(clean);
    setBusy(true);
    setError("");
    setResult(null);
    setAnswer(null);
    setActive(null);
    try {
      const next = await api<AskResult>("/api/owner/ask", { json: { question: clean } });
      setResult(next);
      setAnswer(next.answer);
      setActive(next.active);
      loadHistory();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  const pick = async (id: string) => {
    setBusy(true);
    setError("");
    try {
      const next = await api<{ active: string; answer: QueryAnswer }>(`/api/owner/suggestions/${id}/run`, { method: "POST" });
      setActive(next.active);
      setAnswer(next.answer);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-dvh">
      <AppHeader user={user} label="Shop owner" />
      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <AppBanner
          eyebrow="Your shop assistant"
          title={user.shop_name}
          text={dataset ? "Ask in English, Hinglish or Kannada. StockQL answers from your file, and asks you when it isn't sure." : "Upload your sales CSV to start asking questions."}
          running={busy}
        />
        <div className="grid items-start gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
        <div className="min-w-0 space-y-5">
          {loaded && <DataPanel dataset={dataset} onChange={(next) => { setDataset(next); setResult(null); setAnswer(null); }} />}
          {history.length > 0 && (
            <Card title="Your recent questions" className="hidden lg:block">
              <ul className="max-h-72 space-y-1 overflow-y-auto">
                {history.map((item) => (
                  <li key={item.id}>
                    <button type="button" onClick={() => ask(item.question)} disabled={busy || !dataset} className="w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-(color:--brand-bg)">
                      <span className="block truncate">{item.question}</span>
                      <span className="block text-xs text-(color:--brand-ink)/60">{shortDate(item.created_at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>

        <div className="min-w-0 space-y-5">
          <Card>
            <form
              onSubmit={(event: FormEvent) => {
                event.preventDefault();
                ask(question);
              }}
            >
              <label htmlFor="question" className="mb-2 block font-bold">
                Ask about your shop
              </label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <input
                  id="question"
                  value={question}
                  onChange={(e) => {
                    setError("");
                    setQuestion(e.target.value);
                  }}
                  maxLength={300}
                  disabled={!dataset}
                  placeholder={dataset ? "e.g. Pichle mahine sabse zyada kya bika?" : "Upload your CSV first"}
                  className="h-11 w-full min-w-0 shrink-0 rounded-full sm:w-auto sm:flex-1 sm:shrink border border-(color:--brand-ink)/25 px-4 text-base focus:border-(color:--brand-accent) focus:ring-2 focus:ring-(color:--brand-accent)/30 disabled:bg-(color:--brand-bg)"
                />
                <PrimaryButton type="submit" disabled={busy}>
                  <Send aria-hidden className="size-4" />
                  {busy ? "Working..." : "Ask"}
                </PrimaryButton>
              </div>
            </form>
            {dataset && !result && !busy && (
              <div className="mt-3 flex flex-wrap gap-2">
                {EXAMPLES.map((example) => (
                  <button key={example} type="button" onClick={() => ask(example)} className="inline-flex min-h-11 items-center rounded-full border border-(color:--brand-ink)/15 px-3 py-1.5 text-left text-sm transition-colors hover:border-(color:--brand-accent)">
                    {example}
                  </button>
                ))}
              </div>
            )}
            {busy && !result && <p role="status" className="mt-3 text-sm text-(color:--brand-ink)/65">Working on it. The first question after starting the server can take a minute.</p>}
          </Card>

          <ErrorNote text={error} />

          {result?.message && (
            <motion.div {...riseIn()} role="status" className="flex gap-3 rounded-2xl border border-(color:--brand-accent)/50 bg-white p-4">
              <CircleAlert aria-hidden className="mt-0.5 size-5 shrink-0 text-(color:--brand-accent)" />
              <p className="leading-relaxed">{result.message}</p>
            </motion.div>
          )}

          {result && result.suggestions.length > 0 && (
            <section aria-label="Suggested queries">
              <h2 className="mb-2 flex items-center gap-2 font-bold">
                <Sparkles aria-hidden className="size-4 text-(color:--brand-accent)" />
                {result.kind === "answer" ? "Showing the best match. You may also mean:" : "Pick what you meant"}
              </h2>
              <div className="grid gap-3 md:grid-cols-3">
                {result.suggestions.map((suggestion, i) => (
                  <motion.button
                    {...riseIn(i * 0.03)}
                    key={suggestion.id}
                    type="button"
                    onClick={() => pick(suggestion.id)}
                    disabled={busy}
                    aria-pressed={active === suggestion.id}
                    className={cn(
                      "rounded-xl border bg-white p-4 text-left transition-colors hover:border-(color:--brand-accent) disabled:opacity-60",
                      active === suggestion.id ? "border-2 border-(color:--brand-accent)" : "border-(color:--brand-ink)/15",
                    )}
                  >
                    <span className="block text-xs font-semibold text-(color:--brand-ink)/60">Option {i + 1}</span>
                    <span className="mt-1 block font-semibold leading-snug">{suggestion.title}</span>
                    <code className="mt-2 block truncate font-mono text-xs text-(color:--brand-ink)/60">{suggestion.query_type}</code>
                  </motion.button>
                ))}
              </div>
            </section>
          )}

          {answer && (
            <Card title="Answer">
              <AnswerView answer={answer} />
            </Card>
          )}
        </div>
        </div>
      </main>
    </div>
  );
}
