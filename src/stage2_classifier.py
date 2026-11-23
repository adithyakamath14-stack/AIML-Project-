"""
stage2_classifier.py  (New Day 19)
----------------------------------
Stage 2: for a question that is truly an SQL question, which of the 7 query types is it?
(top_products, total_revenue, product_sales, slow_or_unsold_products, sales_by_period, top_customers, returns_summary)

Data and folds
  - Gold-SQL questions of the DEVELOPMENT set (train + validation). The test split is never loaded (asserted).
  - The family-grouped folds saved on Day 14 (data/results/cv_oof_predictions.csv, column `fold`) are reused, so a family is never
    split across folds and Stage 2 lines up with the Stage 1 predictions for the pipeline (Day 21).
Models
  - majority class (floor)
  - S2-B1: word TF-IDF (1-2 grams) + logistic regression
  - S2-B2: word + character TF-IDF + logistic regression (the Stage 1 winner, chosen again by a rule fixed BEFORE running:
           use B2 unless B1 beats it on macro F1 with a paired 95% family-bootstrap interval that excludes zero)
  - S2-B2P: S2-B2 plus the one hard constraint that the query types themselves impose: product_sales is the only type with a
           product slot, so if the product matcher (src/product_matcher.py) finds a product the type is product_sales, and if it
           finds none product_sales is not allowed (the best of the other six types is used). Decision rule fixed BEFORE running:
           adopt B2P if its macro F1 beats S2-B2 with a paired 95% interval that excludes zero.
  - NESTED tuning of C (1, 10, 100, 1000) by 3-fold grouped cross-validation inside each training fold.
Reported separately from Stage 1 and from slot filling (docs/results_slots.md), as the plan requires: query-type accuracy
is measured here on questions whose gold route is SQL ("Stage 2 given a correct Stage 1").

Outputs
  docs/results_stage2.md
  data/results/stage2_oof_predictions.csv
  models/query_type_B2.joblib    final model fitted on ALL development SQL questions (used by the pipeline on Day 21)
Run from the project root:   python src/stage2_classifier.py
"""

import datetime
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline, make_union

warnings.filterwarnings("ignore")
SEED, BOOTSTRAPS = 0, 2000
C_GRID = [1, 10, 100, 1000]            # widened after C = 100 (the old upper edge) was chosen in every fold on the first run
TYPES = ["top_products", "total_revenue", "product_sales", "slow_or_unsold_products", "sales_by_period", "top_customers", "returns_summary"]

questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
folds = pd.read_csv("data/results/cv_oof_predictions.csv", dtype=str)[["id", "fold"]]
data = questions.merge(splits[["id", "split"]], on="id").merge(folds, on="id")
assert "test" not in set(data.split), "the test split must not be used before Day 26"
data = data[data.route == "SQL"].reset_index(drop=True)
data["fold"] = data.fold.astype(int)
data["lang"] = data.notes.str.extract(r"lang=(\w+)")[0]
X, y, families, fold = data.question.to_numpy(), data.query_type.to_numpy(), data.family_id.to_numpy(), data.fold.to_numpy()
print(f"{len(data)} development SQL questions in {data.family_id.nunique()} families; types: {data.query_type.value_counts().to_dict()}")


def make_model(kind):
    word = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    features = word if kind == "B1" else make_union(word, TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True))
    return make_pipeline(features, LogisticRegression(max_iter=5000, random_state=SEED))


def fit_tuned(kind, X_train, y_train, groups):
    search = GridSearchCV(make_model(kind), {"logisticregression__C": C_GRID}, cv=StratifiedGroupKFold(3, shuffle=True, random_state=SEED),
                          scoring="f1_macro", refit=True)
    search.fit(X_train, y_train, groups=groups)
    return search.best_estimator_, search.best_params_["logisticregression__C"]


# ------------------------------------------------------------------ out-of-fold predictions
pred = {"floor": np.empty(len(data), dtype=object), "B1": np.empty(len(data), dtype=object), "B2": np.empty(len(data), dtype=object), "B2P": np.empty(len(data), dtype=object)}
proba = {"B1": np.zeros((len(data), len(TYPES))), "B2": np.zeros((len(data), len(TYPES)))}
chosen = {"B1": [], "B2": []}
for k in range(int(fold.max()) + 1):
    train, test = fold != k, fold == k
    pred["floor"][test] = pd.Series(y[train]).mode()[0]
    for kind in ["B1", "B2"]:
        model, c = fit_tuned(kind, X[train], y[train], families[train])
        chosen[kind].append(c)
        labels = list(model.classes_)
        pred[kind][test] = model.predict(X[test])
        p = model.predict_proba(X[test])
        for j, t in enumerate(TYPES):
            proba[kind][test, j] = p[:, labels.index(t)] if t in labels else 0.0
    print(f"  fold {k + 1}: {test.sum()} held-out questions, chosen C: B1={chosen['B1'][-1]}, B2={chosen['B2'][-1]}")

