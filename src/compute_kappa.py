"""
compute_kappa.py
----------------
Compares the second annotator's labels with the first annotator's labels and writes
  - docs/kappa_report.md               the agreement report
  - data/annotation/disagreements.csv  every disagreement, with empty columns to record the final decision

Cohen's kappa measures how much two people agree BEYOND what chance alone would give:
  1 = perfect agreement, 0 = no better than chance, below 0 = worse than chance.
Percent agreement alone can look good just because one label is common, so we report both.

Run from the project root, after the second annotator returns the sheet:
    python src/compute_kappa.py --sheet data/annotation/second_annotator_filled.xlsx
"""

import argparse
import datetime
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score

parser = argparse.ArgumentParser()
parser.add_argument("--sheet", default="data/annotation/second_annotator_filled.xlsx", help="the sheet filled in by the second annotator")
parser.add_argument("--key", default="data/annotation/private/agreement_key.csv")
parser.add_argument("--questions", default="data/questions.csv")
parser.add_argument("--report", default="docs/kappa_report.md")
parser.add_argument("--disagreements", default="data/annotation/disagreements.csv")
parser.add_argument("--annotator", default="the second annotator", help="a name or role to print in the report")
args = parser.parse_args()

ROUTES = ["SQL", "GENERAL", "CLARIFY"]
QUERY_TYPES = ["top_products", "total_revenue", "product_sales", "slow_or_unsold_products",
               "sales_by_period", "top_customers", "returns_summary"]
BOOTSTRAPS, SEED = 2000, 0


def note(notes, key):
    for token in notes.split(";"):
        if token.startswith(key + "="):
            return token.split("=", 1)[1]
    return ""


def kappa(a, b):
    """Cohen's kappa, or NaN when it is undefined (only one label used by both)."""
    if len(a) == 0 or (len(set(a)) == 1 and len(set(b)) == 1 and set(a) == set(b)):
        return float("nan")
    return float(cohen_kappa_score(a, b))


def kappa_with_interval(a, b):
    a, b = np.array(a), np.array(b)
    value = kappa(a, b)
    rng = np.random.default_rng(SEED)
    draws = []
    for _ in range(BOOTSTRAPS):
        idx = rng.integers(0, len(a), len(a))
        k = kappa(a[idx], b[idx])
        if not np.isnan(k):
            draws.append(k)
    low, high = (np.percentile(draws, 2.5), np.percentile(draws, 97.5)) if len(draws) > 100 else (float("nan"),) * 2
    return value, low, high


def band(k):
    """Landis and Koch (1977) wording. Only a rough guide."""
    if np.isnan(k): return "not defined"
    if k < 0: return "poor (worse than chance)"
    if k <= 0.20: return "slight"
    if k <= 0.40: return "fair"
    if k <= 0.60: return "moderate"
    if k <= 0.80: return "substantial"
    return "almost perfect"


def fmt(k):
    return "n/a" if np.isnan(k) else f"{k:.2f}"


# ---------------- read and check the sheet ----------------
sheet = pd.read_excel(args.sheet, sheet_name="Questions", dtype=str).fillna("")
sheet.columns = [c.strip().lower() for c in sheet.columns]
need = {"code", "route", "query_type", "unsure", "comment"}
if not need <= set(sheet.columns):
    sys.exit(f"The sheet must have the columns {sorted(need)}. Found {list(sheet.columns)}.")
sheet = sheet.drop(columns=["question"], errors="ignore")      # the real question text comes from questions.csv
for col in ("route", "query_type", "unsure"):
    sheet[col] = sheet[col].str.strip()
sheet["route"] = sheet["route"].str.upper()

key = pd.read_csv(args.key, dtype=str)
if set(sheet["code"]) != set(key["code"]):
    sys.exit("The codes in the sheet do not match the key (a row was deleted, added or renamed).")
