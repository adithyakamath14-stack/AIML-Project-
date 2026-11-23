"""
deferral.py
-----------
The DEFERRAL MODEL (PROJECT_PLAN_v2, section 4) and the ordinary-thresholding BASELINE it must beat.

Router = Model B2 (chosen on Day 14). For every question we want a RISK SCORE: how likely is B2 to be wrong? Questions with a
high risk are deferred (the system asks for clarification) instead of being answered.

  D-baseline   ordinary confidence thresholding: risk = 1 - B2's (sigmoid-calibrated) confidence in the route it chose
  D            the PROPOSED method: a logistic regression that predicts "B2 is wrong" from the 49 default features of
               data/results/deferral_features.csv (confidence, disagreement between models, schema grounding, ambiguity cues,
               predicted route, and route-specific interactions)

PRE-SPECIFIED (written before running): the primary comparison is D versus the D-baseline. The other variants below are
secondary and exploratory:
  LR confidence only        the same learned model, but given only B2's confidence (is it the model or the signals?)
  LR no interactions        everything except the interaction features (was the Day 16 design needed?)
  LR per predicted route    three separate models, one per route B2 chose (the alternative to interactions)
  baseline (raw confidence) 1 - B2's uncalibrated highest probability (a sensitivity check)

How we avoid fooling ourselves
  - Every risk score is OUT-OF-FOLD: the family-grouped folds saved on Day 14. The model that scores a question was trained on the other folds.
  - The regularisation strength C is chosen INSIDE each training fold (3-fold grouped cross-validation), never on the held-out fold.
  - The test split is not in the table and is never loaded.
  - Intervals resample whole FAMILIES.
  - Known weakness: a held-out fold's features came from base classifiers that were trained on the other folds, which include the deferral model's
    training rows (standard "stacking" practice, slightly optimistic). The Day 14 base-classifier folds and these deferral folds are the same.

Outputs
  docs/results_deferral.md                     the report
  data/results/deferral_oof_risk.csv           out-of-fold risk scores of every variant (for the risk-coverage analysis, Day 18)
  models/deferral_<variant>.joblib             each variant fitted on all 612 development questions (for the final test, Day 26)

Run from the project root:   python src/deferral.py
"""

import datetime
import json
import os
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler  # noqa: F401  (the scaler is used inside deferral_utils)

from deferral_utils import C_GRID, fit_lr, oof_lr_risk  # noqa: F401

warnings.filterwarnings("ignore")
SEED, BOOTSTRAPS = 0, 2000
CLASSES = ["CLARIFY", "GENERAL", "SQL"]

table = pd.read_csv("data/results/deferral_features.csv", dtype={"id": str, "family_id": str})
spec = json.load(open("data/results/deferral_feature_groups.json"))
assert set(table["split"]) <= {"train", "validation"} and len(table) == 612, "development questions only"
ALL = spec["default_feature_set"]
NO_INTERACTION = [c for c in ALL if c not in spec["groups"]["interaction"]]
CONFIDENCE_ONLY = [c for c in ("conf_B2_max", "conf_B2sig_of_pred", "conf_B2_entropy", "conf_B2sig_entropy") if c in ALL]
y = table["error_B2"].to_numpy()
costly = table["costly_error_B2"].to_numpy()
fold = table["fold"].to_numpy()
groups = table["family_id"].to_numpy()
predicted = table["pred_B2"].to_numpy()
print(f"{len(table)} development questions; B2 wrong on {int(y.sum())} ({100 * y.mean():.1f}%), costly {int(costly.sum())}; "
      f"features: all {len(ALL)}, without interactions {len(NO_INTERACTION)}, confidence only {len(CONFIDENCE_ONLY)}")


def lr_risk(columns):
    return oof_lr_risk(table[columns].to_numpy(dtype=float), y, fold, groups)


