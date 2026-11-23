"""
evaluate_pipeline.py  (New Day 21)
----------------------------------
End-to-end behaviour of the whole pipeline (src/pipeline.py) on the 612 DEVELOPMENT questions (train + validation; the test split is never loaded).

No question is scored by a model that was trained on it:
  Stage 1 route and the deferral risks   the OUT-OF-FOLD values of Days 14 to 17 (data/results/deferral_oof_risk.csv)
  Stage 2 query type                     the OUT-OF-FOLD probabilities of Day 19 for gold-SQL questions; for the other questions (which Stage 2 never trained on:
                                         it trains on gold-SQL questions only, and no family mixes routes) the final Stage 2 model
  slots, SQL                             rules, no training
Everything after that is the real pipeline code (Pipeline.run), run once per deferral setting.

What each question ends as (judged against the gold labels)
  correct          the intended handling: the right route and, for SQL questions, the right query type, period and product
  asked            the system asked the user something instead of answering (deferred, needs a product / a period, or the router chose CLARIFY for a
                   question whose gold route is not CLARIFY). Safe, but not helpful.
  ran_sql_wrongly  a non-SQL question got a database result (the costly mistake)
  wrong_query      a SQL question got a database result for the wrong query type, period or product (a silent wrong answer)
  wrong_canned     a canned "general" reply to a question that needed the database or a clarification
  error            the validator or the database refused (none expected)
Not measured: top-N, metric and granularity (no gold labels were written for them) and whether the numbers are the ones the shopkeeper wanted beyond type, period and product.

This is EXPLORATORY: the pre-specified comparison was Day 18 (route only). The thresholds are provisional (Day 25 chooses the real one).

Outputs: docs/results_pipeline.md, data/results/pipeline_dev_results.csv
Run from the project root:   python src/evaluate_pipeline.py
"""

import datetime
import os
import sys
import warnings

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import pipeline as pl  # noqa: E402

warnings.filterwarnings("ignore")
SEED, BOOTSTRAPS = 0, 2000
SETTINGS = [("No deferral", "none", None), ("Ordinary thresholding, 90% coverage", "baseline", 0.43), ("D (schema-aware), 90% coverage", "D", 0.51),
            ("Ordinary thresholding, 80% coverage", "baseline", 0.353), ("D (schema-aware), 80% coverage", "D", 0.342)]
LABELS = ["correct", "asked", "ran_sql_wrongly", "wrong_query", "wrong_canned", "error"]

questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
data = questions.merge(splits[["id", "split"]], on="id")
data = data[data.split.isin(["train", "validation"])].reset_index(drop=True)
assert len(data) == 612 and "test" not in set(data.split)
data["lang"] = data.notes.str.extract(r"lang=(\w+)")[0]
risk = pd.read_csv("data/results/deferral_oof_risk.csv", dtype={"id": str}).set_index("id")
stage2 = pd.read_csv("data/results/stage2_oof_predictions.csv", dtype={"id": str}).set_index("id")
assert set(data.id) == set(risk.index) and set(stage2.index) <= set(data.id)

# ---- SQL results are the same for the same query type and slots, so run each distinct query once
_original = pl.qt.run_query_type
_cache = {}


def cached_run(query_type, slots, **kwargs):
    key = (query_type, slots.period, slots.product, slots.top_n, slots.metric, slots.granularity, slots.product_status)
    if key not in _cache:
        try:
            _cache[key] = ("ok", _original(query_type, slots, **kwargs))
        except Exception as error:                                                       # MissingSlot and the rest: same outcome every time
            _cache[key] = ("raise", error)
    kind, value = _cache[key]
    if kind == "raise":
        raise value
    return value


pl.qt.run_query_type = cached_run


def judge(row, r):
    gold = row.route
    if r.outcome in ("deferred", "needs_product", "needs_period"):
        return "asked"
    if r.outcome == "clarify":
        return "correct" if gold == "CLARIFY" else "asked"
    if r.outcome == "general":
        return "correct" if gold == "GENERAL" else "wrong_canned"
    if r.outcome == "sql_answered":
        if gold != "SQL":
            return "ran_sql_wrongly"
        same = r.query_type == row.query_type and (r.slots.period or "") == row.period and (r.slots.product or "") == row.product
        return "correct" if same else "wrong_query"
    return "error"


