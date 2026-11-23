"""
cross_validation.py
-------------------
Group-aware 5-fold cross-validation of the Stage 1 router over ALL labelled development questions
(train + validation = 612 questions in 250 families). The TEST split is never loaded.

Why: the single validation split (152 questions) gives wide, noisy comparisons. Here every question is
predicted once by a model that never saw it or any question from its family, so there are four times as many
out-of-fold predictions to compare models on.

  - Folds: StratifiedGroupKFold(5), groups = family_id, so a family is never split across folds.
  - Models: A keyword rules (no training), B1 word TF-IDF + LR, B2 word + character TF-IDF + LR,
           C MiniLM embeddings + LR, and a "most common route" floor.
  - NESTED tuning: inside each training fold, the regularisation C (1, 10 or 100) is chosen by 3-fold grouped
    cross-validation on that training fold only. The held-out fold never influences any choice.
  - Which classifier goes forward to the proposed method (model D)? A rule fixed BEFORE running:
      the highest pooled macro F1 among B1, B2, C wins if its paired 95% interval over every other candidate
      excludes zero. Otherwise all models that cannot be told apart are tied, and the tie goes to the lower
      rate of non-SQL questions sent to SQL, then to the simpler model (B1, then B2, then C).
  - Calibration re-check (promised on Day 13): sigmoid and isotonic calibration of the out-of-fold probabilities,
    cross-fitted over the same folds, on 612 questions instead of 152.

Outputs
  docs/results_cross_validation.md
  data/results/cv_oof_predictions.csv                 out-of-fold predictions and probabilities (for the deferral model, Day 16)
  data/results/cv_oof_calibrated_probabilities.csv    cross-fitted calibrated probabilities (long format)

Run from the project root:   python src/cross_validation.py
"""

import datetime
import hashlib
import warnings

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline, make_union

from keyword_router import keyword_router

warnings.filterwarnings("ignore")
SEED, BOOTSTRAPS, N_FOLDS = 0, 2000, 5
CLASSES = ["CLARIFY", "GENERAL", "SQL"]                  # the order scikit-learn uses in probability columns
SQL = CLASSES.index("SQL")
C_GRID = [1, 10, 100]
EMBED_CACHE = "data/cache/minilm_train_validation.npz"
MODELS = ["floor", "A", "B1", "B2", "C"]
NAMES = {"floor": "Majority class (floor)", "A": "A: keyword rules", "B1": "B1: word TF-IDF + LR",
         "B2": "B2: word + char TF-IDF + LR", "C": "C: MiniLM embeddings + LR"}
CANDIDATES = ["B1", "B2", "C"]                           # models that produce probabilities; in order of simplicity

# ------------------------------------------------------------------ data: development questions only
questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
data = questions.merge(splits[["id", "split"]], on="id")
data = data[data["split"].isin(["train", "validation"])].reset_index(drop=True)      # the test split is never loaded
assert set(data["split"]) <= {"train", "validation"}
data["lang"] = data["notes"].str.extract(r"lang=(\w+)")[0]
data["hard"] = data["notes"].str.extract(r"hard=(\w+)")[0].fillna("")
y_text = data["route"].to_numpy()
y = np.array([CLASSES.index(r) for r in y_text])
families = data["family_id"].to_numpy()
texts = data["question"]
print(f"development questions: {len(data)} in {data['family_id'].nunique()} families "
      f"(train {int((data['split'] == 'train').sum())}, validation {int((data['split'] == 'validation').sum())}); test split not loaded")

stored = np.load(EMBED_CACHE, allow_pickle=False)
cached = {(i, h): v for i, h, v in zip(stored["ids"], stored["hashes"], stored["vectors"])}
X_embedding = np.stack([cached[(i, hashlib.sha1(q.encode("utf-8")).hexdigest())] for i, q in zip(data["id"], data["question"])])


def pipeline(kind):
    word = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    features = word if kind == "word" else make_union(word, TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True))
    return make_pipeline(features, LogisticRegression(max_iter=3000, random_state=SEED))


def tuned(estimator, parameter):
    inner = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=SEED)
    return GridSearchCV(estimator, {parameter: C_GRID}, cv=inner, scoring="f1_macro", refit=True)


