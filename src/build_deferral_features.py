"""
build_deferral_features.py
--------------------------
Builds the FEATURE TABLE for the deferral model (PROJECT_PLAN_v2, section 4): for every development question (train + validation,
612 questions; the test split is never loaded), the signals that might tell us "the router is about to be wrong", plus the answer
(was the router wrong?).

The router is Model B2 (word + character TF-IDF + logistic regression), chosen on Day 14. Its predicted route is kept as it is.

Feature groups
  confidence        how sure B2 is: highest probability, margin between the top two, entropy; the same for B2's SIGMOID-calibrated
                    probabilities (Day 14 recommendation), plus B1's and C's highest probabilities
  disagreement      do the other classifiers (B1 word model, C embedding model) predict a different route than B2?
  grounding         the schema-grounding score and its parts (src/schema_grounding.py)
  ambiguity         vague words, unresolved pronouns, missing entity or metric (src/ambiguity_cues.py)
  route             B2's predicted route and its class probabilities (error rates differ by route)
  interaction      the key grounding and ambiguity signals counted only for one predicted route (the same signal means opposite
                    things for SQL and for GENERAL / CLARIFY predictions; found by looking at the development questions)
  A_disagreement    whether the keyword rules (Model A) disagree with B2. KEPT SEPARATE and out of the default feature set as a
                    precaution: A's rules were refined on train-split questions. (Checked: its signal is as strong on validation
                    questions A never saw, so no inflation was found.)

No leakage by construction
  - Every model-based number comes from OUT-OF-FOLD predictions (src/cross_validation.py): the model that scored a question never saw
    it or any question of its family. The calibrated probabilities were cross-fitted over the same folds.
  - Grounding and ambiguity features are rules without training.
  - The 'fold' column is kept so the deferral model (Day 17) can use the same family-grouped folds.

Outputs
  data/results/deferral_features.csv
  data/results/deferral_feature_groups.json     which columns belong to which group
  docs/deferral_features.md                     data dictionary, checks, and a first look at each feature (no model trained)

Run from the project root:   python src/build_deferral_features.py
(needs data/results/cv_oof_predictions.csv and cv_oof_calibrated_probabilities.csv from src/cross_validation.py)
"""

import datetime
import json

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from ambiguity_cues import ambiguity_features
from schema_grounding import grounding_features

CLASSES = ["CLARIFY", "GENERAL", "SQL"]

# ------------------------------------------------------------------ load (development questions only)
questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
oof = pd.read_csv("data/results/cv_oof_predictions.csv", dtype={"id": str, "family_id": str})
calibrated = pd.read_csv("data/results/cv_oof_calibrated_probabilities.csv", dtype={"id": str, "family_id": str})
test_ids = set(splits.loc[splits["split"] == "test", "id"])
assert not (test_ids & set(oof["id"])), "the out-of-fold file contains test questions"
assert set(oof["split"]) <= {"train", "validation"}
text = questions.set_index("id")["question"]
assert len(oof) == 612 and oof["id"].is_unique

table = oof[["id", "family_id", "split", "fold", "lang", "hard", "route"]].copy()
P = {m: oof[[f"proba_{m}_{c}" for c in CLASSES]].to_numpy() for m in ("B1", "B2", "C")}
sigmoid = (calibrated[(calibrated["model"] == "B2") & (calibrated["method"] == "sigmoid")].set_index("id").loc[oof["id"]])
P["B2sig"] = sigmoid[[f"p_{c}" for c in CLASSES]].to_numpy()
assert (sigmoid["fold"].to_numpy() == oof["fold"].to_numpy()).all(), "calibrated and raw folds differ"
pred_B2 = np.array([CLASSES[i] for i in P["B2"].argmax(axis=1)])
assert (pred_B2 == oof["pred_B2"].to_numpy()).all(), "pred_B2 does not match the argmax of its probabilities"
pred = {m: oof[f"pred_{m}"].to_numpy() for m in ("A", "B1", "B2", "C")}


# ------------------------------------------------------------------ confidence
def confidence(p, prefix):
    ordered = np.sort(p, axis=1)
    entropy = -(p * np.log(np.clip(p, 1e-12, 1))).sum(axis=1) / np.log(p.shape[1])      # 0 = certain, 1 = no idea
    return {f"{prefix}_max": ordered[:, -1], f"{prefix}_margin": ordered[:, -1] - ordered[:, -2], f"{prefix}_entropy": entropy}