def per_route_risk(columns):
    """One logistic regression per route B2 chose. A route with too few errors in the training folds falls back to the baseline score."""
    risk, chosen = np.zeros(len(table)), []
    X = table[columns].to_numpy(dtype=float)
    for k in range(5):
        for route in CLASSES:
            train = (fold != k) & (predicted == route)
            test = (fold == k) & (predicted == route)
            if not test.any():
                continue
            if y[train].sum() < 5 or (y[train] == 0).sum() < 5:
                risk[test] = 1 - table.loc[test, "conf_B2sig_of_pred"]
                chosen.append("baseline")
                continue
            model, c = fit_lr(X[train], y[train], groups[train])
            risk[test] = model.predict_proba(X[test])[:, 1]
            chosen.append(c)
    return risk, chosen


VARIANTS = {}                                                              # name -> (risk scores, chosen C per fold, description)
VARIANTS["baseline"] = (1 - table["conf_B2sig_of_pred"].to_numpy(), [], "D-baseline: 1 - calibrated confidence of the chosen route (ordinary thresholding)")
VARIANTS["baseline_raw"] = (1 - table["conf_B2_max"].to_numpy(), [], "sensitivity: 1 - uncalibrated highest probability")
VARIANTS["lr_confidence"] = (*lr_risk(CONFIDENCE_ONLY), f"secondary: logistic regression on B2's confidence only ({len(CONFIDENCE_ONLY)} features)")
VARIANTS["lr_no_interaction"] = (*lr_risk(NO_INTERACTION), f"secondary: logistic regression on all features except interactions ({len(NO_INTERACTION)})")
VARIANTS["D"] = (*lr_risk(ALL), f"PROPOSED (pre-specified): logistic regression on all {len(ALL)} default features, including interactions")
VARIANTS["lr_per_route"] = (*per_route_risk(NO_INTERACTION), "secondary: one logistic regression per predicted route")
LABEL = {"baseline": "D-baseline (calibrated confidence)", "baseline_raw": "baseline (raw confidence)", "lr_confidence": "LR: confidence only",
         "lr_no_interaction": "LR: all, no interactions", "D": "**D: LR, all features + interactions**", "lr_per_route": "LR: one model per predicted route"}

# ------------------------------------------------------------------ saved scores and models
os.makedirs("models", exist_ok=True)
frame = table[["id", "family_id", "split", "fold", "route", "pred_B2", "error_B2", "costly_error_B2"]].copy()
for name, (risk, _, _) in VARIANTS.items():
    frame[f"risk_{name}"] = risk
frame.to_csv("data/results/deferral_oof_risk.csv", index=False)
for name, columns in (("lr_confidence", CONFIDENCE_ONLY), ("lr_no_interaction", NO_INTERACTION), ("D", ALL)):
    model, c = fit_lr(table[columns].to_numpy(dtype=float), y, groups)
    joblib.dump({"features": columns, "model": model, "chosen_C": c, "fitted_on": "all 612 development questions"}, f"models/deferral_{name}.joblib")

# ------------------------------------------------------------------ measures
def auc(score, target):
    return roc_auc_score(target, score)


rng = np.random.default_rng(SEED)
by_family = [np.where(groups == f)[0] for f in np.unique(groups)]
boot = {n: {"err": [], "costly": [], "ap": []} for n in VARIANTS}
for _ in range(BOOTSTRAPS):
    pick = np.concatenate([by_family[i] for i in rng.integers(0, len(by_family), len(by_family))])
    if y[pick].min() == y[pick].max() or costly[pick].min() == costly[pick].max():
        continue
    for n, (risk, _, _) in VARIANTS.items():
        boot[n]["err"].append(auc(risk[pick], y[pick]))
        boot[n]["costly"].append(auc(risk[pick], costly[pick]))
        boot[n]["ap"].append(average_precision_score(y[pick], risk[pick]))
ci = lambda v: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)))
point = {n: {"err": auc(r, y), "costly": auc(r, costly), "ap": average_precision_score(y, r)} for n, (r, _, _) in VARIANTS.items()}