final_stage2 = pl.Pipeline()
records = []
for name, mode, threshold in SETTINGS:
    pipeline = pl.Pipeline(mode, threshold, rules=False)                         # the Day 21 system; the Day 25 rules are measured in src/evaluate_rules.py
    for row in data.itertuples():
        stage1 = pl.Stage1.from_stored(risk.loc[row.id, "pred_B2"], risk.loc[row.id, "risk_D"], risk.loc[row.id, "risk_baseline"])
        if row.id in stage2.index:
            probabilities = stage2.loc[row.id, [f"proba_B2_{t}" for t in pl.TYPES]].to_numpy(dtype=float)
        else:
            probabilities = final_stage2.type_probabilities(row.question)
        r = pipeline.run(row.question, stage1=stage1, type_probabilities=probabilities)
        records.append({"setting": name, "id": row.id, "family_id": row.family_id, "split": row.split, "lang": row.lang, "gold_route": row.route, "gold_type": row.query_type,
                        "route": r.route, "risk": r.risk, "outcome": r.outcome, "query_type": r.query_type, "period": (r.slots.period if r.slots else None),
                        "product": (r.slots.product if r.slots else None), "reason": r.reason, "label": judge(row, r), "question": row.question,
                        "gold_period": row.period, "gold_product": row.product})
    print(f"  {name}: done")
frame = pd.DataFrame(records)
frame.to_csv("data/results/pipeline_dev_results.csv", index=False)
assert (frame.label != "error").all(), frame[frame.label == "error"][["question", "reason"]]

# ------------------------------------------------------------------ measures with a family bootstrap
families = data.family_id.to_numpy()
wide = {name: frame[frame.setting == name].set_index("id").loc[data.id, "label"].to_numpy() for name, _, _ in SETTINGS}
by_family = [np.where(families == f)[0] for f in np.unique(families)]
rng = np.random.default_rng(SEED)
draws = [np.concatenate([by_family[i] for i in rng.integers(0, len(by_family), len(by_family))]) for _ in range(BOOTSTRAPS)]


def wrong_count(labels):
    return int(np.isin(labels, ["ran_sql_wrongly", "wrong_query", "wrong_canned"]).sum())


def answered_count(labels):
    return int((labels != "asked").sum())


def measure(name, rows, what):
    labels = wide[name][rows]
    if what == "wrong_share_of_all":
        return wrong_count(labels) / len(labels)
    if what == "wrong_number_share_of_all":
        return int(np.isin(labels, ["ran_sql_wrongly", "wrong_query"]).sum()) / len(labels)
    if what == "wrong_share_of_answered":
        return wrong_count(labels) / max(answered_count(labels), 1)
    if what == "correct_share":
        return float((labels == "correct").mean())
    if what == "coverage":
        return answered_count(labels) / len(labels)
    raise KeyError(what)


everything = np.arange(len(data))


def ci(values):
    return float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))


def with_ci(name, what):
    point = measure(name, everything, what)
    lo, hi = ci([measure(name, d, what) for d in draws])
    return point, lo, hi


def paired(a, b, what):
    point = measure(a, everything, what) - measure(b, everything, what)
    lo, hi = ci([measure(a, d, what) - measure(b, d, what) for d in draws])
    return point, lo, hi