features = {}
features.update(confidence(P["B2"], "conf_B2"))
features.update(confidence(P["B2sig"], "conf_B2sig"))
features["conf_B2sig_of_pred"] = P["B2sig"][np.arange(len(table)), P["B2"].argmax(axis=1)]    # calibrated probability of the route B2 actually chose
features["conf_B1_max"] = P["B1"].max(axis=1)
features["conf_C_max"] = P["C"].max(axis=1)

# ------------------------------------------------------------------ disagreement
features["dis_B2_B1"] = (pred["B2"] != pred["B1"]).astype(int)
features["dis_B2_C"] = (pred["B2"] != pred["C"]).astype(int)
features["dis_B1_C"] = (pred["B1"] != pred["C"]).astype(int)
features["n_agree_with_B2"] = 2 - features["dis_B2_B1"] - features["dis_B2_C"]
features["l1_B2_C"] = np.abs(P["B2"] - P["C"]).sum(axis=1)
features["dis_B2_A"] = (pred["B2"] != pred["A"]).astype(int)                                    # group A_disagreement (flagged)

# ------------------------------------------------------------------ route
for j, c in enumerate(CLASSES):
    features[f"pred_B2_is_{c}"] = (pred_B2 == c).astype(int)
    features[f"proba_B2_{c}"] = P["B2"][:, j]

# ------------------------------------------------------------------ grounding and ambiguity (rules, no training)
grounding = pd.DataFrame([grounding_features(text[i]) for i in table["id"]])
ambiguity = pd.DataFrame([ambiguity_features(text[i]) for i in table["id"]])
for column in grounding.columns:
    features[f"ground_{column.replace('grounding_', '')}"] = grounding[column].to_numpy()
for column in ambiguity.columns:
    features[column] = ambiguity[column].to_numpy()

# ------------------------------------------------------------------ interactions: a signal that means something DIFFERENT depending on the route B2 chose
# (Exploratory finding on the development questions: among questions B2 sent to SQL, low grounding goes with errors; among questions it sent to
#  GENERAL or CLARIFY, high grounding goes with errors. Pooled, the two cancel out, so a plain linear model cannot use grounding.)
INTERACTION_BASES = ["ground_score", "ground_n_unsupported_strong", "ground_n_unknown", "ambig_n_vague", "ambig_no_entity_or_metric"]
for base in INTERACTION_BASES:
    for c in CLASSES:
        features[f"{base}_x_pred_{c}"] = features[base] * features[f"pred_B2_is_{c}"]

table = pd.concat([table, pd.DataFrame(features)], axis=1)
table["pred_B2"] = pred_B2
table["error_B2"] = (pred_B2 != table["route"].to_numpy()).astype(int)                          # the target: was the router wrong?
table["costly_error_B2"] = ((pred_B2 == "SQL") & (table["route"].to_numpy() != "SQL")).astype(int)   # a non-SQL question sent to SQL
table.to_csv("data/results/deferral_features.csv", index=False)

GROUPS = {"confidence": [c for c in features if c.startswith("conf_")],
          "disagreement": ["dis_B2_B1", "dis_B2_C", "dis_B1_C", "n_agree_with_B2", "l1_B2_C"],
          "grounding": [c for c in features if c.startswith("ground_") and "_x_pred_" not in c],
          "ambiguity": [c for c in features if c.startswith("ambig_") and "_x_pred_" not in c],
          "route": [c for c in features if c.startswith("pred_B2_is_") or c.startswith("proba_B2_")],
          "interaction": [c for c in features if "_x_pred_" in c],
          "A_disagreement": ["dis_B2_A"]}

# default feature set: the five main groups, minus constant columns and near-duplicates (absolute correlation of 0.99 or more with a feature already kept).
# The confidence features are listed in a preferred order so that the most direct one of a duplicate cluster is the one kept.
PREFERRED = ["conf_B2_max", "conf_B2sig_of_pred", "conf_B2_entropy", "conf_B2_margin", "conf_B2sig_max", "conf_B2sig_entropy", "conf_B2sig_margin", "conf_B1_max", "conf_C_max"]
candidates = PREFERRED + [c for g in ("disagreement", "grounding", "ambiguity", "route", "interaction") for c in GROUPS[g]]
default_set, dropped = [], {}
correlation = pd.DataFrame(features).corr().abs()
for c in candidates:
    if table[c].nunique() < 2:
        dropped[c] = "constant in the development questions"
        continue
    twin = next((k for k in default_set if correlation.loc[c, k] >= 0.99), None)
    if twin:
        dropped[c] = f"near-duplicate of {twin} (correlation {correlation.loc[c, twin]:.2f})"
    else:
        default_set.append(c)