# ------------------------------------------------------------------ the outer cross-validation
outer = StratifiedGroupKFold(n_splits=N_FOLDS, shuffle=True, random_state=SEED)
fold_of = np.full(len(data), -1)
pred = {m: np.zeros(len(data), dtype=int) for m in MODELS}
proba = {m: np.zeros((len(data), 3)) for m in CANDIDATES}
chosen_C = {m: [] for m in CANDIDATES}
for fold, (train_index, test_index) in enumerate(outer.split(data, y_text, groups=families)):
    fold_of[test_index] = fold
    pred["floor"][test_index] = np.bincount(y[train_index]).argmax()
    pred["A"][test_index] = [CLASSES.index(keyword_router(q)) for q in texts.iloc[test_index]]
    for model, kind in (("B1", "word"), ("B2", "word+char")):
        search = tuned(pipeline(kind), "logisticregression__C").fit(texts.iloc[train_index], y_text[train_index], groups=families[train_index])
        assert list(search.classes_) == CLASSES
        proba[model][test_index] = search.predict_proba(texts.iloc[test_index])
        chosen_C[model].append(search.best_params_["logisticregression__C"])
    search = tuned(LogisticRegression(max_iter=3000, random_state=SEED), "C").fit(X_embedding[train_index], y_text[train_index], groups=families[train_index])
    proba["C"][test_index] = search.predict_proba(X_embedding[test_index])
    chosen_C["C"].append(search.best_params_["C"])
    for model in CANDIDATES:
        pred[model][test_index] = proba[model][test_index].argmax(axis=1)
    print(f"  fold {fold + 1}/{N_FOLDS} done: {len(test_index)} held-out questions, chosen C = "
          f"{ {m: chosen_C[m][-1] for m in CANDIDATES} }")


# ------------------------------------------------------------------ measures (fast, numpy)
def macro_f1(t, p):
    cm = np.bincount(t * 3 + p, minlength=9).reshape(3, 3)
    tp = np.diag(cm).astype(float)
    precision, recall = tp / np.maximum(cm.sum(0), 1), tp / np.maximum(cm.sum(1), 1)
    f1 = np.where(precision + recall > 0, 2 * precision * recall / np.maximum(precision + recall, 1e-12), 0.0)
    return f1.mean()


def accuracy(t, p):
    return float((t == p).mean())


def sql_sent_wrongly(t, p):
    return int(((p == SQL) & (t != SQL)).sum())


# per-fold table
fold_f1 = {m: [macro_f1(y[fold_of == k], pred[m][fold_of == k]) for k in range(N_FOLDS)] for m in MODELS}
fold_acc = {m: [accuracy(y[fold_of == k], pred[m][fold_of == k]) for k in range(N_FOLDS)] for m in MODELS}

# family bootstrap on the pooled out-of-fold predictions
rng = np.random.default_rng(SEED)
by_family = [np.where(families == f)[0] for f in np.unique(families)]
draws = {m: {"f1": [], "acc": []} for m in MODELS}
for _ in range(BOOTSTRAPS):
    pick = np.concatenate([by_family[i] for i in rng.integers(0, len(by_family), len(by_family))])
    for m in MODELS:
        draws[m]["f1"].append(macro_f1(y[pick], pred[m][pick]))
        draws[m]["acc"].append(accuracy(y[pick], pred[m][pick]))
interval = lambda values: (float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5)))
pooled_f1 = {m: macro_f1(y, pred[m]) for m in MODELS}


def difference(x, z):
    """pooled macro-F1 difference x minus z, with a paired 95% interval"""
    return pooled_f1[x] - pooled_f1[z], interval(np.array(draws[x]["f1"]) - np.array(draws[z]["f1"]))


# ------------------------------------------------------------------ the pre-registered selection rule
ranked = sorted(CANDIDATES, key=lambda m: -pooled_f1[m])
best = ranked[0]
others = [m for m in CANDIDATES if m != best]
clearly_better = all(difference(best, m)[1][0] > 0 for m in others)
if clearly_better:
    chosen, tied, why = best, [best], f"{best} has the highest pooled macro F1 and a paired interval that excludes zero against both other candidates."
