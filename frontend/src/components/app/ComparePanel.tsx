import { useState, type FormEvent } from "react";
import { CircleHelp, MessageSquareText, Scale } from "lucide-react";
import { motion } from "motion/react";
import { api, errorText, type CompareMethod, type CompareResult } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Card, DataTable, ErrorNote, PrimaryButton, riseIn, SqlDetails } from "./shared";

function MethodResult({ method }: { method: CompareMethod }) {
  const asks = method.decision === "asks";
  const Icon = asks ? CircleHelp : MessageSquareText;
  return (
    <motion.article {...riseIn()} className={cn("min-w-0 rounded-xl border p-4", asks ? "border-(color:--brand-accent)" : "border-(color:--brand-ink)/15")}>
      <h3 className="font-bold">{method.name}</h3>
      <p className="mt-2 flex items-center gap-2 font-semibold">
        <Icon aria-hidden className="size-4 shrink-0" />
        {asks ? "Asks the user instead" : "Keeps the router's choice"}
      </p>
      <p className="mt-1 text-sm tabular-nums text-(color:--brand-ink)/70">
        Risk {method.risk.toFixed(2)} is {method.risk > method.threshold ? "above" : "within"} the limit of {method.threshold.toFixed(2)}
      </p>
      <p className="mt-4 leading-relaxed">{method.headline}</p>
      {method.rows.length > 0 && (
        <div className="mt-3">
          <DataTable columns={method.columns} rows={method.rows} />
          {method.more_rows > 0 && <p className="mt-1 text-xs text-(color:--brand-ink)/65">+ {method.more_rows} more rows</p>}
        </div>
      )}
      {method.notes.length > 0 && (
        <ul className="mt-3 list-inside list-disc space-y-1 text-sm text-(color:--brand-ink)/75">
          {method.notes.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {method.sql.length > 0 && (
        <div className="mt-3">
          <SqlDetails queries={method.sql} />
        </div>
      )}
    </motion.article>
  );
}

export function ComparePanel({ onCompared }: { onCompared: () => void }) {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<CompareResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const compare = async (event: FormEvent) => {
    event.preventDefault();
    const clean = question.trim();
    if (!clean) {
      setError("Type a question to compare.");
      document.getElementById("compare-question")?.focus();
      return;
    }
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(await api<CompareResult>("/api/admin/compare", { json: { question: clean } }));
      onCompared();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Compare deferral methods">
      <p className="mb-3 max-w-3xl text-sm leading-relaxed text-(color:--brand-ink)/70">
        One question, one router result, two ways of deciding whether to trust it. This uses the research shop's data, with limits chosen from development questions. A single example shows how the methods behave. It does not show which is better.
      </p>
      <form onSubmit={compare}>
        <label htmlFor="compare-question" className="mb-2 block text-sm font-medium">Question to compare</label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="compare-question"
            value={question}
            onChange={(e) => {
              setError("");
              setQuestion(e.target.value);
            }}
            maxLength={300}
            placeholder="e.g. how did the lights do"
            className="h-11 w-full min-w-0 shrink-0 rounded-full sm:w-auto sm:flex-1 sm:shrink border border-(color:--brand-ink)/25 px-4 text-base focus:border-(color:--brand-accent) focus:ring-2 focus:ring-(color:--brand-accent)/30"
          />
          <PrimaryButton type="submit" disabled={busy}>
            <Scale aria-hidden className="size-4" />
            {busy ? "Comparing..." : "Compare"}
          </PrimaryButton>
        </div>
      </form>
      <div className="mt-3">
        <ErrorNote text={error} />
      </div>
      {result && (
        <div className="mt-2 space-y-3">
          <p className="text-sm">
            <strong>Router chose {result.route}.</strong>{" "}
            {result.same_decision ? "Both methods made the same decision." : "The two methods disagree on this question."}
          </p>
          <div className="grid gap-3 lg:grid-cols-2">
            {result.methods.map((method) => (
              <MethodResult key={method.key} method={method} />
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}