json.dump({"default_feature_set": default_set, "dropped_from_default": dropped,
           "groups": GROUPS, "target": "error_B2", "costly_target": "costly_error_B2",
           "note": "A_disagreement is excluded from the default set as a precaution (Model A was tuned on train-split questions); no sign of inflation was found, see docs/deferral_features.md."},
          open("data/results/deferral_feature_groups.json", "w"), indent=2)

# ------------------------------------------------------------------ checks
numeric = [c for g in GROUPS.values() for c in g]
problems = []
if table[numeric].isna().any().any():
    problems.append("NaN values: " + ", ".join(table[numeric].columns[table[numeric].isna().any()]))
if not np.isfinite(table[numeric].to_numpy(dtype=float)).all():
    problems.append("infinite values")
constant = [c for c in numeric if table[c].nunique() < 2]
if table["id"].duplicated().any():
    problems.append("duplicate ids")
if set(table["id"]) & test_ids:
    problems.append("test questions present")
assert not problems, problems

DESCRIPTION = {
    "conf_B2_max": "B2's highest probability", "conf_B2_margin": "gap between B2's top two probabilities", "conf_B2_entropy": "B2's entropy (0 certain, 1 no idea)",
    "conf_B2sig_max": "highest probability after sigmoid calibration (cross-fitted)", "conf_B2sig_margin": "top-two gap after calibration",
    "conf_B2sig_entropy": "entropy after calibration", "conf_B2sig_of_pred": "calibrated probability of the route B2 actually chose",
    "conf_B1_max": "B1's highest probability", "conf_C_max": "C's highest probability",
    "dis_B2_B1": "B1 predicts a different route than B2", "dis_B2_C": "C predicts a different route than B2", "dis_B1_C": "B1 and C disagree",
    "n_agree_with_B2": "how many of B1 and C agree with B2 (0 to 2)", "l1_B2_C": "total difference between B2's and C's probabilities",
    "dis_B2_A": "the keyword rules (A) predict a different route than B2 (FLAGGED: A was tuned on train-split questions)",
    "pred_B2_is_CLARIFY": "B2 chose CLARIFY", "pred_B2_is_GENERAL": "B2 chose GENERAL", "pred_B2_is_SQL": "B2 chose SQL",
    "proba_B2_CLARIFY": "B2's probability of CLARIFY", "proba_B2_GENERAL": "B2's probability of GENERAL", "proba_B2_SQL": "B2's probability of SQL",
    "ground_score": "schema-grounding score (0 to 1)", "ground_coverage": "share of content words that are grounded", "ground_n_content_words": "content words",
    "ground_n_grounded": "grounded words", "ground_n_unknown": "words matching nothing", "ground_n_unsupported_strong": "strongly unsupported concepts found",
    "ground_n_unsupported_weak": "weak unsupported hints found", "ground_schema_match": "a table, column or synonym word is present",
    "ground_product_match": "a product word or code is present", "ground_product_name_match": "two consecutive words of one product name are present",
    "ambig_n_vague": "vague words", "ambig_vague_time": "time word with no fixed period (recently, lately)", "ambig_n_unresolved_ref": "pronouns with nothing to refer to",
    "ambig_tell_me_about": "'tell me about ...'", "ambig_very_short": "three words or fewer", "ambig_bare_question": "only question words",
    "ambig_no_entity_or_metric": "no database word and no product name", "ambig_n_tokens": "number of words"}
for base in INTERACTION_BASES:
    for c in CLASSES:
        DESCRIPTION[f"{base}_x_pred_{c}"] = f"`{base}`, counted only when B2 chose {c} (0 otherwise)"
GROUP_OF = {c: g for g, cols in GROUPS.items() for c in cols}

