"""
make_splits.py
--------------
Splits data/questions.csv into train / validation / test, BY FAMILY.

Why by family: every question has a family_id shared by its paraphrases, Hinglish and
Kannada versions and typo versions. If one family had questions in both train and test,
the model would be tested on questions it has effectively already seen, and the score would
look better than it really is. So a whole family always goes to ONE split.

Split sizes: about 60% train / 20% validation / 20% test.
  - train       fits the classifiers
  - validation  calibrates the classifiers and trains the deferral model
  - test        is NOT used until the final evaluation (Day 26)

How: scikit-learn's StratifiedGroupKFold cuts the families into 5 folds of similar size that
keep the mix of question kinds similar. Fold 0 = test, fold 1 = validation, folds 2-4 = train.
We try 200 random seeds and keep the one whose splits are most balanced. "Balanced" is judged
ONLY from the labels (route, language, query type, subtype), never from any model result.

Output (the single source of truth is the id -> split table, so fixing a label in
questions.csv never makes the splits stale):
  data/splits/splits.csv           columns: id, family_id, split
  data/splits/split_manifest.json  seed, sizes, balance score, file hashes

Run from the project root:   python src/make_splits.py
To replace existing splits:  python src/make_splits.py --force
(Replacing the splits changes the test set, so only do it when the dataset itself has grown.)
"""

import argparse
import datetime
import hashlib
import json
import os
import sys
import warnings

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

QUESTIONS_PATH = "data/questions.csv"
SPLITS_PATH = "data/splits/splits.csv"
MANIFEST_PATH = "data/splits/split_manifest.json"

N_FOLDS = 5                                   # 5 folds -> 1 test + 1 validation + 3 train = 20/20/60
FOLD_TO_SPLIT = {0: "test", 1: "validation", 2: "train", 3: "train", 4: "train"}
N_SEEDS = 200

parser = argparse.ArgumentParser()
parser.add_argument("--force", action="store_true", help="replace existing splits (this changes the test set)")
args = parser.parse_args()
if os.path.exists(SPLITS_PATH) and not args.force:
    sys.exit(f"{SPLITS_PATH} already exists. Run with --force only if the dataset has grown "
             "(replacing the splits changes the test set).")


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def note(notes, key):
    """Read key=value from the semicolon-separated notes column."""
    for token in notes.split(";"):
        if token.startswith(key + "="):
            return token.split("=", 1)[1]
    return ""


df = pd.read_csv(QUESTIONS_PATH, dtype=str, keep_default_na=False)
df["lang"] = df["notes"].apply(lambda n: note(n, "lang"))
df["sub"] = df["notes"].apply(lambda n: note(n, "sub"))

# The "stratum" is the kind of question we want spread evenly over the splits:
# the query type for SQL questions, route + subtype for the others (about 19 kinds).
df["stratum"] = np.where(df["route"] == "SQL", df["query_type"], df["route"] + ":" + df["sub"])

# Attributes used to judge how balanced a split is (labels only).
ATTRIBUTES = ["route", "lang", "stratum"]
total_by_value = {a: df[a].value_counts() for a in ATTRIBUTES}


# A kind of question (stratum) that has at least this many families should appear in EVERY split.
MIN_FAMILIES_TO_REQUIRE = 3
families_per_stratum = df.groupby("stratum")["family_id"].nunique()
required_strata = set(families_per_stratum[families_per_stratum >= MIN_FAMILIES_TO_REQUIRE].index)


def imbalance(split_of_row):
    """Lower is better. Two parts:
    (1) Sum of |actual count - expected count| over every (attribute value, split), divided by the number of rows.
        Expected count = the value's overall count x the split's share of all rows. 0 = perfectly balanced.
    (2) A penalty of 1 for every required kind of question that is missing from a split."""
    share = split_of_row.value_counts(normalize=True)
    score = 0.0
    for a in ATTRIBUTES:
        counts = pd.crosstab(df[a], split_of_row).reindex(columns=["train", "validation", "test"], fill_value=0)
        expected = pd.DataFrame({s: total_by_value[a] * share[s] for s in ("train", "validation", "test")})
        score += (counts - expected.reindex(counts.index)).abs().to_numpy().sum() / len(df)
        if a == "stratum":
            score += sum(1 for stratum in required_strata for s in ("train", "validation", "test") if counts.loc[stratum, s] == 0)
    return score


best = None
with warnings.catch_warnings():
    warnings.simplefilter("ignore")           # tiny stratum groups trigger a harmless warning
    for seed in range(N_SEEDS):
        folds = np.full(len(df), -1)
        cv = StratifiedGroupKFold(n_splits=N_FOLDS, shuffle=True, random_state=seed)
        for fold, (_, idx) in enumerate(cv.split(df, df["stratum"], groups=df["family_id"])):
            folds[idx] = fold
        split_of_row = pd.Series(folds).map(FOLD_TO_SPLIT)
        score = imbalance(split_of_row)
        if best is None or score < best[0]:
            best = (score, seed, split_of_row)

score, seed, split_of_row = best
out = pd.DataFrame({"id": df["id"], "family_id": df["family_id"], "split": split_of_row.values})

# Safety check: no family may appear in two splits.
assert (out.groupby("family_id")["split"].nunique() == 1).all(), "a family was split across sets!"

os.makedirs(os.path.dirname(SPLITS_PATH), exist_ok=True)
out.to_csv(SPLITS_PATH, index=False)

manifest = {
    "created": datetime.date.today().isoformat(),
    "seed": int(seed),
    "seeds_tried": N_SEEDS,
    "method": "StratifiedGroupKFold(5 folds); fold 0 = test, fold 1 = validation, folds 2-4 = train; groups = family_id",
    "imbalance_score": round(float(score), 4),
    "required_kinds_missing_from_a_split": int(sum(1 for st in required_strata for s in ("train", "validation", "test")
                                                  if not ((df["stratum"] == st) & (out["split"] == s)).any())),
    "rows": {s: int((out["split"] == s).sum()) for s in ("train", "validation", "test")},
    "families": {s: int(out[out["split"] == s]["family_id"].nunique()) for s in ("train", "validation", "test")},
    "questions_rows_at_split_time": int(len(df)),
    "splits_csv_sha256": sha256(SPLITS_PATH),
    "note": "The test set must not be used for tuning or model selection. It is used once, on Day 26.",
}
json.dump(manifest, open(MANIFEST_PATH, "w"), indent=2)

print(f"Best seed: {seed} (imbalance score {score:.3f}; lower is better)")
for s in ("train", "validation", "test"):
    print(f"  {s:<11}{manifest['rows'][s]:>5} questions  {manifest['families'][s]:>4} families  "
          f"({100 * manifest['rows'][s] / len(df):.0f}%)")
print(f"\nSaved {SPLITS_PATH} and {MANIFEST_PATH}")
