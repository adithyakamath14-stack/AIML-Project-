"""
evaluate.py
-----------
Runs the benchmark in several modes and writes the report to reports/.

    python src/nlq/evaluate.py --check          checks the benchmark file itself (no AI calls)
    python src/nlq/evaluate.py                  the real run: needs every question verified and the threshold calibrated
    python src/nlq/evaluate.py --provisional    runs anyway and marks the report PROVISIONAL

Modes: plain Text-to-SQL, + clarification, + conformal abstention, + surrogate check (also with the "any 1" vote), and
the earlier StockQL system for comparison. Replies are cached, so a stopped run continues where it left off.
"""

import argparse
import hashlib
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pandas as pd  # noqa: E402

import sql_validator as sv  # noqa: E402
from nlq import audit_benchmark  # noqa: E402
from nlq import benchmark as bm  # noqa: E402
from nlq import config, conformal, engine, schema_catalog, uncertainty  # noqa: E402
from nlq.cache import BenchmarkStopped, CachedClient  # noqa: E402
from nlq.llm_client import GeminiClient, LLMBadReply  # noqa: E402

MODES = {
    "plain": ("Plain Text-to-SQL", engine.MODES["plain"]),
    "clarify": ("+ clarification", engine.MODES["clarify"]),
    "conformal": ("+ conformal abstention", engine.MODES["conformal"]),
    "surrogate": ("+ surrogate check (final)", engine.MODES["surrogate"]),
    "any1": ("Final, but ask if any 1 detector fires", engine.Settings(True, True, True, "any1")),
}
STOCKQL = "StockQL (earlier system)"
MAX_TURNS = 4


def run_one(item: dict, settings: engine.Settings, client, gold: dict, db_path: str) -> dict:
    client.start()
    choices, asked, saved, started_detectors = [], 0, False, []
    local_start = time.monotonic()
    for turn in range(MAX_TURNS):
        response = engine.ask(item["question"], db_path, "£", client, choices=choices, settings=settings)
        saved = saved or response.saved_by_surrogate
        if turn == 0:
            started_detectors = response.detectors
        if response.kind != "clarify":
            break
        asked += 1
        if not item["interpretations"]:                    # nothing can answer it: asking is recorded, and the run ends here
            break
        choices.append(bm.simulated_user(response.clarification, item))
    answered = response.kind == "answer"
    target = bm.intended(item)
    correct = bool(answered and target and bm.same_result(response.rows, gold[target["key"]]))
    return {"id": item["id"], "category": item["category"], "language": item["language"], "question": item["question"], "final": response.kind,
            "asked": asked > 0, "questions_asked": asked, "abstained": response.kind == "abstain", "correct": correct,
            "any_correct": bool(answered and any(bm.same_result(response.rows, rows) for rows in gold.values())),
            "linking_exact": None if not target else bool(answered and bm.same_columns(response.linked_columns, target["columns"])),
            "calls": client.calls, "seconds": round(client.seconds, 2), "local_seconds": round(time.monotonic() - local_start, 2),
            "saved_by_surrogate": saved, "detectors": " ".join(started_detectors), "sql": response.sql, "message": response.message[:200]}


def run_stockql(items: list, golds: dict) -> list:
    import pipeline as pl
    system = pl.Pipeline("D")
    system.run("warm up the models")
    rows = []
    for item in items:
        started = time.monotonic()
        result = system.run(item["question"])
        answered = result.outcome == "sql_answered"
        tables = [r["rows"] if isinstance(r, dict) else r[1] for r in result.results.values()] if answered else []
        target = bm.intended(item)
        gold = golds[item["id"]]
        rows.append({"id": item["id"], "category": item["category"], "language": item["language"], "question": item["question"],
                     "final": "answer" if answered else "abstain", "asked": False, "questions_asked": 0, "abstained": not answered,
                     "correct": bool(target and any(bm.same_result(t, gold[target["key"]]) for t in tables)),
                     "any_correct": any(bm.same_result(t, g) for t in tables for g in gold.values()), "linking_exact": None, "calls": 0,
                     "seconds": round(time.monotonic() - started, 2), "local_seconds": 0.0, "saved_by_surrogate": False, "detectors": "",
                     "sql": "", "message": result.outcome})
    return rows


def detector_coverage(items: list, client, schema_text: str) -> dict:
    """Coverage and extra abstention rate of the conformal detector, measured on the clear questions' correct columns."""
    q_hat, calibrated = uncertainty.threshold(client.model)
    covered, extra = [], []
    for item in items:
        if item["category"] != "clear":
            continue
        client.start()
        try:
            evidence = uncertainty.summarise(uncertainty.sample(item["question"], schema_text, client))
        except LLMBadReply:
            continue
        needed = {c for c in (uncertainty.canonical(n) for n in bm.intended(item)["columns"]) if c}
        if not evidence.answerable:
            covered.append(False)
            continue
        covered.append(needed <= conformal.prediction_set(evidence.agreement, q_hat))
        if needed == evidence.linked:
            extra.append(bool(uncertainty.competing(evidence, q_hat)))
    return {"q_hat": q_hat, "calibrated": calibrated, "coverage": bm.share(covered), "covered_n": len(covered),
            "extra_abstention_rate": bm.share(extra), "extra_n": len(extra)}