# B2P: B2 plus the product constraint (see the docstring). The matcher is rule-based, so no fold logic is needed for it.
from product_matcher import ProductMatcher  # noqa: E402
matcher = ProductMatcher()
product_found = np.array([matcher.match(q).status == "found" for q in X])
masked = proba["B2"].copy()
masked[:, TYPES.index("product_sales")] = -1.0                       # product_sales is not allowed without a product
pred["B2P"] = np.where(product_found, "product_sales", np.array(TYPES, dtype=object)[masked.argmax(axis=1)])
print(f"  product found in {product_found.sum()} of {len(data)} questions; gold product_sales: {(y == 'product_sales').sum()}")

# ------------------------------------------------------------------ metrics with family bootstrap
family_index = {f: np.where(families == f)[0] for f in np.unique(families)}
family_list = list(family_index)
rng = np.random.default_rng(SEED)
draws = [np.concatenate([family_index[family_list[i]] for i in rng.integers(0, len(family_list), len(family_list))]) for _ in range(BOOTSTRAPS)]


def metric(rows, kind, what):
    if what == "acc":
        return accuracy_score(y[rows], pred[kind][rows])
    return f1_score(y[rows], pred[kind][rows], average="macro", labels=TYPES, zero_division=0)


def interval(values):
    return np.percentile(values, 2.5), np.percentile(values, 97.5)


all_rows = np.arange(len(data))
table = {}
for kind in ["floor", "B1", "B2", "B2P"]:
    acc, f1 = metric(all_rows, kind, "acc"), metric(all_rows, kind, "f1")
    boot_acc, boot_f1 = [metric(d, kind, "acc") for d in draws], [metric(d, kind, "f1") for d in draws]
    table[kind] = (acc, interval(boot_acc), f1, interval(boot_f1))
paired = [metric(d, "B1", "f1") - metric(d, "B2", "f1") for d in draws]
paired_diff = metric(all_rows, "B1", "f1") - metric(all_rows, "B2", "f1")
paired_lo, paired_hi = interval(paired)
b1_clearly_better = paired_lo > 0
chosen_kind = "B1" if b1_clearly_better else "B2"
paired_p = [metric(d, "B2P", "f1") - metric(d, chosen_kind, "f1") for d in draws]
paired_p_diff = metric(all_rows, "B2P", "f1") - metric(all_rows, chosen_kind, "f1")
paired_p_lo, paired_p_hi = interval(paired_p)
final_kind = "B2P" if paired_p_lo > 0 else chosen_kind
NAMES = {"floor": "Most common type (floor)", "B1": "S2-B1: word TF-IDF + LR", "B2": "S2-B2: word + char TF-IDF + LR",
         "B2P": "S2-B2P: S2-B2 + product constraint"}

# per language, per class, confusion (for the chosen model)
by_language = {lang: data.index[data.lang == lang].to_numpy() for lang in ["en", "hinglish", "kannada"]}
precision, recall, f1_class, support = precision_recall_fscore_support(y, pred[final_kind], labels=TYPES, zero_division=0)
matrix = confusion_matrix(y, pred[final_kind], labels=TYPES)
errors = data[pred[final_kind] != y].copy()
errors["predicted"] = pred[final_kind][pred[final_kind] != y]

# final model on all development SQL questions, for the pipeline
final_model, final_c = fit_tuned(chosen_kind, X, y, families)
joblib.dump({"model": final_model, "types": TYPES, "kind": chosen_kind, "C": final_c, "product_constraint": final_kind == "B2P", "trained_on": "development SQL questions (train + validation)"},
            f"models/query_type_{chosen_kind}.joblib")

out = data[["id", "family_id", "split", "lang", "fold", "question", "query_type"]].copy()
out["pred_B1"], out["pred_B2"], out["pred_B2P"] = pred["B1"], pred["B2"], pred["B2P"]
for j, t in enumerate(TYPES):
    out[f"proba_B2_{t}"] = proba["B2"][:, j]
out.to_csv("data/results/stage2_oof_predictions.csv", index=False)

# ------------------------------------------------------------------ report
L = ["# Stage 2 results (New Day 19): which query type is an SQL question?", "",
     f"Generated by `src/stage2_classifier.py` on {datetime.date.today()}.", "",
     "> **Provisional.** Labels are unreviewed (Day 10 waits for a second annotator). Measured on the gold-SQL questions of the development set "
     f"({len(data)} questions in {data.family_id.nunique()} families, train + validation), out-of-fold: every question is predicted by a model that never saw it or its family. "
     "This is Stage 2 **given a correct Stage 1 route**. The **test split was not used.** Intervals resample families.", "",
     "## Pooled out-of-fold results", "", "| Model | Accuracy (95% interval) | Macro F1 (95% interval) |", "|---|---|---|"]
