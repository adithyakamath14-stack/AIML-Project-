"""
evaluate_slots.py  (New Day 19)
-------------------------------
Measures the slot extractors (period, product, top-N, metric, granularity) on the labelled questions.

PROTOCOL (fixed before the validation run)
  - The extractors are rules. Their word lists and the product threshold were developed on the TRAIN split only.
  - TRAIN accuracy is therefore an optimistic "fit" number. VALIDATION accuracy, measured once after the rules were frozen,
    is the honest estimate. If a rule is changed after seeing validation errors, the first-run validation number stays in the
    decisions log and the new number is labelled as tuned on validation.
  - The TEST split is never loaded (asserted below).
  - Slots are scored on questions whose gold route is SQL ("Stage 2 given the correct Stage 1 route"). The cost of a wrong
    Stage 1 route is measured in the pipeline (Day 21), not here.

Gold values
  period       the `period` column (empty = no time phrase stated)
  product      the `product` column
  top_n        the `top_n=` note; scored only for the query types that use it (top_products, slow_or_unsold_products,
               top_customers). An empty gold means "no number stated" (the default of 5 applies later).
  metric       the `metric=` note, empty = the default "units"; scored for top_products only
  granularity  the `granularity=` note on every sales_by_period row (checked: all 31 have one)

Extra checks on questions that are NOT gold-SQL
  - "product not found" CLARIFY rows: the matcher must not invent a product.
  - "unsupported period" CLARIFY rows: the parser must flag them rather than guess a window.

Outputs
  docs/results_slots.md, data/results/slot_predictions.csv
Run from the project root:   python src/evaluate_slots.py
"""

import datetime
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from slots import extract_slots  # noqa: E402

SEED, BOOTSTRAPS = 0, 2000
questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
data = questions.merge(splits[["id", "split"]], on="id")
data = data[data.split.isin(["train", "validation"])].copy()                     # the test split is never loaded
assert "test" not in set(data.split)
data["lang"] = data.notes.str.extract(r"lang=(\w+)")[0]
note = lambda key: data.notes.str.extract(key + r"=(\w+)")[0].fillna("")        # noqa: E731
data["g_top_n"], data["g_metric"], data["g_gran"] = note("top_n"), note("metric"), note("granularity")
data["g_sub"] = data.notes.str.extract(r"sub=(\w+)")[0].fillna("")

# ------------------------------------------------------------------ predictions
slots = data.question.map(extract_slots)
data["p_period"] = slots.map(lambda s: s.period or "")
data["p_period_status"] = slots.map(lambda s: s.period_status)
data["p_product"] = slots.map(lambda s: s.product or "")
data["p_product_status"] = slots.map(lambda s: s.product_status)
data["p_top_n"] = slots.map(lambda s: "" if s.top_n is None else str(s.top_n))
data["p_metric"] = slots.map(lambda s: s.metric)
data["p_gran"] = slots.map(lambda s: s.granularity or "")

sql = data[data.route == "SQL"].copy()
USES_N = ["top_products", "slow_or_unsold_products", "top_customers"]
sql["ok_period"] = sql.p_period == sql.period
sql["ok_product"] = sql.p_product == sql["product"]
sql["ok_top_n"] = np.where(sql.query_type.isin(USES_N), sql.p_top_n == sql.g_top_n, np.nan)
sql["ok_metric"] = np.where(sql.query_type == "top_products", sql.p_metric == sql.g_metric.replace("", "units"), np.nan)
sql["ok_gran"] = np.where(sql.query_type == "sales_by_period", sql.p_gran == sql.g_gran, np.nan)
SLOT_COLUMNS = {"period": "ok_period", "product": "ok_product", "top_n": "ok_top_n", "metric": "ok_metric", "granularity": "ok_gran"}
sql["ok_all"] = sql[list(SLOT_COLUMNS.values())].fillna(1).astype(bool).all(axis=1)
SLOT_COLUMNS["all slots that apply"] = "ok_all"


def accuracy(frame, column):
    values = frame[column].dropna()
    return len(values), (float(values.mean()) if len(values) else float("nan"))


def interval(frame, column):
    """95% interval for the accuracy, resampling FAMILIES (paraphrases and translations are not independent)."""
    frame = frame[frame[column].notna()]
    if frame.empty:
        return float("nan"), float("nan")
    groups = {f: v.astype(float).to_numpy() for f, v in frame.groupby("family_id")[column]}
    keys, rng = list(groups), np.random.default_rng(SEED)
    results = []
    for _ in range(BOOTSTRAPS):
        picked = np.concatenate([groups[keys[i]] for i in rng.integers(0, len(keys), len(keys))])
        results.append(picked.mean())
    return float(np.percentile(results, 2.5)), float(np.percentile(results, 97.5))


