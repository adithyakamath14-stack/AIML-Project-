"""
risk_coverage.py
----------------
RISK-COVERAGE experiments (PROJECT_PLAN_v2, section 8): what does each method buy for every question it declines to answer?

  coverage        the share of questions the system ANSWERS (the rest are deferred: "please clarify")
  incorrect-routing rate   among the answered questions, how many got the wrong route (lower is better)
  risk-coverage curve      the incorrect-routing rate as the coverage shrinks, answering the lowest-risk questions first
  AURC            area under that curve = the average incorrect-routing rate over all coverage levels (lower is better)

Compared: D (the deferral model of Day 17) against the D-baseline (ordinary confidence thresholding), on the same out-of-fold
predictions of Model B2, plus ablations that show where D's advantage comes from.

PRE-SPECIFIED SUCCESS CRITERION (written before running): "D beats the baseline" is claimed only if the paired 95% interval of the
difference (D minus baseline) excludes zero for ALL THREE of: AURC, error at 90% coverage, error at 80% coverage. A difference whose
interval includes zero is not claimed (PROJECT_PLAN_v2: do not claim a difference when intervals overlap).

Ablations (all trained exactly like D: same folds, same nested tuning; see src/deferral_utils.py)
  signal alone (no confidence):  grounding only, ambiguity only, disagreement only (each with the predicted-route flags)
  confidence plus one signal:    + grounding, + ambiguity, + disagreement
  all signals:                   D;  D without grounding
  HONESTY ABLATION:              D with grounding recomputed WITHOUT the unsupported-topic dictionary (which encodes the labelling rule
                                 and shares an author with the questions). If D's advantage mostly disappears, it was mostly the dictionary.

Development questions only (612; family-grouped folds saved on Day 14). The test split is never loaded.
All numbers rest on unreviewed labels.

Outputs
  docs/results_risk_coverage.md, docs/figures/risk_coverage.png, docs/figures/ablation_aurc.png
  data/results/risk_coverage_curves.csv, data/results/ablation_oof_risk.csv

Run from the project root:   python src/risk_coverage.py
"""

import datetime
import json
import os

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from deferral_utils import oof_lr_risk
from schema_grounding import grounding_features

SEED, BOOTSTRAPS = 0, 2000
CLASSES = ["CLARIFY", "GENERAL", "SQL"]
table = pd.read_csv("data/results/deferral_features.csv", dtype={"id": str, "family_id": str})
spec = json.load(open("data/results/deferral_feature_groups.json"))
saved = pd.read_csv("data/results/deferral_oof_risk.csv", dtype={"id": str})
assert set(table["split"]) <= {"train", "validation"} and len(table) == 612, "development questions only"
assert (saved["id"] == table["id"]).all()
y = table["error_B2"].to_numpy()
costly = table["costly_error_B2"].to_numpy()
fold = table["fold"].to_numpy()
groups = table["family_id"].to_numpy()
n = len(table)

# ------------------------------------------------------------------ feature sets
G = spec["groups"]
ALL = spec["default_feature_set"]
ROUTE_FLAGS = ["pred_B2_is_CLARIFY", "pred_B2_is_GENERAL", "pred_B2_is_SQL"]
CONF = [c for c in ("conf_B2_max", "conf_B2sig_of_pred", "conf_B2_entropy", "conf_B2sig_entropy") if c in ALL]
DIS = [c for c in G["disagreement"] if c in ALL]
GROUND = [c for c in G["grounding"] if c in ALL] + [c for c in G["interaction"] if c.startswith("ground_") and c in ALL]
AMBIG = [c for c in G["ambiguity"] if c in ALL] + [c for c in G["interaction"] if c.startswith("ambig_") and c in ALL]
assert set(CONF + DIS + GROUND + AMBIG + ROUTE_FLAGS) <= set(ALL)

