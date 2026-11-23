"""
fit_final_router.py  (New Day 21)
---------------------------------
Fits the Stage 1 models that the live pipeline (src/pipeline.py) needs, on ALL 612 development questions (train + validation).
The test split is never loaded.

Why this is needed: the models saved on Days 11 to 13 were trained on the train split only, and the deferral model D (Day 17) was trained
on features computed from out-of-fold predictions of models that saw about 490 questions. A system that answers new questions should use
every development question it has. This script refits, in the same way as src/cross_validation.py:

  B1  word TF-IDF + logistic regression          (C chosen from 1, 10, 100 by 3-fold family-grouped cross-validation on the 612)
  B2  word + character TF-IDF + logistic regression   (the router)
  C   MiniLM sentence embedding + logistic regression  (embeddings of the 612 come from the cache written on Day 12)
  a sigmoid calibrator for B2, fitted on the 612 OUT-OF-FOLD B2 probabilities of Day 14 (data/results/cv_oof_predictions.csv),
      so that it is trained on honest probabilities, not on B2's in-sample ones.

Output: models/router_final.joblib  (a dict). Nothing here is evaluated: evaluating a model on the questions it was trained on proves nothing.
For measuring the pipeline on development questions, src/evaluate_pipeline.py uses the out-of-fold predictions instead.
These models are NOT frozen until Day 25.

Run from the project root:   python src/fit_final_router.py
"""

import hashlib
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline, make_union

from probability_passthrough import ProbabilityPassThrough

warnings.filterwarnings("ignore")
SEED = 0
CLASSES = ["CLARIFY", "GENERAL", "SQL"]
C_GRID = [1, 10, 100]                                    # the grid of src/cross_validation.py
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
data = questions.merge(splits[["id", "split"]], on="id")
data = data[data["split"].isin(["train", "validation"])].reset_index(drop=True)
assert set(data["split"]) <= {"train", "validation"} and len(data) == 612, "development questions only"
texts, routes, families = data["question"], data["route"].to_numpy(), data["family_id"].to_numpy()

stored = np.load("data/cache/minilm_train_validation.npz", allow_pickle=False)
cached = {(i, h): v for i, h, v in zip(stored["ids"], stored["hashes"], stored["vectors"])}
embeddings = np.stack([cached[(i, hashlib.sha1(q.encode("utf-8")).hexdigest())] for i, q in zip(data["id"], data["question"])])


def tfidf_pipeline(kind):
    word = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    features = word if kind == "word" else make_union(word, TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True))
    return make_pipeline(features, LogisticRegression(max_iter=3000, random_state=SEED))


def tuned(estimator, parameter):
    return GridSearchCV(estimator, {parameter: C_GRID}, cv=StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=SEED), scoring="f1_macro", refit=True)


final = {"classes": CLASSES, "embedding_model": EMBEDDING_MODEL, "trained_on": "all 612 development questions (train + validation)", "chosen_C": {}}
for name, kind in (("B1", "word"), ("B2", "word+char")):
    search = tuned(tfidf_pipeline(kind), "logisticregression__C").fit(texts, routes, groups=families)
    assert list(search.classes_) == CLASSES
    final[name] = search.best_estimator_
    final["chosen_C"][name] = search.best_params_["logisticregression__C"]
search = tuned(LogisticRegression(max_iter=3000, random_state=SEED), "C").fit(embeddings, routes, groups=families)
final["C"] = search.best_estimator_
final["chosen_C"]["C"] = search.best_params_["C"]

oof = pd.read_csv("data/results/cv_oof_predictions.csv", dtype={"id": str})
assert list(oof["id"]) == list(data["id"]), "out-of-fold rows are in a different order than the development questions"
oof_B2 = oof[[f"proba_B2_{c}" for c in CLASSES]].to_numpy()
final["B2_sigmoid_calibrator"] = CalibratedClassifierCV(FrozenEstimator(ProbabilityPassThrough(CLASSES).fit()), method="sigmoid").fit(oof_B2, routes)

joblib.dump(final, "models/router_final.joblib")
print("chosen C:", final["chosen_C"])
print("Saved models/router_final.joblib (not frozen until Day 25; not evaluated here: it was trained on every question it could be tested on)")