def paired(a, b, key="err"):
    return point[a][key] - point[b][key], ci(np.array(boot[a][key]) - np.array(boot[b][key]))


def preview(risk, coverage):
    """Answer the questions with the lowest risk (the coverage share); defer the rest."""
    answered = np.argsort(risk, kind="stable")[: int(round(coverage * len(risk)))]
    return len(answered), 1 - y[answered].mean(), int(costly[answered].sum())


# ------------------------------------------------------------------ the report
L = ["# Deferral model results (New Day 17): D versus ordinary confidence thresholding", "",
     f"Generated by `src/deferral.py` on {datetime.date.today().isoformat()}.", "",
     "> **Provisional.** Labels are unreviewed (Day 10 waits for a second annotator), so \"B2 was wrong\" rests on unreviewed labels. The **test split was not used**. "
     "The full threshold sweep, risk-coverage curves and ablations come on Day 18; this is the first comparison.", "",
     "## What was compared", "",
     f"- **Router:** Model B2. **Question for each question:** how likely is B2 to be wrong? ({int(y.sum())} of {len(y)} development questions, {100 * y.mean():.1f}%; {int(costly.sum())} are the costly kind: a non-SQL question sent to SQL.)",
     "- **Pre-specified before running:** the primary comparison is **D** (logistic regression on the 49 default features, including interactions) against the **D-baseline** (ordinary thresholding of B2's sigmoid-calibrated confidence). Everything else is secondary and exploratory.",
     "- Every risk score is **out-of-fold** (the family-grouped folds saved on Day 14); the regularisation C is chosen inside each training fold only; 95% intervals resample whole families (2000 resamples).", "",
     "## Main table: how well does the risk score rank B2's mistakes?", "",
     "AUC = if you pick one question B2 got wrong and one it got right, how often does the wrong one get the higher risk? 1.0 = always, 0.5 = a coin. "
     "Average precision (AP) is high when the riskiest questions really are mistakes (a coin scores about 0.19).", "",
     "| Variant | AUC for B2's error (95% interval) | AUC for the costly error | Average precision | Brier score of the risk |", "|---|---:|---:|---:|---:|"]
for n in VARIANTS:
    e_lo, e_hi = ci(boot[n]["err"])
    c_lo, c_hi = ci(boot[n]["costly"])
    brier = brier_score_loss(y, np.clip(VARIANTS[n][0], 0, 1))
    L.append(f"| {LABEL[n]} | {point[n]['err']:.3f} ({e_lo:.2f}-{e_hi:.2f}) | {point[n]['costly']:.3f} ({c_lo:.2f}-{c_hi:.2f}) | {point[n]['ap']:.3f} | {brier:.3f} |")
L += ["", "### Paired differences in AUC for B2's error (same questions; 95% interval resamples families)", "",
      "| Comparison | Difference | 95% interval | Clear? |", "|---|---:|---|---|"]
for a, b, text in (("D", "baseline", "**D minus D-baseline (primary)**"), ("D", "baseline_raw", "D minus baseline (raw confidence)"), ("lr_confidence", "baseline", "LR confidence-only minus D-baseline"),
                   ("lr_no_interaction", "lr_confidence", "all features without interactions minus confidence-only"), ("D", "lr_no_interaction", "D minus all features without interactions (were interactions needed?)"),
                   ("D", "lr_per_route", "D minus one model per route")):
    d, (lo, hi) = paired(a, b)
    L.append(f"| {text} | {d:+.3f} | {lo:+.3f} to {hi:+.3f} | {'**yes**' if lo > 0 or hi < 0 else 'no'} |")
d, (lo, hi) = paired("D", "baseline", "costly")
L += ["", f"For the **costly** error specifically, D minus D-baseline is {d:+.3f} AUC (interval {lo:+.3f} to {hi:+.3f}).", ""]