# ------------------------------------------------------------------ the report
n = len(data)
sql_gold = data.route.eq("SQL").to_numpy()
L = ["# End-to-end pipeline results on development questions (New Day 21)", "",
     f"Generated by `src/evaluate_pipeline.py` on {datetime.date.today().isoformat()}.", "",
     "> **Provisional and exploratory.** Labels are unreviewed (Day 10). The **test split was not used.** Every Stage 1 and Stage 2 number is **out-of-fold** (the model that scored a "
     "question never saw it or its family); slots and SQL are rules. The thresholds are provisional (about 90% and 80% coverage on these same questions). "
     "The pre-specified comparison of D with ordinary thresholding was Day 18 (route only); this is a look at what happens **after** the route, and nothing here was pre-specified.", "",
     "## What each question ends as", "",
     "| Label | Meaning |", "|---|---|",
     "| correct | the intended handling: the right route and, for SQL questions, the right query type, period and product |",
     "| asked | the system asked the user something instead of answering: deferred, no product / unreadable period, or the router chose CLARIFY for a question whose gold route is not CLARIFY. Safe, but not helpful |",
     "| ran_sql_wrongly | a question that should **not** run a query got a database result (the costly mistake) |",
     "| wrong_query | a SQL question got a result for the **wrong query type, period or product** (a silent wrong answer) |",
     "| wrong_canned | a canned general reply to a question that needed the database or a clarification |", "",
     f"Questions: {n} (SQL {int(sql_gold.sum())}, GENERAL {int((data.route == 'GENERAL').sum())}, CLARIFY {int((data.route == 'CLARIFY').sum())}).", "",
     "## Main table", "",
     "*Answered* = anything except \"asked\". *Wrong content shown* = ran_sql_wrongly + wrong_query + wrong_canned. Intervals resample whole families (2000 resamples).", "",
     "| Setting | Answered | Correct | Asked | ran_sql_wrongly | wrong_query | wrong_canned | Wrong content, share of answered (95% interval) | Wrong content, share of all questions | Wrong database result shown, share of all questions |",
     "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|"]
for name, _, _ in SETTINGS:
    counts = {k: int((wide[name] == k).sum()) for k in LABELS}
    s, lo, hi = with_ci(name, "wrong_share_of_answered")
    L.append(f"| {name} | {answered_count(wide[name])} ({100 * answered_count(wide[name]) / n:.0f}%) | {counts['correct']} | {counts['asked']} | {counts['ran_sql_wrongly']} | "
             f"{counts['wrong_query']} | {counts['wrong_canned']} | {100 * s:.1f}% ({100 * lo:.1f}-{100 * hi:.1f}) | {100 * measure(name, everything, 'wrong_share_of_all'):.1f}% | {100 * measure(name, everything, 'wrong_number_share_of_all'):.1f}% |")
L += ["", "### D versus ordinary thresholding at the same coverage (paired; negative = D shows less wrong content)", "",
      "| Coverage | Measure | Difference D minus ordinary | 95% interval | Excludes zero? |", "|---|---|---:|---|---|"]
for coverage, a, b in (("90%", "D (schema-aware), 90% coverage", "Ordinary thresholding, 90% coverage"), ("80%", "D (schema-aware), 80% coverage", "Ordinary thresholding, 80% coverage")):
    for what, text in (("wrong_share_of_answered", "wrong content, share of answered"), ("wrong_share_of_all", "wrong content, share of all questions"), ("wrong_number_share_of_all", "wrong database result shown, share of all questions"), ("correct_share", "correct, share of all questions")):
        d, lo, hi = paired(a, b, what)
        L.append(f"| {coverage} | {text} | {100 * d:+.1f} points | {100 * lo:+.1f} to {100 * hi:+.1f} | {'**yes**' if lo > 0 or hi < 0 else 'no'} |")
L += ["", "**Same gate, slightly different 'answered'.** At each coverage level the two methods let exactly the same number of questions through the deferral gate (551 of 612 at 90%, 490 at 80%). "
      "'Answered' here also leaves out questions that were asked about a product or period, or that the router sent to CLARIFY although the gold route is not CLARIFY, and those depend on *which* questions were deferred, so the answered counts differ a little. "
      "\"Wrong database result shown\" (ran_sql_wrongly + wrong_query) is the most serious kind: a number that looks authoritative. It was added to the table after seeing the first version of it, because wrong canned text and a wrong number are different harms.", ""]

# ---- cascade for gold-SQL questions
L += ["## Gold SQL questions: where do they get lost? (218 questions)", "",
      "Each row keeps only the questions that survived every earlier step.", "",
      "| Step | " + " | ".join(name for name, _, _ in SETTINGS) + " |", "|---|" + "---:|" * len(SETTINGS)]