def percent(value) -> str:
    return "n/a" if value is None else f"{100 * value:.1f}%"


def checking_notes(items: list, note_file: str = config.REVIEW_NOTE_FILE) -> list:
    """States exactly how much checking the questions had, so the report never claims more."""
    audit = audit_benchmark.audit(items)
    careful = sum(bool(item.get("careful_check_by")) for item in items)
    wrong = [item["id"] for item in items if item.get("review_note")]
    notes = [f"All {len(items)} questions and their correct queries were drafted by an AI.",
             f"Automatic consistency checks on {audit['queries']} correct queries found {len(audit['problems'])} possible problems "
             f"(dates not checked on {len(audit['dates_not_checked'])}). The checks were written by the same AI.",
             f"A team member carefully checked {careful} of {len(items)} questions." if careful else
             f"No question has had a recorded careful check by a person (0 of {len(items)})."]
    if os.path.exists(note_file):
        with open(note_file, encoding="utf-8") as handle:
            notes += [line.strip() for line in handle if line.strip()]
    if wrong:
        notes.append(f"Questions marked wrong and not yet fixed: {', '.join(wrong)}.")
    return notes


def report_text(summary: dict, coverage: dict, items: list, problems: list, fingerprint: str, model: str) -> str:
    counts = {c: sum(i["category"] == c for i in items) for c in bm.CATEGORIES}
    lines = ["# Ask Your Shop: benchmark", ""]
    if problems:
        lines += ["> **PROVISIONAL. Do not quote these numbers.** " + " ".join(problems), ""]
    lines += [f"Run on {date.today().isoformat()} with `{model}`, {config.SAMPLES} self-consistency runs, alpha {config.ALPHA}. "
              f"{len(items)} questions: {counts['clear']} clear, {counts['ambiguous']} ambiguous, {counts['unanswerable']} unanswerable. "
              f"Benchmark file fingerprint: `{fingerprint[:16]}`.", ""]
    rows = (("Correct, all answerable", "accuracy_answerable"), ("Correct, clear", "accuracy_clear"), ("Correct, ambiguous", "accuracy_ambiguous"),
            ("Ambiguous: matched any listed meaning", "any_meaning_ambiguous"), ("Schema linking exact match", "linking_exact_match"),
            ("Asked a follow-up (all questions)", "clarification_rate"), ("Asked on clear questions", "asked_on_clear"),
            ("Asked on ambiguous questions", "asked_on_ambiguous"), ("Useful follow-ups (were ambiguous)", "useful_clarification_rate"),
            ("True abstention rate (unanswerable)", "true_abstention_rate"), ("False abstention rate (answerable)", "false_abstention_rate"))
    names = list(summary)
    lines += ["| Measure | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    lines += [f"| {label} | " + " | ".join(percent(summary[n][key]) for n in names) + " |" for label, key in rows]
    lines += ["| Average AI calls per question | " + " | ".join(f"{summary[n]['average_calls']:.1f}" for n in names) + " |",
              "| Average seconds per question | " + " | ".join(f"{summary[n]['average_seconds']:.1f}" for n in names) + " |",
              "| Questions settled by the surrogate check | " + " | ".join(str(summary[n]["saved_by_surrogate"]) for n in names) + " |", ""]
    first, final = summary[MODES["plain"][0]], summary[MODES["surrogate"][0]]
    change = "improved" if (final["accuracy_ambiguous"] or 0) > (first["accuracy_ambiguous"] or 0) else "did not improve"
    lines += ["## How the benchmark questions were checked", ""] + [f"- {line}" for line in checking_notes(items)] + [""]
    lines += ["## Headline", "",
              f"Accuracy on ambiguous questions {change}: {percent(first['accuracy_ambiguous'])} with plain Text-to-SQL, "
              f"{percent(final['accuracy_ambiguous'])} with the clarification engine, while asking on {percent(final['asked_on_clear'])} of clear questions.", "",
              "## Conformal detector", "",
              f"q_hat {coverage['q_hat']:.2f} ({'calibrated' if coverage['calibrated'] else 'DEFAULT, not calibrated'}). Coverage {percent(coverage['coverage'])} "
              f"on {coverage['covered_n']} clear questions (target about {percent(1 - config.ALPHA)}). Extra abstention rate {percent(coverage['extra_abstention_rate'])} "
              f"on {coverage['extra_n']} questions whose linking was already right.", "",
              "## Read these limits with the numbers", "",
              "- The questions, correct SQL and glossary were drafted by the same AI author, so the glossary is likely to fit the ambiguous questions better than real users' words would.",
              "- The follow-up answers come from a simulated owner who always answers correctly. When no listed option fits, it explains the intended meaning in words, which is generous.",
              f"- The set is small. One question moves the ambiguous accuracy by about {100 / max(counts['ambiguous'], 1):.0f} points.",
              "- One database, English and Hinglish only. Replies are cached; a new run without the cache may differ.",
              "- The StockQL column ran the earlier system, which has seven fixed query types and does not ask follow-up questions here.",
              "- The paper's hidden-layer method is not reproduced; these are black-box substitutes."]
    return "\n".join(lines) + "\n"


def draw_chart(summary: dict, path: str, provisional: bool) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    names = list(summary)
    values = [100 * (summary[n]["accuracy_ambiguous"] or 0) for n in names]
    figure, axis = plt.subplots(figsize=(8, 0.6 * len(names) + 1.4), dpi=160)
    figure.patch.set_facecolor("#fcfcfb")
    axis.set_facecolor("#fcfcfb")
    bars = axis.barh(names, values, height=0.55, color="#2a78d6")
    axis.bar_label(bars, labels=[f"{v:.0f}%" for v in values], padding=4, color="#0b0b0b", fontsize=9)
    axis.invert_yaxis()
    axis.set_xlim(0, 108)
    axis.set_title("Correct answers on ambiguous questions" + (" (PROVISIONAL)" if provisional else ""), loc="left", color="#0b0b0b", fontsize=11)
    axis.tick_params(colors="#52514e", labelsize=9, length=0)
    axis.set_xticks([])
    for side in ("top", "right", "bottom"):
        axis.spines[side].set_visible(False)
    axis.spines["left"].set_color("#c3c2b7")
    figure.tight_layout()
    figure.savefig(path, facecolor=figure.get_facecolor())
    plt.close(figure)


def readiness(items: list, model: str) -> list:
    problems = []
    unchecked = sum(not item["verified_by"] for item in items)
    if unchecked:
        problems.append(f"{unchecked} of {len(items)} questions are not verified by the team.")
    if not uncertainty.threshold(model)[1]:
        problems.append("The conformal threshold is not calibrated.")
    return problems


def check(items: list, db_path: str) -> dict:
    """Runs every correct query. Stops with an error if the benchmark file itself is broken."""
    golds = {}
    for item in items:
        golds[item["id"]] = bm.gold_rows(item, db_path)
        for key, rows in golds[item["id"]].items():
            if not rows or all(v is None for v in rows[0]):
                raise SystemExit(f"{item['id']} ({key}): the correct query returns nothing.")
    return golds


def evaluate(items: list, client, db_path: str, folder: str, problems: list, include_stockql: bool = True) -> dict:
    golds = check(items, db_path)
    results = {}
    for key, (name, settings) in MODES.items():
        print(f"mode: {name}")
        results[name] = []
        for number, item in enumerate(items, 1):
            results[name].append(run_one(item, settings, client, golds[item["id"]], db_path))
            if number % 10 == 0:
                print(f"  {number}/{len(items)} questions, {client.new_calls} new AI calls so far")
    coverage = detector_coverage(items, client, schema_catalog.render_for_llm(db_path, "£"))
    if include_stockql:
        print(f"mode: {STOCKQL}")
        results[STOCKQL] = run_stockql(items, golds)
    summary = {name: bm.measures(rows) for name, rows in results.items()}
    os.makedirs(folder, exist_ok=True)
    pd.DataFrame([{"mode": name, **row} for name, rows in results.items() for row in rows]).to_csv(os.path.join(folder, "nlq_benchmark.csv"), index=False, encoding="utf-8")
    fingerprint = hashlib.sha256("\n".join(f"{i['id']}|{i['question']}|{i['intended']}|{i['interpretations']}" for i in items).encode()).hexdigest()
    with open(os.path.join(folder, "nlq_benchmark.md"), "w", encoding="utf-8") as handle:
        handle.write(report_text(summary, coverage, items, problems, fingerprint, client.model))
    draw_chart(summary, os.path.join(folder, "nlq_accuracy_by_mode.png"), bool(problems))
    return summary


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="only check the benchmark file (no AI calls)")
    parser.add_argument("--provisional", action="store_true", help="run even if unverified or uncalibrated")
    options = parser.parse_args()
    items = bm.load()
    if options.check:
        golds = check(items, sv.DB_PATH)
        same = [i["id"] for i in items if len(golds[i["id"]]) > 1 and any(bm.same_result(a, b) for n, a in enumerate(golds[i["id"]].values()) for b in list(golds[i["id"]].values())[n + 1:])]
        print(f"{len(items)} questions, all correct queries run. Ambiguous questions whose meanings give the same result: {same or 'none'}")
        print("Not ready for a real run: " + " ".join(readiness(items, config.MODEL)) if readiness(items, config.MODEL) else "Ready for a real run.")
        return
    problems = readiness(items, config.MODEL)
    if problems and not options.provisional:
        sys.exit("Not run. " + " ".join(problems) + "\nFinish those steps, or add --provisional to try it out.")
    client = CachedClient(GeminiClient())
    try:
        evaluate(items, client, sv.DB_PATH, config.REPORT_FOLDER, problems)
    except BenchmarkStopped as error:
        sys.exit(str(error))
    print(f"\nDone. {client.new_calls} new AI calls. Report: reports/nlq_benchmark.md")


if __name__ == "__main__":
    main()