else:
    tied = [best] + [m for m in others if difference(best, m)[1][0] <= 0]      # not clearly worse than the best one
    rate = {m: sql_sent_wrongly(y, pred[m]) for m in tied}
    lowest = min(rate.values())
    finalists = [m for m in tied if rate[m] == lowest]
    chosen = min(finalists, key=CANDIDATES.index)
    why = (f"{best} has the highest pooled macro F1 but is not clearly better than {', '.join(m for m in tied if m != best) or 'the others'} "
           f"(a paired interval includes zero). Tied: {', '.join(tied)}. Tie-break 1, fewest non-SQL questions sent to SQL: "
           + ", ".join(f"{m} {rate[m]}" for m in tied) + f". Tie-break 2, the simpler model: {chosen}.")


# ------------------------------------------------------------------ calibration re-check on 612 out-of-fold predictions
class ProbabilityPassThrough(ClassifierMixin, BaseEstimator):
    """A stand-in 'model' whose input already IS a probability table, so the calibrator can be fitted on stored probabilities."""
    def __init__(self, classes=None):
        self.classes = classes

    def fit(self, X=None, y=None):
        self.classes_ = np.array(self.classes)
        return self

    def predict_proba(self, X):
        return np.asarray(X)

    def predict(self, X):
        return self.classes_[np.asarray(X).argmax(axis=1)]


def calibration_measures(P, truth):
    n = len(truth)
    confidence, correct = P.max(axis=1), (P.argmax(axis=1) == truth)
    bins = np.minimum((confidence * 10).astype(int), 9)
    ece = sum((bins == b).mean() * abs(correct[bins == b].mean() - confidence[bins == b].mean()) for b in range(10) if (bins == b).any())
    return {"accuracy": correct.mean(), "mean confidence": confidence.mean(), "ECE": ece,
            "Brier": ((P - np.eye(3)[truth]) ** 2).sum(axis=1).mean(),
            "log loss": -np.log(np.clip(P[np.arange(n), truth], 1e-15, 1.0)).mean()}


calibrated = {}
for model in CANDIDATES:
    calibrated[(model, "uncalibrated")] = proba[model]
    for method in ("sigmoid", "isotonic"):
        out = np.zeros((len(data), 3))
        for k in range(N_FOLDS):
            fit_index, hold_index = np.where(fold_of != k)[0], np.where(fold_of == k)[0]
            calibrator = CalibratedClassifierCV(FrozenEstimator(ProbabilityPassThrough(CLASSES).fit()), method=method)
            calibrator.fit(proba[model][fit_index], y_text[fit_index])
            out[hold_index] = calibrator.predict_proba(proba[model][hold_index])
        calibrated[(model, method)] = out
cal_table = {key: calibration_measures(P, y) for key, P in calibrated.items()}
cal_draws = {}
rng = np.random.default_rng(SEED)
for _ in range(BOOTSTRAPS):
    pick = np.concatenate([by_family[i] for i in rng.integers(0, len(by_family), len(by_family))])
    for model in CANDIDATES:
        base = calibration_measures(calibrated[(model, "uncalibrated")][pick], y[pick])
        for method in ("sigmoid", "isotonic"):
            m = calibration_measures(calibrated[(model, method)][pick], y[pick])
            for key in ("ECE", "Brier", "log loss"):
                cal_draws.setdefault((model, method, key), []).append(m[key] - base[key])

# ------------------------------------------------------------------ save predictions
frame = data[["id", "family_id", "split", "route", "lang", "hard"]].copy()
frame["fold"] = fold_of
for m in MODELS:
    frame[f"pred_{m}"] = [CLASSES[i] for i in pred[m]]
for m in CANDIDATES:
    for j, c in enumerate(CLASSES):
        frame[f"proba_{m}_{c}"] = proba[m][:, j]
frame.to_csv("data/results/cv_oof_predictions.csv", index=False)
pieces = []
for (model, method), P in calibrated.items():
    part = data[["id", "family_id", "route"]].copy()
    part["model"], part["method"], part["fold"] = model, method, fold_of
    for j, c in enumerate(CLASSES):
        part[f"p_{c}"] = P[:, j]
    pieces.append(part)