y = table["error_B2"].to_numpy()
L = ["# Deferral model feature table (New Day 16)", "",
     f"Generated by `src/build_deferral_features.py` on {datetime.date.today().isoformat()}. Table: `data/results/deferral_features.csv`. "
     "Groups for the ablations: `data/results/deferral_feature_groups.json`.", "",
     "> **Provisional.** Labels are unreviewed (Day 10 waits for a second annotator), so the target (\"was the router wrong?\") rests on unreviewed labels. "
     "The **test split is not in this table** (checked).", "",
     "## What the table is", "",
     f"- **{len(table)} development questions** (train {int((table['split'] == 'train').sum())}, validation {int((table['split'] == 'validation').sum())}) in {table['family_id'].nunique()} families, with the family-grouped `fold` (1 to 5) used on Day 14.",
     "- **The router is Model B2** (chosen on Day 14). **Target `error_B2`** = 1 if B2's predicted route differs from the labelled route. "
     f"{int(y.sum())} of {len(y)} questions ({100 * y.mean():.1f}%) are errors. **`costly_error_B2`** = a non-SQL question sent to SQL: {int(table['costly_error_B2'].sum())} questions.",
     "- **No leakage by construction:** every model-based feature comes from the out-of-fold predictions of Day 14 (the model never saw the question or its family); "
     "the calibrated probabilities were cross-fitted over the same folds; grounding and ambiguity are rules without training.",
     "- **Model A's disagreement is a separate, flagged group** and is **not** in the default feature set: A's rules were refined on train-split questions, so on those rows A is unusually accurate and its disagreement "
     "would look more informative than it will on new questions.", "",
     "## Checks", "", f"- {len(table)} rows; ids unique; no test questions; no missing or infinite values in any of the {len(numeric)} features.",
     "- Constant features (no information): " + (", ".join(constant) if constant else "none") + ".", "",
     "## Feature dictionary, with a first look (no model trained)", "",
     "AUC = if you pick one question B2 got wrong and one it got right at random, how often is the feature value higher for the wrong one? **Above 0.5: higher value goes with errors. Below 0.5: higher value goes with correct answers. 0.5: no relation.** "
     "This is a screening aid, not a result: it ignores combinations of features, and the labels are unreviewed.", "",
     "| Feature | Group | Meaning | AUC for B2's error | AUC for the costly error |", "|---|---|---|---:|---:|"]
costly = table["costly_error_B2"].to_numpy()
for c in numeric:
    a = roc_auc_score(y, table[c]) if table[c].nunique() > 1 else float("nan")
    b = roc_auc_score(costly, table[c]) if table[c].nunique() > 1 else float("nan")
    L.append(f"| `{c}` | {GROUP_OF[c]} | {DESCRIPTION[c]} | {a:.2f} | {b:.2f} |")
L += ["", "## Error rate of B2 by what it predicted and by language", "", "| Group | Questions | B2 errors | Error rate |", "|---|---:|---:|---:|"]
for column, values in (("pred_B2", CLASSES), ("lang", ["en", "hinglish", "kannada"])):
    for v in values:
        part = table[table[column] == v]
        L.append(f"| {'B2 predicted ' if column == 'pred_B2' else ''}{v} | {len(part)} | {int(part['error_B2'].sum())} | {100 * part['error_B2'].mean():.1f}% |")
# ---- the finding that shaped the table: the same signal can mean opposite things for different predicted routes
def screening_auc(frame, column):
    return roc_auc_score(frame["error_B2"], frame[column]) if frame["error_B2"].nunique() == 2 and frame[column].nunique() > 1 else float("nan")


L += ["", "## The same signal can mean opposite things for different predicted routes (exploratory)", "",
      "Pooled over all questions, the grounding features look useless (AUC about 0.5). Looked at **within the route B2 chose**, they are among the strongest signals, "
      "but with **opposite signs**: among questions B2 sent to SQL, *low* grounding goes with errors (a SQL-looking question that the database cannot answer); among questions it sent to GENERAL or CLARIFY, "
      "*high* grounding goes with errors (a question the database can answer was turned away). The two effects cancel when pooled, so a plain linear deferral model cannot use grounding. "
      "That is why the table has an **interaction** group (each key signal counted only for one predicted route).", "",
      "AUC for B2's error, within each predicted route (above 0.5: higher value goes with errors):", "",
      "| Feature | All questions | B2 chose SQL | B2 chose GENERAL | B2 chose CLARIFY |", "|---|---:|---:|---:|---:|"]