steps = []
for name, _, _ in SETTINGS:
    part = frame[(frame.setting == name) & (frame.gold_route == "SQL")]
    alive = part
    row = [len(alive)]
    alive = alive[alive.route == "SQL"]; row.append(len(alive))
    alive = alive[alive.outcome != "deferred"]; row.append(len(alive))
    alive = alive[alive.query_type == alive.gold_type]; row.append(len(alive))
    alive = alive[alive["period"].fillna("") == alive["gold_period"]]; row.append(len(alive))
    alive = alive[alive["product"].fillna("") == alive["gold_product"]]; row.append(len(alive))
    alive = alive[alive.outcome == "sql_answered"]; row.append(len(alive))
    steps.append(row)
for i, text in enumerate(["gold SQL questions", "router chose SQL", "not deferred", "query type right", "period right", "product right", "ran and returned a result (fully correct)"]):
    L.append(f"| {text} | " + " | ".join(str(s[i]) for s in steps) + " |")
L += ["", "(The router's route is the same in every setting; deferral only removes questions. A question that is asked about a product or a period drops out in the last row.)", ""]

# ---- by language for the D 90% setting
L += ["## By language, D at 90% coverage", "", "| Language | Questions | Correct | Asked | Wrong content |", "|---|---:|---:|---:|---:|"]
d90 = frame[frame.setting == "D (schema-aware), 90% coverage"]
for lang in ("en", "hinglish", "kannada"):
    part = d90[d90.lang == lang]
    L.append(f"| {lang} | {len(part)} | {int((part.label == 'correct').sum())} ({100 * (part.label == 'correct').mean():.0f}%) | {int((part.label == 'asked').sum())} | "
             f"{int(part.label.isin(['ran_sql_wrongly', 'wrong_query', 'wrong_canned']).sum())} |")
L += ["", "By gold route, D at 90% coverage:", "", "| Gold route | Questions | Correct | Asked | Wrong content |", "|---|---:|---:|---:|---:|"]
for route in ("SQL", "GENERAL", "CLARIFY"):
    part = d90[d90.gold_route == route]
    L.append(f"| {route} | {len(part)} | {int((part.label == 'correct').sum())} | {int((part.label == 'asked').sum())} | {int(part.label.isin(['ran_sql_wrongly', 'wrong_query', 'wrong_canned']).sum())} |")

# ---- the mistakes that reached the user, D 90%
L += ["", "## Every question that showed wrong content at D, 90% coverage", ""]
bad = d90[d90.label.isin(["ran_sql_wrongly", "wrong_query", "wrong_canned"])]
L += ["| Question | Gold | What the system did | Label |", "|---|---|---|---|"]
for r in bad.itertuples():
    shown = lambda v, empty: empty if pd.isna(v) or v == "" else v
    did = f"route {r.route}" + (f", type {r.query_type}, period {shown(r.period, 'default')}, product {shown(r.product, '-')}" if r.outcome == "sql_answered" else "")
    gold = r.gold_route + (f" ({r.gold_type}, period {r.gold_period or 'none'}, product {r.gold_product or '-'})" if r.gold_route == "SQL" else "")
    L.append(f"| {r.question} | {gold} | {did} | {r.label} |")
L += ["", f"{len(bad)} of {len(d90)} questions. Compare: with no deferral there are {wrong_count(wide['No deferral'])}.", "",
      "## Caveats", "",
      "- **Unreviewed, author-written labels; 612 questions; one dataset.** A single question family is 2 to 5 paraphrases, so the effective sample is smaller than 612 (the intervals resample families).",
      "- **The thresholds were set on these same questions** (provisional; the final threshold is Day 25, and the only untouched data is the test split on Day 26). The deferral features were designed after looking at these questions (Day 16).",
      "- **The slot rules were developed on these questions** (train for the word lists; validation was looked at after one frozen first run, see `docs/results_slots.md`). Period and product are therefore optimistic. On real shopkeeper phrasing they will break more often (Day 19 stress test).",
      "- **Top-N, metric and granularity are not scored** (no gold labels).",
      "- Seconds per question are not reported here (the SQL results are cached across settings); see `docs/results_sql_execution.md` for timings."]
open("docs/results_pipeline.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L[22:44]))
print("\nSaved docs/results_pipeline.md, data/results/pipeline_dev_results.csv")