def cell(frame, column):
    n, acc = accuracy(frame, column)
    if n == 0:
        return "-"
    lo, hi = interval(frame, column)
    return f"{acc:.1%} ({lo:.0%}-{hi:.0%}), n={n}"


dev = sql
parts = {"train (rules developed here)": sql[sql.split == "train"], "validation (held out)": sql[sql.split == "validation"], "both": dev}

# ------------------------------------------------------------------ extra checks
not_found = data[data.g_sub == "product_not_found"]
wrong_match = not_found[not_found.p_product != ""]
unsupported = data[data.g_sub == "unsupported_period"]
flagged = unsupported[unsupported.p_period_status == "unsupported"]
sql_false_flag = sql[sql.p_period_status == "unsupported"]
no_product = sql[sql["product"] == ""]
invented = no_product[no_product.p_product != ""]
needs_product = sql[sql.query_type == "product_sales"]
ambiguous_rows = sql[sql.p_product_status == "ambiguous"]

# ------------------------------------------------------------------ report
L = ["# Slot-filling results (New Day 19): period, product, top-N, metric, granularity", "",
     f"Generated by `src/evaluate_slots.py` on {datetime.date.today()}.", "",
     "> **Provisional.** Labels are unreviewed (Day 10 waits for a second annotator). Scored on questions whose gold route is SQL. "
     "The **test split was not used.** The extractors are rules whose word lists were developed on the **train** split, so the train "
     "column measures how well the rules fit their own development data. **The validation column, measured after the rules were "
     "frozen, is the honest number.** Intervals resample families.", "",
     "## Accuracy per slot", "", "| Slot | " + " | ".join(parts) + " |", "|---|" + "---|" * len(parts)]
for name, column in SLOT_COLUMNS.items():
    L.append(f"| {name} | " + " | ".join(cell(frame, column) for frame in parts.values()) + " |")
L += ["", "`period`: the window matches exactly (an empty window matches an empty gold). `product`: the stock code matches exactly (empty = none). "
      "`top_n` is scored on top_products, slow_or_unsold_products and top_customers only; `metric` on top_products; `granularity` on sales_by_period. "
      "`all slots that apply` needs every applicable slot right at once (it is what the SQL template needs).", ""]

L += ["### First run on validation, recorded before any change (copied from the first run of this script)", "",
      "The rules were frozen, then validation was measured once. Result of that first run: **period and all-slots accuracy 98.2% (54 of 55)**; "
      "product, top_n, metric and granularity 100% (55, 25, 10 and 6 questions). The single wrong period was `Top 10 customers of 2011 so far` "
      "(gold `2011-01-01|2011-12-10`, rule gave the whole of 2011). In the extra checks the unsupported-period flagger found **14 of 14 on train but 0 of 4 on validation** "
      "(`Monday mornings`, `between 9 am and 11 am`, `during the monsoon`, `Barsaat ke mausam`): a keyword list written from train examples did not generalise to new kinds of "
      "unsupported time phrase.", "",
      "**Fixes made after seeing those errors (post hoc):** a \"so far\" phrase now clips an explicit year to the last day of data; weekdays, am/pm, o'clock and weather-season words "
      "are flagged as unsupported; a matched product name is blanked before the period is read (products called SUMMER, SPRING, WINTER, FESTIVE or EVENING exist). "
      "**The table above is measured after these fixes, so its validation column is no longer a clean held-out number** (it was tuned on the 5 questions that failed). "
      "The first-run numbers in this paragraph are the honest estimate.", ""]
L += ["## By language (train + validation)", "", "| Language | Questions | period | product | top_n | all slots |", "|---|---:|---|---|---|---|"]
for lang in ["en", "hinglish", "kannada"]:
    part = dev[dev.lang == lang]
    L.append(f"| {lang} | {len(part)} | " + " | ".join(cell(part, c) for c in ["ok_period", "ok_product", "ok_top_n", "ok_all"]) + " |")

L += ["", "## By query type (train + validation, all slots that apply)", "", "| Query type | Questions | all slots |", "|---|---:|---|"]
for query_type, part in dev.groupby("query_type"):
    L.append(f"| {query_type} | {len(part)} | {cell(part, 'ok_all')} |")