for kind in ["floor", "B1", "B2", "B2P"]:
    acc, (alo, ahi), f1, (flo, fhi) = table[kind]
    L.append(f"| {NAMES[kind]} | {acc:.1%} ({alo:.1%}-{ahi:.1%}) | {f1:.3f} ({flo:.3f}-{fhi:.3f}) |")
L += ["", f"Rule fixed before running: use B2 (as in Stage 1) unless B1 beats it on macro F1 with a paired 95% interval that excludes zero. "
      f"B1 minus B2 macro F1 = {paired_diff:+.3f} ({paired_lo:+.3f} to {paired_hi:+.3f}), so **{chosen_kind} goes forward**"
      f"{' (the intervals overlap zero: they cannot be told apart, and B2 is the pre-chosen default)' if not b1_clearly_better and paired_lo < 0 < paired_hi else ''}.",
      f"Second rule fixed before running: adopt the product constraint (B2P) if it beats {chosen_kind} on macro F1 with a paired 95% interval that excludes zero. "
      f"B2P minus {chosen_kind} macro F1 = {paired_p_diff:+.3f} ({paired_p_lo:+.3f} to {paired_p_hi:+.3f}), so **{final_kind} is the Stage 2 method carried forward**"
      f"{'' if paired_p_lo > 0 else ' (the constraint is not clearly better)'}. "
      "The constraint is a design rule, not a learned effect: product_sales is the only query type with a product slot, so a product must be found for it. "
      "It depends on the product matcher: where the matcher misses a product (see docs/results_slots.md) the constraint turns a right answer into a wrong one.",
      f"Chosen C per fold: B1: {', '.join(map(str, chosen['B1']))}; B2: {', '.join(map(str, chosen['B2']))}.", "",
      f"## By language ({NAMES[final_kind]})", "", "| Language | Questions | Accuracy (95% interval) |", "|---|---:|---|"]
for lang, rows in by_language.items():
    boot = [accuracy_score(y[np.intersect1d(d, rows)], pred[final_kind][np.intersect1d(d, rows)]) for d in draws if len(np.intersect1d(d, rows))]
    lo, hi = interval(boot)
    L.append(f"| {lang} | {len(rows)} | {accuracy_score(y[rows], pred[final_kind][rows]):.1%} ({lo:.1%}-{hi:.1%}) |")
L += ["", "## By query type", "", "| Query type | Questions | Precision | Recall | F1 |", "|---|---:|---:|---:|---:|"]
for j, t in enumerate(TYPES):
    L.append(f"| {t} | {support[j]} | {precision[j]:.2f} | {recall[j]:.2f} | {f1_class[j]:.2f} |")
L += ["", "## Confusion matrix (rows: gold type, columns: predicted type)", "", "| gold \\ predicted | " + " | ".join(t.replace("_", " ") for t in TYPES) + " |",
      "|---|" + "---:|" * len(TYPES)]
for j, t in enumerate(TYPES):
    L.append(f"| {t} | " + " | ".join(str(v) if v else "." for v in matrix[j]) + " |")
L += ["", f"## Every mistake ({len(errors)} of {len(data)})", ""]
if len(errors):
    L += ["| Question | Gold | Predicted | Language |", "|---|---|---|---|"] + [f"| {r.question} | {r.query_type} | {r.predicted} | {r.lang} |" for r in errors.itertuples()]
else:
    L.append("None.")
L += ["", "## Caveats", "",
      "- **How the product constraint came about.** I thought of it after seeing S2-B2's first-run mistakes (several product_sales questions about revenue were sent to total_revenue). "
      "The rule for adopting it was written before it was run, and it is justified by the definition of the types rather than by fitting, but it is still a development-set choice. "
      "Its benefit is small (the interval's lower end is barely above zero).",
      "- **The regularisation grid was widened** from [1, 10, 100] to [1, 10, 100, 1000] after the first run, because the top value was chosen in every fold. All numbers above use the wider grid.",
      "- **Near-minimal pairs by design.** The dataset deliberately contains pairs such as `Revenue for the last 7 days` (total_revenue) and `Daily revenue for the past 7 days` (sales_by_period). "
      "Families keep paraphrases together, but a model can still find near-duplicates of a held-out question in other families, so accuracy is probably optimistic.",
      "- **Unreviewed labels** and an AI-drafted question set: the type boundaries (for example 'what moved the quickest' as top_products versus 'which items are not selling' as slow_or_unsold) are the author's reading. A second annotator may disagree; agreement on `query_type` was meant to be measured on Day 10.",
      "- **Kannada has few examples** per type (the whole development set has 28 Kannada SQL questions), so its interval is wide.",
      "- **Probabilities are not calibrated and not used yet.** The pipeline could ask a clarification when Stage 2 is unsure; that is not designed or evaluated here.",
      "- Only questions that are truly SQL are scored. A non-SQL question that Stage 1 sends to SQL gets a query type anyway; that cost is measured by the pipeline on Day 21."]
open("docs/results_stage2.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L[:20]))
print(errors[["question", "query_type", "predicted", "lang"]].to_string() if len(errors) else "no errors")
