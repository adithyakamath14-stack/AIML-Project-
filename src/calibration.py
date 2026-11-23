"""
calibration.py
--------------
Are the models' confidence scores honest? A model that says "90% sure" should be right about 90% of the time.
This script measures that for the three trained classifiers (B1, B2, C from src/baselines.py) and tries to repair it
with the two calibration methods in the plan: sigmoid (Platt scaling) and isotonic regression.

Measures (lower is better for the last three)
  accuracy          how often the highest-probability route is correct
  mean confidence   the average highest probability. If it is above the accuracy, the model is OVERCONFIDENT.
  ECE               expected calibration error: the average gap between confidence and accuracy, using 10 equal-width
                    confidence bins, each weighted by how many questions fall in it
  Brier score       mean squared distance between the probabilities and the true answer (0 = perfect)
  log loss          punishes confident wrong answers very hard

How the calibration is done WITHOUT fooling ourselves
  The classifiers were trained on the TRAIN split. A calibrator must be fitted on different questions, so it is
  fitted on VALIDATION (as in the plan). But scoring a calibrator on the very questions it was fitted on would look
  better than it is. So the validation questions are CROSS-FITTED: split the validation FAMILIES into 5 folds; for each
  fold, fit the calibrator on the other 4 folds and calibrate the held-out fold. Every score below is on questions the
  calibrator never saw. (The calibrators saved at the end are fitted on all of validation, for later use.)

The test split is never loaded. Confidence intervals resample whole families.

Outputs
  docs/results_calibration_validation.md, docs/figures/calibration_reliability.png
  data/results/calibration_validation_probabilities.csv   cross-fitted probabilities (for the deferral model, Day 16)
  models/calibrated_<model>_<method>.joblib                calibrators fitted on all of validation

Run from the project root:   python src/calibration.py
"""

import datetime
import hashlib
import os
import warnings

import joblib
import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.model_selection import StratifiedGroupKFold

warnings.filterwarnings("ignore")
SEED = 0
BOOTSTRAPS = 2000
N_FOLDS = 5
CLASSES = ["CLARIFY", "GENERAL", "SQL"]            # the order scikit-learn uses (alphabetical) in every probability column
METHODS = ["uncalibrated", "sigmoid", "isotonic"]
MODEL_NAMES = {"B1": "B1: word TF-IDF + LR", "B2": "B2: word + character TF-IDF + LR", "C": "C: MiniLM embeddings + LR"}
EMBED_CACHE = "data/cache/minilm_train_validation.npz"


# ---------------------------------------------------------------- data (validation only)
questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
validation = questions.merge(splits[["id", "split"]], on="id")
validation = validation[validation["split"] == "validation"].reset_index(drop=True)
assert set(validation["split"]) == {"validation"}, "only the validation split may be used here"
y = validation["route"].map({c: i for i, c in enumerate(CLASSES)}).to_numpy()
families = validation["family_id"].to_numpy()
print(f"validation: {len(validation)} questions in {validation['family_id'].nunique()} families")

# MiniLM vectors for the validation questions come from the cache made by src/baselines.py
stored = np.load(EMBED_CACHE, allow_pickle=False)
cached = {(i, h): v for i, h, v in zip(stored["ids"], stored["hashes"], stored["vectors"])}
X_embedding = np.stack([cached[(i, hashlib.sha1(q.encode("utf-8")).hexdigest())] for i, q in zip(validation["id"], validation["question"])])

base = {"B1": (joblib.load("models/model_B1_word_tfidf_lr.joblib"), validation["question"]),
        "B2": (joblib.load("models/model_B2_word_char_tfidf_lr.joblib"), validation["question"]),
        "C": (joblib.load("models/model_C_minilm_lr.joblib")["classifier"], X_embedding)}
for name, (model, _) in base.items():
    assert list(model.classes_) == CLASSES, (name, list(model.classes_))


def rows_of(features, index):
    return features.iloc[index] if hasattr(features, "iloc") else features[index]


# ---------------------------------------------------------------- uncalibrated and cross-fitted calibrated probabilities
folds = np.full(len(validation), -1)
for fold, (_, test_index) in enumerate(StratifiedGroupKFold(n_splits=N_FOLDS, shuffle=True, random_state=SEED)
                                       .split(validation, validation["route"], groups=families)):
    folds[test_index] = fold

