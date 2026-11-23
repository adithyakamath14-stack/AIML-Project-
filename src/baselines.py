"""
baselines.py
------------
Stage 1 router, baselines A, B and C (PROJECT_PLAN_v2). The router reads a question and
decides its ROUTE: SQL (run a query), GENERAL (answer without the database) or CLARIFY (ask / refuse).

  Model A  keyword rules (no training). The keyword lists come from src/synonyms.json.
  Model B  TF-IDF + Logistic Regression, trained on the train split.
           B1 uses word features only. B2 adds character n-grams, which cope better with typos and
           with Hinglish / Kannada spelling variants.
  Model C  sentence embeddings (all-MiniLM-L6-v2, pretrained, not fine-tuned) + Logistic Regression.
           Embeddings are cached in data/cache/ so each question is encoded only once.

Fair-test rules followed here
  - The TEST split is never loaded. load_split() refuses it (it is used once, on Day 26).
  - Model A's rules were refined by looking at errors on the TRAIN split only.
  - Model B's one setting (the regularisation strength C) is chosen by 5-fold cross-validation on the
    TRAIN split, grouped by family. The validation split is then used once to report the scores.
  - Confidence intervals resample whole FAMILIES, because questions in one family are not independent.

Outputs
  docs/results_baselines_validation.md         the report
  data/results/baselines_validation_predictions.csv
  models/model_B1_word_tfidf_lr.joblib, models/model_B2_word_char_tfidf_lr.joblib, models/model_C_minilm_lr.joblib

Run from the project root:   python src/baselines.py
Only look at the rules' errors on train:   python src/baselines.py --dev-rules
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline, make_union

warnings.filterwarnings("ignore")
ROUTES = ["SQL", "GENERAL", "CLARIFY"]
SEED = 0
BOOTSTRAPS = 2000

parser = argparse.ArgumentParser()
parser.add_argument("--dev-rules", action="store_true", help="show Model A's mistakes on the TRAIN split only, then stop")
args = parser.parse_args()


def load_split(name):
    """Questions of one split. The test split is deliberately impossible to load here."""
    assert name in ("train", "validation"), "the test split must not be used before the final evaluation (Day 26)"
    questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
    splits = pd.read_csv("data/splits/splits.csv", dtype=str)
    data = questions.merge(splits[["id", "split"]], on="id")
    data = data[data["split"] == name].reset_index(drop=True)
    data["lang"] = data["notes"].str.extract(r"lang=(\w+)")[0]
    data["hard"] = data["notes"].str.extract(r"hard=(\w+)")[0].fillna("")
    return data


from keyword_router import keyword_router   # Model A (keyword rules) lives in src/keyword_router.py

# =====================================================================
# scoring helpers
# =====================================================================
def macro_f1(truth, pred):
    return f1_score(truth, pred, labels=ROUTES, average="macro", zero_division=0)


def family_bootstrap(df, columns, functions):
    """95% intervals that resample whole families. functions: name -> f(df_resampled) -> number."""
    rng = np.random.default_rng(SEED)
    index_by_family = [g.index.to_numpy() for _, g in df.groupby("family_id")]
    draws = {name: [] for name in functions}
    for _ in range(BOOTSTRAPS):
        pick = rng.integers(0, len(index_by_family), len(index_by_family))
        sample = df.loc[np.concatenate([index_by_family[i] for i in pick])]
        for name, f in functions.items():
            draws[name].append(f(sample))
    return {name: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) for name, v in draws.items()}


# =====================================================================
train = load_split("train")
print(f"train: {len(train)} questions in {train['family_id'].nunique()} families")

if args.dev_rules:
    train["pred_A"] = train["question"].apply(keyword_router)
    print(f"Model A on TRAIN: accuracy {accuracy_score(train['route'], train['pred_A']):.3f}, macro F1 {macro_f1(train['route'], train['pred_A']):.3f}")
    wrong = train[train["route"] != train["pred_A"]]
    print(f"{len(wrong)} mistakes (train only). Truth -> predicted:")
    for _, r in wrong.iterrows():
        print(f"  {r['route']:<8}-> {r['pred_A']:<8} {r['question']}")
    raise SystemExit

validation = load_split("validation")
print(f"validation: {len(validation)} questions in {validation['family_id'].nunique()} families")

# ---------------- Model A ----------------
train["pred_A"] = train["question"].apply(keyword_router)
validation["pred_A"] = validation["question"].apply(keyword_router)

# ---------------- Model B: choose C by grouped cross-validation on TRAIN ----------------
def build(kind, C):
    word = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    if kind == "word":
        features = word
    else:
        features = make_union(word, TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True))
    return make_pipeline(features, LogisticRegression(C=C, max_iter=3000, random_state=SEED))


cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
cv_rows, best = [], {}
for kind in ("word", "word+char"):
    for C in (1, 10, 100):
        predicted = cross_val_predict(build(kind, C), train["question"], train["route"], groups=train["family_id"], cv=cv)
        score = macro_f1(train["route"], predicted)
        cv_rows.append((kind, C, score))
        if kind not in best or score > best[kind][1]:
            best[kind] = (C, score)

models = {}
for kind, label in (("word", "B1"), ("word+char", "B2")):
    C = best[kind][0]
    model = build(kind, C).fit(train["question"], train["route"])
    models[label] = (kind, C, model)
    validation[f"pred_{label}"] = model.predict(validation["question"])
    validation[f"proba_{label}_max"] = model.predict_proba(validation["question"]).max(axis=1)
os.makedirs("models", exist_ok=True)
joblib.dump(models["B1"][2], "models/model_B1_word_tfidf_lr.joblib")
joblib.dump(models["B2"][2], "models/model_B2_word_char_tfidf_lr.joblib")

# ---------------- Model C: MiniLM sentence embeddings + logistic regression ----------------
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"      # pretrained, NOT fine-tuned (plan model C)
EMBED_CACHE = "data/cache/minilm_train_validation.npz"


def embed(df):
    """One 384-number vector per question, in the order of df.
    Cached on disk (key = question id + a hash of the text), so each question is encoded only once.
    Only train and validation questions are ever embedded here: the test split stays untouched."""
    assert set(df["split"]) <= {"train", "validation"}, "test questions must not be embedded before Day 26"
    cache = {}
    if os.path.exists(EMBED_CACHE):
        stored = np.load(EMBED_CACHE, allow_pickle=False)
        cache = {(i, h): v for i, h, v in zip(stored["ids"], stored["hashes"], stored["vectors"])}
    keys = [(i, hashlib.sha1(q.encode("utf-8")).hexdigest()) for i, q in zip(df["id"], df["question"])]
    missing = [k for k in keys if k not in cache]
    if missing:
        from sentence_transformers import SentenceTransformer
        texts = df.set_index("id").loc[[k[0] for k in missing], "question"].tolist()
        encoder = SentenceTransformer(EMBED_MODEL, device="cpu")
        for key, vector in zip(missing, encoder.encode(texts, normalize_embeddings=True, batch_size=64)):
            cache[key] = vector.astype(np.float32)
        os.makedirs(os.path.dirname(EMBED_CACHE), exist_ok=True)
        np.savez(EMBED_CACHE, ids=np.array([k[0] for k in cache]), hashes=np.array([k[1] for k in cache]), vectors=np.stack(list(cache.values())))
        print(f"  encoded {len(missing)} questions with {EMBED_MODEL} (cached in {EMBED_CACHE})")
    else:
        print(f"  all {len(keys)} embeddings were found in the cache")
    return np.stack([cache[k] for k in keys])


X_train, X_validation = embed(train), embed(validation)
cv_C = []
best_C = None
for C in (0.1, 1, 10, 100):
    predicted = cross_val_predict(LogisticRegression(C=C, max_iter=3000, random_state=SEED), X_train, train["route"], groups=train["family_id"], cv=cv)
    score = macro_f1(train["route"], predicted)
    cv_C.append((C, score))
    if best_C is None or score > best_C[1]:
        best_C = (C, score)
model_C = LogisticRegression(C=best_C[0], max_iter=3000, random_state=SEED).fit(X_train, train["route"])
validation["pred_C"] = model_C.predict(X_validation)
validation["proba_C_max"] = model_C.predict_proba(X_validation).max(axis=1)
joblib.dump({"embedding_model": EMBED_MODEL, "classifier": model_C}, "models/model_C_minilm_lr.joblib")

# ---------------- diagnostics for the language question ----------------
# (1) Do the embeddings strongly encode WHICH LANGUAGE a question is in?
language_model = LogisticRegression(C=10, max_iter=3000, random_state=SEED).fit(X_train, train["lang"])
language_accuracy = accuracy_score(validation["lang"], language_model.predict(X_validation))
language_floor = (validation["lang"] == train["lang"].value_counts().idxmax()).mean()
# (2) Does meaning transfer ACROSS languages? Train on English questions only, test on every language.
english = (train["lang"] == "en").to_numpy()
b2_english = build("word+char", models["B2"][1]).fit(train.loc[english, "question"], train.loc[english, "route"])
c_english = LogisticRegression(C=best_C[0], max_iter=3000, random_state=SEED).fit(X_train[english], train.loc[english, "route"])
validation["pred_B2_english_only"] = b2_english.predict(validation["question"])
validation["pred_C_english_only"] = c_english.predict(X_validation)

# ---------------- also a "predict the most common route" floor ----------------
majority = train["route"].value_counts().idxmax()
validation["pred_majority"] = majority

# ---------------- save predictions ----------------
os.makedirs("data/results", exist_ok=True)
validation[["id", "family_id", "question", "route", "lang", "hard", "pred_majority", "pred_A", "pred_B1", "pred_B2", "pred_C",
            "proba_B1_max", "proba_B2_max", "proba_C_max"]].to_csv("data/results/baselines_validation_predictions.csv", index=False)

# =====================================================================
# the report
# =====================================================================
MODELS = [("Majority class (floor)", "pred_majority"), ("A: keyword rules", "pred_A"),
          ("B1: word TF-IDF + LR", "pred_B1"), ("B2: word+char TF-IDF + LR", "pred_B2"),
          ("C: MiniLM embeddings + LR", "pred_C")]
truth = validation["route"]

intervals = {}
for name, col in MODELS:
    intervals[col] = family_bootstrap(validation, None, {
        "acc": lambda d, c=col: accuracy_score(d["route"], d[c]),
        "f1": lambda d, c=col: macro_f1(d["route"], d[c])})
PAIRS = [("B1", "A"), ("B2", "A"), ("C", "A"), ("B2", "B1"), ("C", "B1"), ("C", "B2")]
col_of = {"A": "pred_A", "B1": "pred_B1", "B2": "pred_B2", "C": "pred_C"}
diff = family_bootstrap(validation, None, {
    f"{x}-{y}": (lambda d, x=x, y=y: macro_f1(d["route"], d[col_of[x]]) - macro_f1(d["route"], d[col_of[y]])) for x, y in PAIRS})

L = ["# Baseline results: Stage 1 router (Models A, B and C), validation split", "",
     f"Generated by `src/baselines.py` on {datetime.date.today().isoformat()}.", "",
     "> **Provisional.** The labels were written by one annotator (an AI assistant) and have **not** been reviewed by a human; the "
     "agreement check (Day 10) is still waiting for a second annotator. If labels change, these numbers must be re-run. "
     "The **test split was not used** (not even to compute embeddings).", "",
     f"- Train: {len(train)} questions ({train['family_id'].nunique()} families). Validation: {len(validation)} questions "
     f"({validation['family_id'].nunique()} families). The models never saw validation questions or their families.",
     "- Task: decide the route (SQL / GENERAL / CLARIFY). Macro F1 is the mean of the three per-class F1 scores, so each route counts equally.",
     "- Model C = the pretrained sentence-embedding model `all-MiniLM-L6-v2` (not fine-tuned) turning each question into 384 numbers, then logistic regression. "
     "Embeddings are cached in `data/cache/`.",
     "- 95% intervals resample whole families (2000 resamples). The validation set is small, so the intervals are wide.", "",
     "## Main table", "",
     "| Model | Accuracy | Macro F1 | Macro precision | Macro recall | Non-SQL sent to SQL | SQL not sent to SQL |", "|---|---:|---:|---:|---:|---:|---:|"]
non_sql = int((truth != "SQL").sum())
is_sql = int((truth == "SQL").sum())
for name, col in MODELS:
    p, r, f, _ = precision_recall_fscore_support(truth, validation[col], labels=ROUTES, average="macro", zero_division=0)
    wrong_sql = int(((validation[col] == "SQL") & (truth != "SQL")).sum())
    missed_sql = int(((validation[col] != "SQL") & (truth == "SQL")).sum())
    a_lo, a_hi = intervals[col]["acc"]
    f_lo, f_hi = intervals[col]["f1"]
    L.append(f"| {name} | {accuracy_score(truth, validation[col]):.3f} ({a_lo:.2f}-{a_hi:.2f}) | **{f:.3f}** ({f_lo:.2f}-{f_hi:.2f}) | "
             f"{p:.3f} | {r:.3f} | {wrong_sql} of {non_sql} | {missed_sql} of {is_sql} |")
L += ["", "*Non-SQL sent to SQL* is the costly mistake: a question that should not run a query is sent to SQL anyway. "
      "*SQL not sent to SQL* is a lost answer: the shopkeeper is asked to clarify, or gets a canned reply, when the database could have answered.",
      "All models answer every question (coverage 100%), so the incorrect-routing rate is 1 minus the accuracy. "
      "Trading coverage for fewer wrong routes (deferral) comes on Days 17 and 18.", "",
      "### Differences in macro F1 (paired, same validation questions)", "", "| Comparison | Difference | 95% interval | Intervals overlap zero? |", "|---|---:|---|---|"]
for x, y in PAIRS:
    base = macro_f1(truth, validation[col_of[x]]) - macro_f1(truth, validation[col_of[y]])
    lo, hi = diff[f"{x}-{y}"]
    L.append(f"| {x} minus {y} | {base:+.3f} | {lo:+.2f} to {hi:+.2f} | {'yes: do not claim a difference' if lo <= 0 <= hi else 'no'} |")

L += ["", "## How the settings were chosen (cross-validation on train only, grouped by family)", "",
      "| Model | C = 0.1 | C = 1 | C = 10 | C = 100 | chosen |", "|---|---:|---:|---:|---:|---|"]
for kind in ("word", "word+char"):
    scores = {C: s for k, C, s in cv_rows if k == kind}
    L.append(f"| B ({kind}) | not tried | {scores[1]:.3f} | {scores[10]:.3f} | {scores[100]:.3f} | C = {best[kind][0]} |")
scores_c = dict(cv_C)
L.append(f"| C (MiniLM embeddings) | {scores_c[0.1]:.3f} | {scores_c[1]:.3f} | {scores_c[10]:.3f} | {scores_c[100]:.3f} | C = {best_C[0]} |")
L += ["", "(Macro F1 in 5-fold cross-validation on the training questions. C is how weakly the model is regularised: larger = fits the training data harder.)", ""]

for name, col in MODELS[1:]:
    cm = pd.DataFrame(confusion_matrix(truth, validation[col], labels=ROUTES), index=[f"true {r}" for r in ROUTES], columns=[f"pred {r}" for r in ROUTES])
    p, r, f, s = precision_recall_fscore_support(truth, validation[col], labels=ROUTES, zero_division=0)
    L += [f"## {name}", "", "Confusion matrix (rows = true route, columns = predicted route):", "", "```", cm.to_string(), "```", "",
          "| Route | Precision | Recall | F1 | Questions |", "|---|---:|---:|---:|---:|"]
    L += [f"| {ROUTES[i]} | {p[i]:.2f} | {r[i]:.2f} | {f[i]:.2f} | {int(s[i])} |" for i in range(3)]
    L.append("")

L += ["## By language (validation)", "", "| Language | Questions | " + " | ".join(f"{n.split(':')[0]} acc / macro F1" for n, _ in MODELS[1:]) + " |",
      "|---|---:|" + "---:|" * 4]
for lang in ("en", "hinglish", "kannada"):
    d = validation[validation["lang"] == lang]
    cells = [f"{accuracy_score(d['route'], d[c]):.2f} / {macro_f1(d['route'], d[c]):.2f}" for _, c in MODELS[1:]]
    L.append(f"| {lang} | {len(d)} | " + " | ".join(cells) + " |")
L += ["", "Small groups: read these as hints, not conclusions. Training questions per language: " +
      ", ".join(f"{k} {int(v)}" for k, v in train["lang"].value_counts().items()) + ".", ""]

# ---- the language question ----
L += ["## Does MiniLM handle Hinglish and Kannada? Two diagnostics (validation)", "",
      "**1. Do the embeddings strongly encode the language?** A classifier that sees only the embedding can name the question's language with "
      f"**{100 * language_accuracy:.0f}%** accuracy on validation (always guessing English would give {100 * language_floor:.0f}%). "
      "If the language is that easy to read from the embedding, a route classifier built on it has room to learn the language instead of the intent.", "",
      "**2. Does meaning transfer across languages?** Train on the **English** training questions only "
      f"({int(english.sum())} questions), then test each language. If an embedding really places the same question in different languages close together, "
      "Model C should still work on Hinglish and Kannada. A word-based model cannot transfer, because it never saw those words.", "",
      "| Validation language | Questions | Always predict the most common route | B2 trained on all languages | B2 trained on English only | C trained on all languages | C trained on English only |",
      "|---|---:|---:|---:|---:|---:|---:|"]
for lang in ("en", "hinglish", "kannada"):
    d = validation[validation["lang"] == lang]
    cells = [accuracy_score(d["route"], d[c]) for c in ("pred_majority", "pred_B2", "pred_B2_english_only", "pred_C", "pred_C_english_only")]
    L.append(f"| {lang} | {len(d)} | " + " | ".join(f"{v:.2f}" for v in cells) + " |")
L += ["", "(Accuracy. Groups of 29 and 18 questions: a difference of a few questions is noise.)", "",
      "## By hard-case group (validation; accuracy)", "", "| Group | Questions | " + " | ".join(n.split(":")[0] for n, _ in MODELS[1:]) + " |", "|---|---:|---:|---:|---:|---:|"]
for tag in ("db_words", "sounds_sql", "vague", "no_keywords", "stock_word", "partial_match"):
    d = validation[validation["hard"] == tag]
    if len(d):
        L.append(f"| {tag} | {len(d)} | " + " | ".join(f"{accuracy_score(d['route'], d[c]):.2f}" for _, c in MODELS[1:]) + " |")
L += ["", "Groups with fewer than about 15 questions cannot support a conclusion."]
for label, col in (("B2", "pred_B2"), ("C", "pred_C")):
    L += ["", f"## Examples of Model {label} mistakes (validation, to understand the errors; the model was not changed after seeing them)", "",
          "| True | Predicted | Question |", "|---|---|---|"]
    for _, r in validation[validation["route"] != validation[col]].head(12).iterrows():
        L.append(f"| {r['route']} | {r[col]} | {r['question']} |")
L += ["", "## Caveats", "",
      "- **Unreviewed labels** (see the note at the top). **Small validation set:** differences of a few points are noise.",
      "- **Model A's rules and the dictionary they use were written by the same assistant that wrote the questions**, and a few dictionary phrases were added after "
      "seeing questions that are now in validation or test. Model A's score may therefore be slightly optimistic.",
      "- **Models B and C are uncalibrated** and have no deferral yet; their confidence values are not trustworthy probabilities. That comes on Days 13 to 18.",
      "- **Route only.** Query-type classification (Stage 2) and slot filling come on Day 19.",
      "- **Model C uses the plan's English-focused model.** A multilingual embedding model would change the plan, so it is only worth trying if the user decides so."]
open("docs/results_baselines_validation.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L[:24]))
print("\nSaved docs/results_baselines_validation.md, data/results/baselines_validation_predictions.csv and 3 model files in models/")