problems = []
blank = sheet[sheet["route"] == ""]
if len(blank):
    problems.append(f"{len(blank)} rows have no route: {list(blank['code'])[:10]}")
bad_route = sheet[(sheet["route"] != "") & ~sheet["route"].isin(ROUTES + ["CANNOT_READ"])]
if len(bad_route):
    problems.append(f"invalid route values: {sorted(set(bad_route['route']))}")
no_type = sheet[(sheet["route"] == "SQL") & ~sheet["query_type"].isin(QUERY_TYPES)]
if len(no_type):
    problems.append(f"{len(no_type)} SQL rows have no valid query_type: {list(no_type['code'])[:10]}")
if problems:
    sys.exit("Please fix the sheet first:\n  - " + "\n  - ".join(problems))

questions = pd.read_csv(args.questions, dtype=str, keep_default_na=False)
data = sheet.merge(key, on="code").merge(questions, on=["id", "family_id"], how="left")
data["lang"] = data["notes"].apply(lambda n: note(n, "lang"))
data["hard"] = data["notes"].apply(lambda n: note(n, "hard"))
data = data.rename(columns={"route_x": "route2", "query_type_x": "type2", "route_y": "route1", "query_type_y": "type1"})

# ---------------- agreement ----------------
unreadable = data[data["route2"] == "CANNOT_READ"]
rated = data[data["route2"] != "CANNOT_READ"].copy()
n = len(rated)
agree_route = float((rated["route1"] == rated["route2"]).mean())
k_route, k_low, k_high = kappa_with_interval(rated["route1"], rated["route2"])

both_sql = rated[(rated["route1"] == "SQL") & (rated["route2"] == "SQL")]
k_type = kappa(both_sql["type1"], both_sql["type2"]) if len(both_sql) else float("nan")
agree_type = float((both_sql["type1"] == both_sql["type2"]).mean()) if len(both_sql) else float("nan")

per_language = []
for lang in ("en", "hinglish", "kannada"):
    rows = rated[rated["lang"] == lang]
    if len(rows):
        per_language.append((lang, len(rows), float((rows["route1"] == rows["route2"]).mean()), kappa(rows["route1"], rows["route2"])))

disagree = rated[(rated["route1"] != rated["route2"]) |
                 ((rated["route1"] == "SQL") & (rated["route2"] == "SQL") & (rated["type1"] != rated["type2"]))].copy()
out = disagree[["code", "id", "family_id", "question", "route1", "type1", "route2", "type2", "unsure", "comment", "lang", "hard"]].copy()
out.columns = ["code", "id", "family_id", "question", "annotator1_route", "annotator1_query_type",
               "annotator2_route", "annotator2_query_type", "unsure", "annotator2_comment", "lang", "hard"]
for col in ("final_route", "final_query_type", "decision_and_reason"):
    out[col] = ""
out.to_csv(args.disagreements, index=False, encoding="utf-8-sig")

confusion = pd.crosstab(rated["route1"], rated["route2"]).reindex(index=ROUTES, columns=ROUTES, fill_value=0)
pairs = (disagree[disagree["route1"] != disagree["route2"]]
         .groupby(["route1", "route2"]).size().sort_values(ascending=False))
by_hard = []
for tag in ("db_words", "sounds_sql", "vague", "no_keywords", "stock_word", "partial_match"):
    rows = rated[rated["hard"] == tag]
    if len(rows):
        by_hard.append((tag, len(rows), int((rows["route1"] == rows["route2"]).sum())))
unsure_rows = rated[rated["unsure"].str.upper() == "Y"]