probabilities = {}                                       # (model, method) -> array (n, 3)
for name, (model, features) in base.items():
    probabilities[(name, "uncalibrated")] = model.predict_proba(features)
    for method in ("sigmoid", "isotonic"):
        out = np.zeros((len(validation), len(CLASSES)))
        for fold in range(N_FOLDS):
            fit_index, hold_index = np.where(folds != fold)[0], np.where(folds == fold)[0]
            calibrator = CalibratedClassifierCV(FrozenEstimator(model), method=method)
            calibrator.fit(rows_of(features, fit_index), validation["route"].to_numpy()[fit_index])
            out[hold_index] = calibrator.predict_proba(rows_of(features, hold_index))
        probabilities[(name, method)] = out


# ---------------------------------------------------------------- measures
def measures(P, truth):
    n = len(truth)
    confidence, correct = P.max(axis=1), (P.argmax(axis=1) == truth)
    bins = np.minimum((confidence * 10).astype(int), 9)
    ece = sum((bins == b).mean() * abs(correct[bins == b].mean() - confidence[bins == b].mean()) for b in range(10) if (bins == b).any())
    brier = ((P - np.eye(P.shape[1])[truth]) ** 2).sum(axis=1).mean()
    log_loss = -np.log(np.clip(P[np.arange(n), truth], 1e-15, 1.0)).mean()
    return {"accuracy": correct.mean(), "mean confidence": confidence.mean(), "ECE": ece, "Brier": brier, "log loss": log_loss}


def family_bootstrap():
    """95% intervals for every measure and for (method minus uncalibrated), resampling whole families."""
    rng = np.random.default_rng(SEED)
    by_family = [np.where(families == f)[0] for f in np.unique(families)]
    draws = {}
    for _ in range(BOOTSTRAPS):
        pick = np.concatenate([by_family[i] for i in rng.integers(0, len(by_family), len(by_family))])
        for name in base:
            reference = measures(probabilities[(name, "uncalibrated")][pick], y[pick])
            for method in METHODS:
                m = reference if method == "uncalibrated" else measures(probabilities[(name, method)][pick], y[pick])
                for key, value in m.items():
                    draws.setdefault((name, method, key), []).append(value)
                    if method != "uncalibrated":
                        draws.setdefault((name, method, key + " change"), []).append(value - reference[key])
    return {k: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) for k, v in draws.items()}


table = {(n, m): measures(probabilities[(n, m)], y) for n in base for m in METHODS}
intervals = family_bootstrap()

# ---------------------------------------------------------------- save probabilities and calibrators
os.makedirs("data/results", exist_ok=True)
pieces = []
for (name, method), P in probabilities.items():
    frame = validation[["id", "family_id", "route"]].copy()
    frame["model"], frame["method"] = name, method
    for i, c in enumerate(CLASSES):
        frame[f"p_{c}"] = P[:, i]
    frame["confidence"] = P.max(axis=1)
    frame["prediction"] = [CLASSES[i] for i in P.argmax(axis=1)]
    pieces.append(frame)
pd.concat(pieces).to_csv("data/results/calibration_validation_probabilities.csv", index=False)
for name, (model, features) in base.items():
    for method in ("sigmoid", "isotonic"):
        joblib.dump(CalibratedClassifierCV(FrozenEstimator(model), method=method).fit(features, validation["route"]),
                    f"models/calibrated_{name}_{method}.joblib")