# honesty ablation: grounding recomputed WITHOUT the unsupported-topic dictionary
text = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False).set_index("id")["question"]
alt = pd.DataFrame([grounding_features(text[i], use_unsupported=False) for i in table["id"]])
nodict = table.copy()
for column in alt.columns:
    nodict["ground_" + column.replace("grounding_", "")] = alt[column].to_numpy()
INTERACTION_BASES = ["ground_score", "ground_n_unsupported_strong", "ground_n_unknown"]
for base in INTERACTION_BASES:
    for c in CLASSES:
        nodict[f"{base}_x_pred_{c}"] = nodict[base] * nodict[f"pred_B2_is_{c}"]
NODICT = [c for c in ALL if c not in GROUND] + [c for c in GROUND if nodict[c].nunique() > 1]
assert not any("unsupported" in c for c in NODICT), "the honesty ablation must contain no unsupported-concept column"

SETS = {   # name -> (columns, frame the columns come from, description)
    "conf_only": (CONF, table, "confidence only (B2's four confidence features)"),
    "grounding_only": (GROUND + ROUTE_FLAGS, table, "grounding only (no confidence), with predicted-route flags"),
    "ambiguity_only": (AMBIG + ROUTE_FLAGS, table, "ambiguity cues only (no confidence), with predicted-route flags"),
    "disagreement_only": (DIS + ROUTE_FLAGS, table, "model disagreement only (no confidence), with predicted-route flags"),
    "conf_grounding": (CONF + GROUND + ROUTE_FLAGS, table, "confidence + grounding"),
    "conf_ambiguity": (CONF + AMBIG + ROUTE_FLAGS, table, "confidence + ambiguity"),
    "conf_disagreement": (CONF + DIS + ROUTE_FLAGS, table, "confidence + disagreement"),
    "D_no_grounding": ([c for c in ALL if c not in GROUND], table, "D without any grounding feature"),
    "D_no_ambiguity": ([c for c in ALL if c not in AMBIG], table, "D without any ambiguity feature"),
    "D_no_disagreement": ([c for c in ALL if c not in DIS], table, "D without any model-disagreement feature"),
    "D_no_dictionary": (NODICT, nodict, "HONESTY ABLATION: D with grounding recomputed without the unsupported-topic dictionary"),
    "D": (ALL, table, "D: all 49 default features (the Day 17 proposed method)"),
}
RISK = {"baseline": 1 - table["conf_B2sig_of_pred"].to_numpy(), "baseline_raw": 1 - table["conf_B2_max"].to_numpy()}
chosen_C = {}
for name, (columns, frame, _) in SETS.items():
    RISK[name], chosen_C[name] = oof_lr_risk(frame[columns].to_numpy(dtype=float), y, fold, groups)
    print(f"  trained {name:<18} ({len(columns)} features)")
assert np.allclose(RISK["D"], saved["risk_D"].to_numpy(), atol=1e-9), "D must reproduce the Day 17 scores exactly"
assert np.allclose(RISK["baseline"], saved["risk_baseline"].to_numpy(), atol=1e-12)
print("D and the baseline reproduce the Day 17 risk scores exactly")
pd.concat([table[["id", "family_id", "fold", "route", "pred_B2", "error_B2", "costly_error_B2"]],
           pd.DataFrame({f"risk_{k}": v for k, v in RISK.items()})], axis=1).to_csv("data/results/ablation_oof_risk.csv", index=False)

NAMES = {"baseline": "D-baseline (calibrated confidence)", "baseline_raw": "baseline (raw confidence)", "conf_only": "LR: confidence only",
         "grounding_only": "LR: grounding only", "ambiguity_only": "LR: ambiguity only", "disagreement_only": "LR: disagreement only",
         "conf_grounding": "confidence + grounding", "conf_ambiguity": "confidence + ambiguity", "conf_disagreement": "confidence + disagreement",
         "D_no_grounding": "D without grounding", "D_no_ambiguity": "D without ambiguity", "D_no_disagreement": "D without disagreement", "D_no_dictionary": "D without the unsupported dictionary (honesty)", "D": "D (all features)"}