# within predicted route
L += ["## Within each route B2 chose (AUC for B2's error)", "",
      "| Variant | B2 chose SQL | B2 chose GENERAL | B2 chose CLARIFY |", "|---|---:|---:|---:|"]
L.append("| *questions (errors)* | " + " | ".join(f"{int((predicted == r).sum())} ({int(y[predicted == r].sum())})" for r in ("SQL", "GENERAL", "CLARIFY")) + " |")
for n in VARIANTS:
    L.append(f"| {LABEL[n]} | " + " | ".join(f"{auc(VARIANTS[n][0][predicted == r], y[predicted == r]):.2f}" for r in ("SQL", "GENERAL", "CLARIFY")) + " |")

# per fold
L += ["", "## Stability across the 5 folds (AUC for B2's error on each held-out fold)", "", "| Variant | " + " | ".join(f"fold {k + 1}" for k in range(5)) + " | mean ± std |", "|---|" + "---:|" * 6]
for n in VARIANTS:
    scores = [auc(VARIANTS[n][0][fold == k], y[fold == k]) for k in range(5)]
    L.append(f"| {LABEL[n]} | " + " | ".join(f"{s:.2f}" for s in scores) + f" | {np.mean(scores):.2f} ± {np.std(scores, ddof=1):.2f} |")
L += ["", "Chosen regularisation C per fold: " + "; ".join(f"{LABEL[n].replace('**', '')}: {', '.join(str(c) for c in VARIANTS[n][1])}" for n in ("lr_confidence", "lr_no_interaction", "D")) + ".", ""]

# preview of coverage
L += ["## A first look at the trade-off (a preview: the full sweep, risk-coverage curves and intervals come on Day 18)", "",
      "Answer the questions with the lowest risk and defer the rest. *Accuracy of the answered* is how often B2's route is right among questions that are answered; "
      "*costly errors answered* counts non-SQL questions that would still be sent to SQL.", "",
      "| Variant | Answered | Accuracy of the answered | Costly errors answered |", "|---|---:|---:|---:|"]
for coverage in (1.0, 0.9, 0.8, 0.7):
    for n in ("baseline", "D"):
        n_answered, accuracy, n_costly = preview(VARIANTS[n][0], coverage)
        L.append(f"| {LABEL[n]} | {n_answered} ({100 * coverage:.0f}%) | {accuracy:.3f} | {n_costly} of {int(costly.sum())} |")

# coefficients of D (for interpretation only)
final = joblib.load("models/deferral_D.joblib")
coefficients = pd.Series(final["model"].named_steps["logisticregression"].coef_[0], index=final["features"]).sort_values(key=abs, ascending=False)
L += ["", "## What D relies on (coefficients of D fitted on all 612 development questions; for understanding only, not for evaluation)", "",
      f"Chosen C = {final['chosen_C']}. Features are standardised, so coefficients are comparable. Positive: a higher value raises the predicted risk of an error.", "",
      "| Feature | Coefficient |", "|---|---:|"]
L += [f"| `{c}` | {v:+.2f} |" for c, v in coefficients.head(14).items()]
L += ["", "Coefficients of correlated features share the effect between them, so read the groups, not single numbers.", "",
      "## Caveats", "",
      "- **Unreviewed labels; 612 questions; 119 errors.** With this little data the intervals are wide and a deferral model can only support a modest number of features.",
      "- **The grounding and interaction features were designed after looking at these development questions** (Day 16), so D's advantage here is optimistic. The honest tests are the cross-validation here (the model never saw the held-out questions) and the test split on Day 26.",
      "- **Built-in help:** the grounding dictionary encodes the labelling rule and shares an author with the questions.",
      "- **Stacking dependency (see the top of `src/deferral.py`)** makes every number here slightly optimistic.",
      "- Route only (Stage 1). No threshold has been chosen yet: that is Day 25, from development data only."]
open("docs/results_deferral.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L[10:24]))
print("\nSaved docs/results_deferral.md, data/results/deferral_oof_risk.csv, models/deferral_*.joblib")