# ---------------------------------------------------------------- the chart (palette validated with the dataviz skill)
SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
SERIES = {"uncalibrated": ("#2a78d6", "o"), "sigmoid": ("#eb6834", "s"), "isotonic": ("#1baf7a", "^")}   # blue, orange, aqua + marker shapes
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "text.color": INK, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": MUTED})
fig, axes = plt.subplots(2, 3, figsize=(13.5, 8), gridspec_kw={"height_ratios": [3, 1.1]}, facecolor=SURFACE)
for col, name in enumerate(base):
    ax, hist = axes[0, col], axes[1, col]
    for a in (ax, hist):
        a.set_facecolor(SURFACE)
        a.grid(True, color=GRID, linewidth=0.8)
        a.set_axisbelow(True)
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            a.spines[side].set_color("#c3c2b7")
    ax.plot([0.3, 1.0], [0.3, 1.0], linestyle="--", color=MUTED, linewidth=1.2)
    ax.text(0.31, 0.37, "perfectly calibrated", color=MUTED, fontsize=9, rotation=36, ha="left")
    for method in METHODS:
        P = probabilities[(name, method)]
        confidence, correct = P.max(axis=1), (P.argmax(axis=1) == y)
        order = np.argsort(confidence)
        chunks = np.array_split(order, 5)                                   # 5 bins with equal numbers of questions
        colour, marker = SERIES[method]
        ax.plot([confidence[c].mean() for c in chunks], [correct[c].mean() for c in chunks], color=colour, marker=marker,
                markersize=8, linewidth=2, markeredgecolor=SURFACE, markeredgewidth=1.5, label=method)
    ax.set_xlim(0.3, 1.02)
    ax.set_ylim(0.3, 1.04)                                               # a little room so markers at 1.0 are not clipped
    ax.set_title(MODEL_NAMES[name], fontsize=11, color=INK, loc="left", fontweight="semibold")
    ax.set_xlabel("Confidence (the highest probability the model gave)", fontsize=9)
    if col == 0:
        ax.set_ylabel("Share of those questions it got right", fontsize=9)
    short = {"uncalibrated": "uncal.", "sigmoid": "sigmoid", "isotonic": "isotonic"}
    ax.text(0.31, 0.985, "ECE  " + "  ·  ".join(f"{short[m]} {table[(name, m)]['ECE']:.3f}" for m in METHODS), fontsize=8, color=INK2)
    hist.hist(probabilities[(name, "uncalibrated")].max(axis=1), bins=np.arange(0.3, 1.0001, 0.05), color=SERIES["uncalibrated"][0], edgecolor=SURFACE, linewidth=1.5)
    hist.set_xlim(0.3, 1.0)
    hist.set_xlabel("Uncalibrated confidence", fontsize=9)
    if col == 0:
        hist.set_ylabel("Questions", fontsize=9)
handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, fontsize=10, bbox_to_anchor=(0.5, 0.955))
fig.suptitle("Do the models' confidence scores match how often they are right?  (validation, 152 questions; calibrators cross-fitted)",
             fontsize=13, color=INK, x=0.012, ha="left", y=0.995, fontweight="semibold")
fig.text(0.012, 0.008, "Each marker is one of 5 equal-sized groups of about 30 questions, sorted by confidence, so a marker can be off by about 9 points from chance alone.\n"
         "On the dashed line, confidence equals accuracy; below it, the model is overconfident. Bottom row: number of questions at each uncalibrated confidence.",
         fontsize=8.5, color=INK2, linespacing=1.5)
fig.tight_layout(rect=(0, 0.05, 1, 0.93))
os.makedirs("docs/figures", exist_ok=True)
fig.savefig("docs/figures/calibration_reliability.png", dpi=130, facecolor=SURFACE)
plt.close(fig)

# ---------------------------------------------------------------- the report
def cell(name, method, key, digits=3):
    lo, hi = intervals[(name, method, key)]
    return f"{table[(name, method)][key]:.{digits}f} ({lo:.{digits}f}-{hi:.{digits}f})"


L = ["# Calibration results (validation split, cross-fitted)", "",
     f"Generated by `src/calibration.py` on {datetime.date.today().isoformat()}.", "",
     "> **Provisional.** The labels have not been reviewed by a human (Day 10 is waiting for a second annotator). If labels change, re-run `src/baselines.py` and then this script. "
     "The **test split was not used**.", "",
     "![Reliability diagrams](figures/calibration_reliability.png)", "",
     "**How to read it.** Calibration asks whether a confidence of 0.9 really means 'right 9 times in 10'. The dashed line is perfect honesty. "
     "A curve below it means the model is overconfident.", "",
     f"**How it was done.** The classifiers were trained on the train split. Calibrators (sigmoid = Platt scaling, isotonic = a free-form monotone curve, both from "
     f"scikit-learn `CalibratedClassifierCV`) were fitted on validation, **cross-fitted over {N_FOLDS} family-grouped folds**: each question is calibrated by a calibrator that never "
     "saw it or any question from its family. Every number below is therefore out-of-sample for the calibrator. 95% intervals resample whole families (2000 resamples). "
     "With only 152 validation questions (about 120 used to fit each calibrator), the intervals are wide.", ""]