# ------------------------------------------------------------------ the risk-coverage measures
def curve(risk, error):
    """Error rate among the k lowest-risk questions, for every k = 1..n."""
    order = np.argsort(risk, kind="stable")
    return np.cumsum(error[order]) / np.arange(1, len(error) + 1)


def at(c, risk, error):
    return curve(risk, error)[max(1, int(round(c * len(error)))) - 1]


def three(risk, error):
    k = curve(risk, error)
    m = len(error)
    return k.mean(), k[int(round(0.9 * m)) - 1], k[int(round(0.8 * m)) - 1]


GRID = np.round(np.arange(0.30, 1.0001, 0.01), 2)
rng = np.random.default_rng(SEED)
by_family = [np.where(groups == f)[0] for f in np.unique(groups)]
KEYS = ["aurc", "e90", "e80"]
boot = {(v, t, k): [] for v in RISK for t in ("err", "costly") for k in KEYS}
band = {(v, t): [] for v in ("baseline", "baseline_raw", "D") for t in ("err", "costly")}
for _ in range(BOOTSTRAPS):
    pick = np.concatenate([by_family[i] for i in rng.integers(0, len(by_family), len(by_family))])
    for v, risk in RISK.items():
        for t, target in (("err", y), ("costly", costly)):
            for key, value in zip(KEYS, three(risk[pick], target[pick])):
                boot[(v, t, key)].append(value)
            if v in ("baseline", "baseline_raw", "D"):
                c = curve(risk[pick], target[pick])
                band[(v, t)].append([c[max(1, int(round(g * len(pick)))) - 1] for g in GRID])
point = {(v, t): three(RISK[v], target) for v in RISK for t, target in (("err", y), ("costly", costly))}
ci = lambda values: (float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5)))
oracle = {t: three(target.astype(float), target) for t, target in (("err", y), ("costly", costly))}


def diff(a, b, t, key):
    i = KEYS.index(key)
    return point[(a, t)][i] - point[(b, t)][i], ci(np.array(boot[(a, t, key)]) - np.array(boot[(b, t, key)]))


# ------------------------------------------------------------------ the pre-specified criterion
criterion = {key: diff("D", "baseline", "err", key) for key in KEYS}
met = all(hi < 0 for _, (lo, hi) in criterion.values())
# ADDED AFTER THE FIRST RUN (not pre-specified): the same criterion against the plain, uncalibrated max-probability baseline. Calibration made the
# pre-specified baseline WEAKER (AURC 0.125 vs 0.096), and the plan says "ordinary max-probability thresholding", which is the raw one.
criterion_raw = {key: diff("D", "baseline_raw", "err", key) for key in KEYS}
met_raw = all(hi < 0 for _, (lo, hi) in criterion_raw.values())

# ------------------------------------------------------------------ chart 1: risk-coverage curves
SURFACE, INK, INK2, MUTED, GRIDC = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
BLUE, ORANGE = "#2a78d6", "#eb6834"
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "text.color": INK, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": MUTED})