pd.concat(pieces).to_csv("data/results/cv_oof_calibrated_probabilities.csv", index=False)

# ------------------------------------------------------------------ the report
mean_std = lambda values: f"{np.mean(values):.3f} ± {np.std(values, ddof=1):.3f}"
non_sql = int((y != SQL).sum())
is_sql = int((y == SQL).sum())
L = ["# Cross-validation results (group-aware 5-fold, train + validation)", "",
     f"Generated by `src/cross_validation.py` on {datetime.date.today().isoformat()}.", "",
     "> **Provisional.** Labels are unreviewed (Day 10 is waiting for a second annotator). The **test split was not used**.", "",
     f"- {len(data)} development questions in {data['family_id'].nunique()} families. Folds keep each family together. Every question is predicted by a model that never saw it or its family.",
     f"- **Nested tuning:** inside each training fold the regularisation C was chosen from {C_GRID} by 3-fold grouped cross-validation on that training fold only. "
     "Chosen C per fold: " + "; ".join(f"{m}: {', '.join(str(c) for c in chosen_C[m])}" for m in CANDIDATES) + ".",
     "- Model A has no training; its rules were refined on the train split only, so a few of these questions (those in train) influenced the rules. This makes A slightly optimistic here.", "",
     "## Macro F1 per fold", "", "| Fold | Questions | " + " | ".join(NAMES[m] for m in MODELS) + " |", "|---|---:|" + "---:|" * len(MODELS)]
for k in range(N_FOLDS):
    L.append(f"| {k + 1} | {int((fold_of == k).sum())} | " + " | ".join(f"{fold_f1[m][k]:.3f}" for m in MODELS) + " |")
L += ["| **mean ± std over folds** | | " + " | ".join(f"**{mean_std(fold_f1[m])}**" for m in MODELS) + " |", "",
      "The standard deviation is across the 5 folds. It shows how much the score moves with which families are held out.", "",
      "## Pooled out-of-fold results (all 612 predictions; 95% intervals resample families)", "",
      "| Model | Accuracy | Macro F1 | Non-SQL sent to SQL | SQL not sent to SQL |", "|---|---:|---:|---:|---:|"]
for m in MODELS:
    a_lo, a_hi = interval(draws[m]["acc"])
    f_lo, f_hi = interval(draws[m]["f1"])
    L.append(f"| {NAMES[m]} | {accuracy(y, pred[m]):.3f} ({a_lo:.2f}-{a_hi:.2f}) | **{pooled_f1[m]:.3f}** ({f_lo:.2f}-{f_hi:.2f}) | "
             f"{sql_sent_wrongly(y, pred[m])} of {non_sql} ({100 * sql_sent_wrongly(y, pred[m]) / non_sql:.1f}%) | "
             f"{int(((pred[m] != SQL) & (y == SQL)).sum())} of {is_sql} |")
L += ["", "### Differences in pooled macro F1 (paired)", "", "| Comparison | Difference | 95% interval | Clear? |", "|---|---:|---|---|"]
for x, z in (("B1", "A"), ("B2", "A"), ("C", "A"), ("B2", "B1"), ("C", "B1"), ("C", "B2")):
    d, (lo, hi) = difference(x, z)
    L.append(f"| {x} minus {z} | {d:+.3f} | {lo:+.3f} to {hi:+.3f} | {'**yes**' if lo > 0 or hi < 0 else 'no'} |")
L += ["", "## Which classifier goes forward to the proposed method (model D)?", "",
      "Rule fixed before running: the highest pooled macro F1 among B1, B2 and C wins if it is clearly better than both others (paired interval excludes zero). "
      "Otherwise the models that cannot be told apart are tied; the tie goes to the lower rate of non-SQL questions sent to SQL, then to the simpler model.", "",
      f"**Chosen: {NAMES[chosen]}.** {why}", ""]

# per language and per hard-case group (pooled out-of-fold)
L += ["## By language (pooled out-of-fold; accuracy / macro F1)", "", "| Language | Questions | " + " | ".join(NAMES[m] for m in MODELS[1:]) + " |", "|---|---:|" + "---:|" * 4]
for lang in ("en", "hinglish", "kannada"):
    mask = (data["lang"] == lang).to_numpy()
    L.append(f"| {lang} | {int(mask.sum())} | " + " | ".join(f"{accuracy(y[mask], pred[m][mask]):.2f} / {macro_f1(y[mask], pred[m][mask]):.2f}" for m in MODELS[1:]) + " |")