for key, title in (("ECE", "ECE (expected calibration error; lower is better)"), ("Brier", "Brier score (lower is better)"), ("log loss", "Log loss (lower is better)")):
    L += [f"## {title}", "", "| Model | Uncalibrated | Sigmoid | Isotonic |", "|---|---:|---:|---:|"]
    for name in base:
        L.append(f"| {MODEL_NAMES[name]} | {cell(name, 'uncalibrated', key)} | {cell(name, 'sigmoid', key)} | {cell(name, 'isotonic', key)} |")
    L.append("")
L += ["## Accuracy and mean confidence (calibration should move confidence towards accuracy, not change which answer is picked)", "",
      "| Model | Method | Accuracy | Mean confidence | Confidence minus accuracy |", "|---|---|---:|---:|---:|"]
for name in base:
    for method in METHODS:
        t = table[(name, method)]
        L.append(f"| {MODEL_NAMES[name]} | {method} | {t['accuracy']:.3f} | {t['mean confidence']:.3f} | {t['mean confidence'] - t['accuracy']:+.3f} |")
L += ["", "## Does calibration help? Change from uncalibrated (95% interval; an interval that includes 0 means no clear change)", "",
      "| Model | Method | ECE change | Brier change | Log loss change |", "|---|---|---:|---:|---:|"]
for name in base:
    for method in ("sigmoid", "isotonic"):
        parts = []
        for key in ("ECE", "Brier", "log loss"):
            lo, hi = intervals[(name, method, key + " change")]
            change = table[(name, method)][key] - table[(name, "uncalibrated")][key]
            parts.append(f"{change:+.3f} ({lo:+.3f} to {hi:+.3f}){'' if lo <= 0 <= hi else ' **clear**'}")
        L.append(f"| {MODEL_NAMES[name]} | {method} | " + " | ".join(parts) + " |")
L += ["", "## How often are wrong answers given with high confidence? (uncalibrated probabilities)", "",
      "| Model | Wrong answers | ...of which with confidence of at least 0.9 | Questions answered at confidence of at least 0.9 | Accuracy on those |", "|---|---:|---:|---:|---:|"]
for name in base:
    P = probabilities[(name, "uncalibrated")]
    confidence, correct = P.max(axis=1), (P.argmax(axis=1) == y)
    high = confidence >= 0.9
    L.append(f"| {MODEL_NAMES[name]} | {int((~correct).sum())} | {int((~correct & high).sum())} | {int(high.sum())} of {len(y)} | "
             f"{(correct[high].mean() if high.any() else float('nan')):.2f} |")
L += ["", "This is a preview of the next steps: refusing to answer when confidence is low trades coverage for accuracy (Days 17 and 18).", "",
      "## Caveats", "",
      "- **Small sample.** 152 validation questions in 63 families; isotonic regression needs more data than sigmoid and can output probabilities of exactly 0 or 1, which makes log loss jump. "
      "The clipped value (1e-15) is used, so a few confident mistakes can dominate that column.",
      "- **Cross-fitting is slightly pessimistic.** Each calibrator here saw about 80% of validation. The calibrators saved for later use (`models/calibrated_*`) are fitted on all of it.",
      "- **ECE with 10 bins on 152 questions is noisy**; look at the intervals and at Brier and log loss too. The chart uses 5 equal-count groups for the same reason.",
      "- **Model A (keyword rules) has no probabilities** and is not calibrated here.",
      "- **Do not use the saved calibrators to build the deferral model.** They were fitted on validation, so their probabilities on validation are not out-of-sample. Use `data/results/calibration_validation_probabilities.csv` (cross-fitted) instead.",
      "- Unreviewed labels."]
open("docs/results_calibration_validation.md", "w", encoding="utf-8").write("\n".join(L) + "\n")

print("\nECE / Brier / log loss  (uncalibrated -> sigmoid -> isotonic), cross-fitted on validation")
for name in base:
    for key in ("ECE", "Brier", "log loss"):
        print(f"  {name:<3}{key:<9}" + "  ".join(f"{table[(name, m)][key]:.3f}" for m in METHODS))
print("\nSaved docs/results_calibration_validation.md, docs/figures/calibration_reliability.png, data/results/calibration_validation_probabilities.csv, models/calibrated_*.joblib")