def style(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRIDC, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#c3c2b7")


fig, axes = plt.subplots(1, 2, figsize=(13, 5.6), facecolor=SURFACE)
for ax, t, title, level in ((axes[0], "err", "Questions where the router chose the wrong route", y.mean()), (axes[1], "costly", "Non-SQL questions sent to SQL (the costly mistake)", costly.mean())):
    style(ax)
    target = y if t == "err" else costly
    for v, colour, marker, label in (("baseline", BLUE, "o", "Baseline: calibrated confidence (pre-specified)"), ("baseline_raw", "#1baf7a", "^", "Baseline: plain max probability (stronger)"),
                                     ("D", ORANGE, "s", "D: deferral model")):
        if v != "baseline":
            low, high = np.percentile(np.array(band[(v, t)]), [2.5, 97.5], axis=0)
            ax.fill_between(GRID, low, high, color=colour, alpha=0.12, linewidth=0)
        values = [at(g, RISK[v], target) for g in GRID]
        ax.plot(GRID, values, color=colour, linewidth=2, label=label)
        for g in (0.8, 0.9):
            ax.plot([g], [at(g, RISK[v], target)], marker=marker, markersize=8, color=colour, markeredgecolor=SURFACE, markeredgewidth=1.5)
    ax.axhline(level, color=MUTED, linestyle="--", linewidth=1.2)
    ax.text(0.305, level + 0.004, f"answering everything: {100 * level:.1f}%", color=MUTED, fontsize=9)
    ax.set_xlim(1.0, 0.3)
    ax.set_ylim(0, max(0.3, level + 0.05) if t == "err" else 0.2)
    ax.set_title(title, fontsize=11, loc="left", fontweight="semibold")
    ax.set_xlabel("Coverage: share of questions answered  (fewer on the right)", fontsize=9)
    ax.set_ylabel("Share of the answered questions that are mistakes", fontsize=9)
    for g in (0.8, 0.9):
        ax.axvline(g, color=GRIDC, linewidth=1.2, zorder=0)
handles, labels = axes[0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, fontsize=10, bbox_to_anchor=(0.5, 0.955))
fig.suptitle("What does declining to answer buy?  (612 development questions, out-of-fold; shaded = 95% interval over families)", fontsize=13, x=0.012, ha="left", y=0.995, fontweight="semibold")
fig.text(0.012, 0.012, "Moving right to left, the system answers only the questions it considers least risky. A lower curve is better. Markers show 90% and 80% coverage.", fontsize=8.5, color=INK2)
fig.tight_layout(rect=(0, 0.04, 1, 0.92))
os.makedirs("docs/figures", exist_ok=True)
fig.savefig("docs/figures/risk_coverage.png", dpi=130, facecolor=SURFACE)
plt.close(fig)

# ------------------------------------------------------------------ chart 2: ablations (AURC with intervals)
order = sorted(RISK, key=lambda v: point[(v, "err")][0])
fig, ax = plt.subplots(figsize=(10, 5.6), facecolor=SURFACE)
style(ax)
for row, v in enumerate(order):
    lo, hi = ci(boot[(v, "err", "aurc")])
    colour = ORANGE if v == "D" else BLUE
    ax.plot([lo, hi], [row, row], color=colour, linewidth=2, alpha=0.55)
    ax.plot([point[(v, "err")][0]], [row], marker="s" if v == "D" else ("D" if v in ("baseline", "baseline_raw") else "o"), markersize=9, color=colour, markeredgecolor=SURFACE, markeredgewidth=1.5)
    ax.text(hi + 0.004, row, f"{point[(v, 'err')][0]:.3f}", va="center", fontsize=9, color=INK2)
ax.set_yticks(range(len(order)))
ax.set_yticklabels([NAMES[v] for v in order], fontsize=9.5, color=INK)
ax.invert_yaxis()
ax.axvline(y.mean(), color=MUTED, linestyle="--", linewidth=1.2)
ax.text(y.mean() + 0.002, len(order) - 0.45, "answering everything", color=MUTED, fontsize=8.5)
ax.set_xlabel("AURC: average share of mistakes among the answered questions, over all coverage levels (lower is better)", fontsize=9)
fig.suptitle("Where does D's advantage come from?", fontsize=13, x=0.012, ha="left", y=0.985, fontweight="semibold")
ax.set_title("AURC with 95% interval over families; 612 development questions; lower is better", fontsize=9.5, loc="left", color=INK2)
fig.tight_layout(rect=(0, 0, 1, 0.95))
fig.savefig("docs/figures/ablation_aurc.png", dpi=130, facecolor=SURFACE)
plt.close(fig)

# ------------------------------------------------------------------ saved curves
pd.DataFrame({"coverage": GRID, **{f"error_{v}": [at(g, RISK[v], y) for g in GRID] for v in RISK},
              **{f"costly_{v}": [at(g, RISK[v], costly) for g in GRID] for v in RISK}}).to_csv("data/results/risk_coverage_curves.csv", index=False)

# ------------------------------------------------------------------ the report
def cell(v, t, key, digits=3):
    i = KEYS.index(key)
    lo, hi = ci(boot[(v, t, key)])
    return f"{point[(v, t)][i]:.{digits}f} ({lo:.{digits}f}-{hi:.{digits}f})"


L = ["# Risk-coverage results (New Day 18): D versus ordinary confidence thresholding, with ablations", "",
     f"Generated by `src/risk_coverage.py` on {datetime.date.today().isoformat()}.", "",
     "> **Provisional.** Labels are unreviewed (Day 10 waits for a second annotator), so \"the router was wrong\" rests on unreviewed labels. Development questions only (612, out-of-fold); the **test split was not used**.", "",
     "![Risk-coverage curves](figures/risk_coverage.png)", "",
     "**How to read it.** The system answers only the questions it thinks are least risky and defers the rest to clarification. *Coverage* is the share answered. "
     f"*Incorrect-routing rate* is the share of the answered questions that got the wrong route (answering everything: {100 * y.mean():.1f}%). "
     "The *AURC* is the average of that rate over all coverage levels (lower is better).", "",
     "## Pre-specified criterion, and the verdict", "",
     "Written before running: **\"D beats the baseline\" is claimed only if the paired 95% interval of (D minus baseline) excludes zero for all three of AURC, error at 90% coverage and error at 80% coverage.**", "",
     "| Measure (all mistakes) | D-baseline | D | D minus baseline (95% paired interval) | Excludes zero? |", "|---|---:|---:|---|---|"]
for key, label in (("aurc", "AURC"), ("e90", "Error at 90% coverage"), ("e80", "Error at 80% coverage")):
    d, (lo, hi) = criterion[key]
    L.append(f"| {label} | {cell('baseline', 'err', key)} | {cell('D', 'err', key)} | {d:+.3f} ({lo:+.3f} to {hi:+.3f}) | {'**yes**' if hi < 0 else 'no'} |")
L += ["", f"**Verdict against the pre-specified baseline (calibrated confidence): the criterion is {'MET' if met else 'NOT met'}** on these development questions.", "",
      "### Against the stronger baseline (added after the first run; not pre-specified)", "",
      "Calibration made the pre-specified baseline *weaker*: its AURC is worse than plain max-probability thresholding (see the ablation table). The plan's wording is \"ordinary max-probability thresholding\", "
      "which is the plain version, so the same criterion is applied to it. **This is the fairer comparison and the one to quote.**", "",
      "| Measure (all mistakes) | Plain max-probability baseline | D | D minus baseline (95% paired interval) | Excludes zero? |", "|---|---:|---:|---|---|"]
for key, label in (("aurc", "AURC"), ("e90", "Error at 90% coverage"), ("e80", "Error at 80% coverage")):
    d, (lo, hi) = criterion_raw[key]
    L.append(f"| {label} | {cell('baseline_raw', 'err', key)} | {cell('D', 'err', key)} | {d:+.3f} ({lo:+.3f} to {hi:+.3f}) | {'**yes**' if hi < 0 else 'no'} |")
L += ["", f"**Verdict against the plain max-probability baseline: the criterion is {'MET' if met_raw else 'NOT met'}.**", "",
      "For reference, the best possible (an oracle that defers exactly the mistakes) would have AURC 0.000 up to 80.6% coverage and then rise; "
      f"answering at random would give {y.mean():.3f}.", "",
      "### The same, for the costly mistake (a non-SQL question sent to SQL)", "", "| Measure | D-baseline | D | D minus baseline (95% paired interval) |", "|---|---:|---:|---|"]
for key, label in (("aurc", "AURC"), ("e90", "Costly-error rate at 90% coverage"), ("e80", "Costly-error rate at 80% coverage")):
    d, (lo, hi) = diff("D", "baseline", "costly", key)
    L.append(f"| {label} | {cell('baseline', 'costly', key)} | {cell('D', 'costly', key)} | {d:+.3f} ({lo:+.3f} to {hi:+.3f}) |")

# matched coverage
L += ["", "## Matched coverage: the error rate among the answered questions", "",
      "| Coverage (answered) | Questions | D-baseline: mistakes | D: mistakes | D-baseline: costly | D: costly |", "|---:|---:|---:|---:|---:|---:|"]
for c in (1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.6, 0.5):
    k = int(round(c * n))
    L.append(f"| {100 * c:.0f}% | {k} | {100 * at(c, RISK['baseline'], y):.1f}% | {100 * at(c, RISK['D'], y):.1f}% | "
             f"{100 * at(c, RISK['baseline'], costly):.1f}% | {100 * at(c, RISK['D'], costly):.1f}% |")

# threshold sweeps
conf = table["conf_B2sig_of_pred"].to_numpy()
L += ["", "## Threshold sweep, as in the plan", "",
      "**D-baseline:** answer when B2's calibrated confidence is at least the threshold.", "",
      "| Threshold | Coverage | Deferral rate | Mistakes among the answered | Costly among the answered |", "|---:|---:|---:|---:|---:|"]
for threshold in np.round(np.arange(0.50, 0.9501, 0.05), 2):
    ans = conf >= threshold
    if ans.any():
        L.append(f"| {threshold:.2f} | {100 * ans.mean():.0f}% | {100 * (1 - ans.mean()):.0f}% | {100 * y[ans].mean():.1f}% | {100 * costly[ans].mean():.1f}% |")
L += ["", "**D:** answer when D's predicted probability that B2 is wrong is at most the threshold.", "",
      "| Threshold | Coverage | Deferral rate | Mistakes among the answered | Costly among the answered |", "|---:|---:|---:|---:|---:|"]
for threshold in np.round(np.arange(0.05, 0.5001, 0.05), 2):
    ans = RISK["D"] <= threshold
    if ans.any():
        L.append(f"| {threshold:.2f} | {100 * ans.mean():.0f}% | {100 * (1 - ans.mean()):.0f}% | {100 * y[ans].mean():.1f}% | {100 * costly[ans].mean():.1f}% |")

# who is deferred
L += ["", "## Who gets deferred? (answering the 80% lowest-risk questions)", "",
      "| Language | Questions | D-baseline: deferred | D-baseline: mistakes among answered | D: deferred | D: mistakes among answered |", "|---|---:|---:|---:|---:|---:|"]
lang = table["lang"].to_numpy()
cut = {v: np.argsort(RISK[v], kind="stable")[: int(round(0.8 * n))] for v in ("baseline", "D")}
for language in ("en", "hinglish", "kannada"):
    mask = lang == language
    cells = []
    for v in ("baseline", "D"):
        answered = np.zeros(n, bool)
        answered[cut[v]] = True
        in_lang = mask & answered
        cells += [f"{100 * (1 - in_lang.sum() / mask.sum()):.0f}%", f"{100 * y[in_lang].mean():.1f}%" if in_lang.any() else "n/a"]
    L.append(f"| {language} | {int(mask.sum())} | " + " | ".join(cells) + " |")
L += ["", "A fair system should not defer one language far more than another for no good reason. Note that B2 is also wrong more often in Kannada (Day 16: 31.8%), so some difference is expected.", ""]

# ablations
L += ["## Ablations: where does D's advantage come from?", "",
      "![AURC of the ablations](figures/ablation_aurc.png)", "",
      "All variants are trained exactly like D (same family-grouped folds, same nested tuning). AURC and errors at fixed coverage, with 95% family-level intervals; "
      "'vs baseline' is the paired difference in AURC (negative = better than the baseline).", "",
      "| Variant | Features | AURC (all mistakes) | Error at 90% | Error at 80% | AURC vs baseline (95% paired interval) |", "|---|---:|---:|---:|---:|---|"]
sizes = {"baseline": 0, "baseline_raw": 0, **{k: len(v[0]) for k, v in SETS.items()}}
for v in sorted(RISK, key=lambda v: point[(v, "err")][0]):
    if v == "baseline":
        versus = "(reference)"
    else:
        d, (lo, hi) = diff(v, "baseline", "err", "aurc")
        versus = f"{d:+.3f} ({lo:+.3f} to {hi:+.3f}){' **clear**' if hi < 0 or lo > 0 else ''}"
    L.append(f"| {NAMES[v]} | {sizes[v] or '-'} | {cell(v, 'err', 'aurc')} | {cell(v, 'err', 'e90')} | {cell(v, 'err', 'e80')} | {versus} |")
L += ["", "### Key paired comparisons (AURC; negative = first is better)", "", "| Comparison | Difference | 95% interval | Clear? |", "|---|---:|---|---|"]
for a, b, text in (("D", "baseline_raw", "D minus the plain max-probability baseline"),
                   ("D_no_dictionary", "baseline_raw", "D without the unsupported dictionary minus the plain baseline (does anything survive without it?)"),
                   ("D", "D_no_ambiguity", "D minus D without ambiguity (how much do the ambiguity cues add?)"),
                   ("D", "D_no_disagreement", "D minus D without disagreement (how much does model disagreement add?)"),
                   ("D", "D_no_dictionary", "D minus D without the unsupported dictionary (how much does the dictionary add?)"),
                   ("D_no_dictionary", "baseline", "D without the unsupported dictionary minus the baseline (does anything survive without it?)"),
                   ("D", "D_no_grounding", "D minus D without grounding (how much does grounding add?)"),
                   ("D_no_grounding", "baseline", "D without grounding minus the baseline"),
                   ("conf_only", "baseline", "learned model on confidence only minus the baseline")):
    d, (lo, hi) = diff(a, b, "err", "aurc")
    L.append(f"| {text} | {d:+.3f} | {lo:+.3f} to {hi:+.3f} | {'**yes**' if hi < 0 or lo > 0 else 'no'} |")
L += ["", "Chosen regularisation C per fold: " + "; ".join(f"{NAMES[k]}: {', '.join(str(c) for c in v)}" for k, v in chosen_C.items() if k in ("D", "D_no_dictionary", "D_no_grounding")) + ".", "",
      "## Caveats", "",
      "- **Unreviewed labels; 612 questions; 119 mistakes.** Intervals are wide.",
      "- **The features were designed after looking at these development questions** (Day 16), so every method that uses them is flattered. The test split (Day 26) is the first untouched check; its result, whatever it is, is what should be reported.",
      "- **The honesty ablation is the more trustworthy estimate of what the idea is worth without the dictionary**, but it still uses the schema words and product words of the same dictionary.",
      "- **Stacking dependency:** the base classifiers' folds overlap the deferral model's training rows (standard practice, slightly optimistic).",
      "- **No threshold has been chosen.** That is Day 25, from development data only.",
      "- Route only (Stage 1)."]
open("docs/results_risk_coverage.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print(f"criterion {'MET' if met else 'NOT met'}: " + ", ".join(f"{k} {criterion[k][0]:+.3f} ({criterion[k][1][0]:+.3f} to {criterion[k][1][1]:+.3f})" for k in KEYS))
print("AURC (all mistakes): " + ", ".join(f"{v} {point[(v, 'err')][0]:.3f}" for v in sorted(RISK, key=lambda v: point[(v, 'err')][0])))
print("Saved docs/results_risk_coverage.md, 2 figures, 2 csv files")