# ---------------- the report ----------------
L = ["# Inter-annotator agreement report", "",
     f"Generated by `src/compute_kappa.py` on {datetime.date.today().isoformat()} from `{args.sheet}`.",
     f"Annotator 1: the AI assistant that drafted the dataset (`claude_draft`). Annotator 2: {args.annotator}. "
     "Annotator 2 labelled the questions blind (no labels, shuffled, opaque codes).", "",
     "## Result", "",
     f"- Questions in the sample: {len(data)} (one per family). Labelled by annotator 2: **{n}**. Marked CANNOT_READ: {len(unreadable)}"
     + (f" ({', '.join(f'{lang}: {int(c)}' for lang, c in unreadable['lang'].value_counts().items())})" if len(unreadable) else "") + ".",
     f"- **Route agreement: {100 * agree_route:.0f}% ({int((rated['route1'] == rated['route2']).sum())} of {n}).**",
     f"- **Cohen's kappa for the route: {fmt(k_route)}** (95% bootstrap interval {fmt(k_low)} to {fmt(k_high)}), "
     f"read as *{band(k_route)}* on the Landis and Koch scale.",
     f"- Query type (only the {len(both_sql)} questions both called SQL): agreement "
     f"{'n/a' if np.isnan(agree_type) else f'{100 * agree_type:.0f}%'}, kappa {fmt(k_type)}.", "",
     "## Per language", "", "| Language | Questions | Route agreement | Kappa |", "|---|---:|---:|---:|"]
L += [f"| {lang} | {size} | {100 * agree:.0f}% | {fmt(k)} |" for lang, size, agree, k in per_language]
L += ["", "## Where the two annotators differ", "",
      "Rows are annotator 1, columns are annotator 2:", "", "```", confusion.to_string(), "```", ""]
if len(pairs):
    L += ["Route disagreements by pair: " + "; ".join(f"annotator 1 {a} vs annotator 2 {b}: {c}" for (a, b), c in pairs.items()) + ".", ""]
L += [f"- Total disagreements to resolve: **{len(disagree)}** (route differs, or both said SQL with a different query type). "
      f"They are listed in `{args.disagreements}`, with empty columns for the final decision.",
      f"- Rows annotator 2 marked as unsure: {len(unsure_rows)}; of those, annotator 1 and 2 agreed on the route in "
      f"{int((unsure_rows['route1'] == unsure_rows['route2']).sum())}."]
if by_hard:
    L += ["", "## Agreement on the hard cases (route, percent only: the groups are small)", "",
          "| Hard-case group | Questions | Same route |", "|---|---:|---:|"]
    L += [f"| {tag} | {size} | {same} |" for tag, size, same in by_hard]
L += ["", "## How to read this honestly", "",
      "- **Small sample.** With about 100 questions the kappa interval is wide. Per-language and per-group numbers are smaller still. Do not over-read a difference between two small numbers.",
      "- **Not a random sample.** Hinglish and Kannada are over-represented, hard cases were picked first, and only one question per family was used. The overall kappa therefore describes this mix, not the whole dataset.",
      "- **Kappa depends on how common each label is.** Compare it with the percent agreement.",
      "- **Typo questions were not in the sample**, so agreement on misspelt questions was not measured.",
      "- **One annotator is an AI assistant that also wrote the questions.** Its labels may share the writer's blind spots. A disagreement is evidence of an unclear rule or a label error, not proof that annotator 2 is wrong.",
      "", "## Next steps", "",
      "1. Annotator 1's reviewer and annotator 2 meet and go through `disagreements.csv`, using `docs/annotation_guidelines.md`.",
      "2. For each row, record `final_route`, `final_query_type` and the reason. Do not decide by who is more senior; decide by the written rule.",
      "3. If a rule was unclear, rewrite it in the guidelines, then check the other questions that the rule affects.",
      "4. Update `data/questions.csv` with the final labels (set `annotator` to `resolved`), run `python src/check_dataset.py`, then freeze with `python src/freeze_dataset.py`."]
open(args.report, "w", encoding="utf-8").write("\n".join(L) + "\n")

print("\n".join(L[:14]))
print(f"\nSaved {args.report} and {args.disagreements} ({len(disagree)} disagreements)")