by_route = {"all": table, "SQL": table[table["pred_B2"] == "SQL"], "GENERAL": table[table["pred_B2"] == "GENERAL"], "CLARIFY": table[table["pred_B2"] == "CLARIFY"]}
L.append("| *questions (errors)* | " + " | ".join(f"{len(p)} ({int(p['error_B2'].sum())})" for p in by_route.values()) + " |")
for c in ["conf_B2_max", "conf_B2sig_of_pred", "dis_B2_C", "l1_B2_C", "ground_score", "ground_n_unsupported_strong", "ground_n_unknown", "ambig_n_vague", "ambig_no_entity_or_metric"]:
    L.append(f"| `{c}` | " + " | ".join(f"{screening_auc(p, c):.2f}" for p in by_route.values()) + " |")
sql_rows = by_route["SQL"].copy()
sql_rows["band"] = pd.cut(sql_rows["ground_score"], [-0.01, 0.4, 0.8, 1.0], labels=["low (0.4 or less)", "medium (0.4 to 0.8)", "high (above 0.8)"])
L += ["", "Among the questions B2 sent to SQL (an error here means a question that should not run a query was sent to SQL):", "",
      "| Grounding score | Questions | B2 wrong | Error rate |", "|---|---:|---:|---:|"]
for band, group in sql_rows.groupby("band", observed=True):
    L.append(f"| {band} | {len(group)} | {int(group['error_B2'].sum())} | {100 * group['error_B2'].mean():.0f}% |")
L += ["", "**Read this honestly.** (1) It was found by looking at these development questions, so it is **exploratory**: Day 17's cross-validated deferral model and the test split (Day 26) must confirm it. "
      "(2) It is partly built in: the unsupported-topic dictionary encodes the same rule the labels follow (\"data we do not have means CLARIFY\"), and the dictionary and the questions share an author. "
      "(3) 23 questions in the low band is a small group.", "",
      "### Is Model A's disagreement inflated because A was tuned on train-split questions?", "",
      "| Original split | Questions | AUC of `dis_B2_A` for B2's error |", "|---|---:|---:|"]
for split in ("train", "validation"):
    part = table[table["split"] == split]
    L.append(f"| {split}{' (A was tuned here)' if split == 'train' else ' (A never saw these)'} | {len(part)} | {screening_auc(part, 'dis_B2_A'):.2f} |")
L += ["", "If A's tuning inflated the signal, the validation figure would be clearly lower. It is not, so there is **no sign of inflation here**. `dis_B2_A` stays out of the default set as a precaution "
      "(A's rules and dictionary were written by the same author as the questions) and Day 18's ablation can test it explicitly.", ""]

redundant = []
corr = table[numeric].corr(numeric_only=True).abs()
for i, a in enumerate(numeric):
    for b in numeric[i + 1:]:
        if corr.loc[a, b] > 0.95:
            redundant.append((a, b, corr.loc[a, b]))
L += ["", "## Features that carry almost the same information (absolute correlation above 0.95)", ""]
L += [f"- `{a}` and `{b}` ({r:.2f})" for a, b, r in redundant] or ["- none"]
L += ["", "## Default feature set for the deferral model", "",
      f"**{len(default_set)} features**: the groups confidence, disagreement, grounding, ambiguity, route and interaction, minus the columns below (listed in `data/results/deferral_feature_groups.json`). "
      "Removing exact duplicates keeps the logistic regression stable; it does not remove information.", ""]
L += [f"- dropped `{c}`: {reason}" for c, reason in dropped.items()] or ["- nothing dropped"]
L += ["", "Day 18's ablations use the groups: grounding only, ambiguity only, disagreement only, and all combined (plus confidence, which both the ordinary-threshold baseline and the proposed method use).", "",
      "## Caveats", "",
      "- **Circular helpers:** the grounding and ambiguity word lists, and the dictionary behind them, were written by the same assistant that wrote the questions. Hinglish and Kannada entries are unreviewed.",
      "- **Small data:** 612 questions and about 118 errors limit how many features a deferral model can use without overfitting. The folds in the table are meant for cross-validation on Day 17.",
      "- **The test split is not here.** The deferral model is evaluated once on it on Day 26, with features built the same way."]
open("docs/deferral_features.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print(f"{len(table)} rows x {len(table.columns)} columns; {len(numeric)} features; errors {int(y.sum())} ({100 * y.mean():.1f}%); costly {int(costly.sum())}")
print("groups:", {g: len(c) for g, c in GROUPS.items()})
print("constant features:", constant or "none")
print("Saved data/results/deferral_features.csv, data/results/deferral_feature_groups.json, docs/deferral_features.md")