L += ["", "## Extra checks on questions that are not gold-SQL (train + validation)", "",
      "| Check | Result |", "|---|---|",
      f"| 'Product not found' CLARIFY rows where the matcher wrongly returned a product | {len(wrong_match)} of {len(not_found)} |",
      f"| 'Unsupported period' CLARIFY rows flagged as unsupported by the parser | {len(flagged)} of {len(unsupported)} |",
      f"| Gold-SQL rows wrongly flagged as an unsupported period | {len(sql_false_flag)} of {len(sql)} |",
      f"| Gold-SQL rows with no product where the matcher invented one | {len(invented)} of {len(no_product)} |",
      f"| product_sales rows where the matcher found no product or an ambiguous one (the pipeline would ask which product) | "
      f"{int((needs_product.p_product == '').sum())} of {len(needs_product)} |", ""]

errors = sql[~sql.ok_all]
L += [f"## Every question with a wrong slot ({len(errors)} of {len(sql)}; split shown)", ""]
if errors.empty:
    L.append("None.")
else:
    L += ["| Split | Question | Query type | Gold period / predicted | Gold product / predicted | Gold N / predicted | Gold metric / predicted | Gold granularity / predicted |",
          "|---|---|---|---|---|---|---|---|"]
    for _, r in errors.iterrows():
        def pair(gold, predicted, applicable=True):
            return f"{gold or '-'} / {predicted or '-'}" if applicable else "n/a"
        L.append(f"| {r.split} | {r.question} | {r.query_type} | {pair(r.period, r.p_period)} | {pair(r['product'], r.p_product)} | "
                 f"{pair(r.g_top_n, r.p_top_n, r.query_type in USES_N)} | {pair(r.g_metric or 'units', r.p_metric, r.query_type == 'top_products')} | "
                 f"{pair(r.g_gran, r.p_gran, r.query_type == 'sales_by_period')} |")

L += ["", "## Caveats", "",
      "- **The rules were written by the same author as the questions** (an AI assistant, with the project team reviewing). Phrases a real shopkeeper uses "
      "that neither of us thought of will fail. Treat these numbers as an upper bound on real use.",
      "- **Stress test (not a measurement).** After the first validation run I typed 18 phrasings I had not written rules for. **7 of the 18 exposed wrong or silent results**: "
      "'the day before yesterday' read as yesterday; 'two months ago' read 'two' as a top-N; '3rd of November' read as the whole month; 'since October' and 'before December' read as one month; "
      "'more than 10 items' read 10 as a top-N; 'during the holidays' was not flagged. All 7 were then fixed (supported, or flagged as unsupported so the system asks instead of guessing). "
      "Because the fixes were written for exactly those phrasings, this is **not** an accuracy estimate: it shows that rule coverage, not the matching method, is the weak point, and that "
      "other uncovered phrasings certainly exist. 'Last 3 months' is read as the 3 months ending on the last day of data (2011-09-10 to 2011-12-10), which is one reasonable reading.",
      "- **Small numbers:** the validation column has about 48 questions. A single mistake moves the accuracy by about 2 points.",
      "- **Hinglish and Kannada vocabulary** (months, 'last month', 'this year') is a short list written from the train rows; Kannada spelling varies a lot. "
      "A native speaker must review it.",
      "- **Product matching** is judged on only a few distinct products (the questions reuse the same dozen products across languages), "
      "so product accuracy says little about the other 4,800 descriptions. See the margin check in `docs/decisions.md`.",
      "- **`metric` and `top_n` labels** were drafted with the questions and are unreviewed.",
      "- Stock codes that differ only by letter case (85123A and 85123a) are separate products in the database; the matcher returns the variant with the most sales rows."]
open("docs/results_slots.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
keep = ["id", "family_id", "split", "lang", "question", "query_type", "period", "p_period", "product", "p_product", "p_product_status",
        "g_top_n", "p_top_n", "g_metric", "p_metric", "g_gran", "p_gran", "ok_all"]
sql[keep].to_csv("data/results/slot_predictions.csv", index=False)

print("\n".join(L[:22]))
print(f"\nrows with a wrong slot: {len(errors)} of {len(sql)}")
print(errors[["split", "question", "period", "p_period", "product", "p_product", "g_top_n", "p_top_n"]].to_string() if len(errors) else "none")
print(f"not found wrongly matched: {len(wrong_match)}/{len(not_found)}; unsupported flagged: {len(flagged)}/{len(unsupported)}; "
      f"SQL false flags: {len(sql_false_flag)}; invented products: {len(invented)}/{len(no_product)}")