L += ["", "## By hard-case group (pooled out-of-fold; accuracy)", "", "| Group | Questions | " + " | ".join(NAMES[m] for m in MODELS[1:]) + " |", "|---|---:|" + "---:|" * 4]
for tag in ("db_words", "sounds_sql", "vague", "no_keywords", "stock_word", "partial_match"):
    mask = (data["hard"] == tag).to_numpy()
    if mask.any():
        L.append(f"| {tag} | {int(mask.sum())} | " + " | ".join(f"{accuracy(y[mask], pred[m][mask]):.2f}" for m in MODELS[1:]) + " |")
L += ["", "Groups under about 30 questions give wide intervals; read small differences as noise.", ""]

# Model A was tuned on TRAIN-split questions, so it is only a fair test on the validation-split questions
is_train = (data["split"] == "train").to_numpy()
L += ["## By original split (pooled out-of-fold; accuracy / macro F1)", "",
      "**Model A's rules were refined by studying errors on the train split.** On the train-split questions it is therefore optimistic; "
      "the validation-split questions are the only ones it never influenced. The trained models are cross-validated, so they are fair on both.", "",
      "| Original split | Questions | " + " | ".join(NAMES[m] for m in MODELS[1:]) + " |", "|---|---:|" + "---:|" * 4]
for label, mask in (("train (A was tuned here)", is_train), ("validation (A never saw these)", ~is_train)):
    L.append(f"| {label} | {int(mask.sum())} | " + " | ".join(f"{accuracy(y[mask], pred[m][mask]):.2f} / {macro_f1(y[mask], pred[m][mask]):.2f}" for m in MODELS[1:]) + " |")
L += [""]

# calibration re-check
L += ["## Calibration re-check on 612 out-of-fold predictions", "",
      "Day 13 could not separate the calibration methods on 152 questions. The same test on 612 questions (sigmoid and isotonic calibrators cross-fitted over the same family-grouped folds; "
      "95% intervals for the change from uncalibrated resample families):", "",
      "| Model | Method | Accuracy of the answer | ECE | Brier | Log loss | Mean confidence minus accuracy |", "|---|---|---:|---:|---:|---:|---:|"]
for model in CANDIDATES:
    for method in ("uncalibrated", "sigmoid", "isotonic"):
        t = cal_table[(model, method)]
        cells = []
        for key in ("ECE", "Brier", "log loss"):
            if method == "uncalibrated":
                cells.append(f"{t[key]:.3f}")
            else:
                lo, hi = interval(cal_draws[(model, method, key)])
                cells.append(f"{t[key]:.3f} ({t[key] - cal_table[(model, 'uncalibrated')][key]:+.3f}; {lo:+.3f} to {hi:+.3f}){' **clear**' if lo > 0 or hi < 0 else ''}")
        L.append(f"| {NAMES[model]} | {method} | {t['accuracy']:.3f} | " + " | ".join(cells) + f" | {t['mean confidence'] - t['accuracy']:+.3f} |")
L += ["", "(In brackets: change from uncalibrated, then its 95% interval. **clear** = the interval excludes zero. Negative = better.)", ""]
L += ["## Caveats", "",
      "- **Unreviewed labels**; every number depends on them.",
      "- **The out-of-fold probabilities of one fold come from models trained on the other folds, which include the questions a calibrator is later applied to.** This is standard practice but slightly optimistic for calibration.",
      "- The development questions include the validation split that was used for earlier model comparisons (Days 11 to 13); the test split is still untouched.",
      "- Route only. Query type and slots are Day 19."]
open("docs/results_cross_validation.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L[:12]))
print(f"\nMacro F1 (pooled): " + ", ".join(f"{m} {pooled_f1[m]:.3f}" for m in MODELS))
print(f"CHOSEN for model D: {chosen} | {why}")
print("\nSaved docs/results_cross_validation.md, data/results/cv_oof_predictions.csv, data/results/cv_oof_calibrated_probabilities.csv")
