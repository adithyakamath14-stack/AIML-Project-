"""
check_dataset.py
----------------
Checks data/questions.csv against docs/annotation_guidelines.md and checks the train /
validation / test split. Run it after every change to the questions or the splits.

It reports PASS / FAIL for each rule and exits with an error code if any rule fails.
It only READS files. The balance report prints label COUNTS for the test split (not
questions or model results), so the "test set untouched" rule still holds.

Run from the project root:   python src/check_dataset.py
"""

import collections
import difflib
import hashlib
import json
import os
import re
import sqlite3
import sys

import pandas as pd

QUESTIONS_PATH = "data/questions.csv"
SPLITS_PATH = "data/splits/splits.csv"
MANIFEST_PATH = "data/splits/split_manifest.json"
SYNONYMS_PATH = "src/synonyms.json"
DB_PATH = "db/kirana.db"

QUERY_TYPES = {"top_products", "total_revenue", "product_sales", "slow_or_unsold_products",
               "sales_by_period", "top_customers", "returns_summary"}
SUBS_GENERAL = {"definition", "advice", "greeting", "thanks", "help", "out_of_scope"}
SUBS_CLARIFY = {"unsupported", "ambiguous", "no_template", "product_not_found", "write_request", "unsupported_period"}
LANGS = {"en", "hinglish", "kannada"}
HARD = {"db_words", "no_keywords", "sounds_sql", "stock_word", "vague", "unsure", "partial_match"}
COLUMNS = ["id", "family_id", "question", "route", "query_type", "period", "product", "annotator", "notes"]
NEAR_DUPLICATE_THRESHOLD = 0.85
SPLITS = ["train", "validation", "test"]

failures = []


def check(name, passed, detail=""):
    print(f"  [{'PASS' if passed else 'FAIL'}] {name} {detail}")
    if not passed:
        failures.append(name)


def tokens(notes):
    return [t for t in notes.split(";") if t]


def kv(notes):
    return {t.split("=", 1)[0]: t.split("=", 1)[1] for t in tokens(notes) if "=" in t}


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


df = pd.read_csv(QUESTIONS_PATH, dtype=str, keep_default_na=False)
sql = df[df["route"] == "SQL"]

# ------------------------------------------------------------------
print("1. FORMAT")
check("columns are exactly the planned columns", list(df.columns) == COLUMNS)
check("ids are unique", df["id"].is_unique)
normalised = df["question"].str.lower().str.replace(r"[^a-z0-9 ]", "", regex=True).str.strip()
check("no duplicate questions (ignoring case and punctuation)", normalised.is_unique)
check("routes are SQL / GENERAL / CLARIFY", set(df["route"]) <= {"SQL", "GENERAL", "CLARIFY"})
print(f"      {len(df)} questions")

# ------------------------------------------------------------------
print("\n2. LABELLING RULES (docs/annotation_guidelines.md)")
check("every SQL row has a valid query_type", sql["query_type"].isin(QUERY_TYPES).all())
check("non-SQL rows have empty query_type, period and product",
      (df[df["route"] != "SQL"][["query_type", "period", "product"]] == "").all().all())
check("every product_sales row has a product", (sql[sql["query_type"] == "product_sales"]["product"] != "").all())
check("only product_sales rows have a product", (sql[sql["query_type"] != "product_sales"]["product"] == "").all())

bad_periods = []
for p in df["period"]:
    if p:
        parts = p.split("|")
        if len(parts) != 2 or not all(re.fullmatch(r"\d{4}-\d\d-\d\d", x) for x in parts) or not parts[0] < parts[1]:
            bad_periods.append(p)
check("every period is 'start|end' with start before end", not bad_periods, str(bad_periods))

bad_notes = []
for _, r in df.iterrows():
    toks, k = tokens(r["notes"]), kv(r["notes"])
    ok = k.get("src") in ("ai_draft", "template") and k.get("lang") in LANGS
    ok &= len([t for t in toks if t.startswith("hard=")]) <= 1
    if r["route"] == "GENERAL": ok &= k.get("sub") in SUBS_GENERAL
    if r["route"] == "CLARIFY": ok &= k.get("sub") in SUBS_CLARIFY
    if r["route"] == "SQL": ok &= "sub" not in k
    if k.get("sub") == "unsupported": ok &= "topic" in k
    if "hard" in k: ok &= k["hard"] in HARD
    for slot in ("top_n", "metric", "granularity"):
        if slot in k: ok &= r["route"] == "SQL"
    if not ok:
        bad_notes.append((r["id"], r["notes"]))
check("notes tokens follow the guidelines", not bad_notes, str(bad_notes))

synonyms = json.load(open(SYNONYMS_PATH, encoding="utf-8"))
topics = set(synonyms["unsupported_concepts"])
bad_topics = [r["id"] for _, r in df.iterrows() if kv(r["notes"]).get("topic") not in (None, *topics)]
check("every topic= value is a concept in synonyms.json", not bad_topics, str(bad_topics))

# product codes exist, and the product named in the question is the product coded
db = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
names = dict(db.execute("SELECT stock_code, description FROM products"))
check("every product code exists in the database", all(p in names for p in df["product"] if p))
mismatch = []
for _, r in df[df["product"] != ""].iterrows():
    q = r["question"].lower()
    words = [w for w in re.findall(r"[a-z0-9]+", names[r["product"]].lower()) if len(w) > 2]
    if r["product"].lower() not in q and sum(w in q for w in words) < 2:
        mismatch.append((r["id"], r["question"], names[r["product"]]))
check("the product named in each question matches its product code", not mismatch, str(mismatch))

# ------------------------------------------------------------------
print("\n3. FAMILIES")
families = df.groupby("family_id")
check("each family has one route", (families["route"].nunique() == 1).all())
check("each SQL family has one query_type", (sql.groupby("family_id")["query_type"].nunique() == 1).all())
templates = df[df["notes"].apply(lambda n: kv(n).get("src") == "template")]
template_families = set(templates["family_id"])
mixed = sorted(f for f in template_families
               if (df[df["family_id"] == f]["notes"].apply(lambda n: kv(n).get("src")) != "template").any())
check("a family with template questions contains only template questions", not mixed,
      f"({len(templates)} template rows in {len(template_families)} families; mixed: {mixed})")
sizes = families.size()
print(f"      {len(sizes)} families; size min {sizes.min()}, max {sizes.max()}, mean {sizes.mean():.1f}")

close = []
try:
    import numpy as np
    from rapidfuzz import fuzz, process
    # Fast: similarity (0-1) of every question with every other question, all at once.
    similarity = process.cdist(list(normalised), list(normalised), scorer=fuzz.ratio, workers=-1) / 100.0
    family = df["family_id"].to_numpy()
    rows_i, rows_j = np.where(np.triu(similarity > NEAR_DUPLICATE_THRESHOLD, k=1) & (family[:, None] != family[None, :]))
    close = [(df["id"].iloc[i], df["id"].iloc[j], round(float(similarity[i, j]), 2)) for i, j in zip(rows_i, rows_j)]
except ImportError:
    # Slow fallback if rapidfuzz is not installed
    rows = list(zip(df["id"], df["family_id"], normalised))
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if rows[i][1] != rows[j][1]:
                a, b = rows[i][2], rows[j][2]
                if abs(len(a) - len(b)) <= 0.3 * max(len(a), len(b)):
                    ratio = difflib.SequenceMatcher(None, a, b).ratio()
                    if ratio > NEAR_DUPLICATE_THRESHOLD:
                        close.append((rows[i][0], rows[j][0], round(ratio, 2)))
# Two near-identical questions with the SAME label can inflate a score if they land in train and test: merge their families.
# With DIFFERENT labels they cannot (memorising one gets the other wrong): that is a "minimal pair", which is allowed.
# The label includes the reason for CLARIFY/GENERAL questions (unsupported, product_not_found, definition, ...).
label = (df["route"] + ":" + df["query_type"] + ":" + df["notes"].apply(lambda n: kv(n).get("sub", ""))).set_axis(df["id"])
too_close = [c for c in close if label[c[0]] == label[c[1]]]
minimal_pairs = [c for c in close if label[c[0]] != label[c[1]]]
check(f"no near-duplicates (similarity > {NEAR_DUPLICATE_THRESHOLD}) with the same label in different families",
      not too_close, str(too_close) + "  -> merge these families")
if minimal_pairs:
    print(f"      minimal pairs kept (near-identical wording, different labels): {minimal_pairs}")

# ------------------------------------------------------------------
print("\n4. SPLITS (train / validation / test)")
if not os.path.exists(SPLITS_PATH):
    check("splits file exists", False, f"({SPLITS_PATH} not found: run python src/make_splits.py)")
    splits = None
else:
    splits = pd.read_csv(SPLITS_PATH, dtype=str, keep_default_na=False)
    manifest = json.load(open(MANIFEST_PATH))
    check("splits.csv is unchanged since make_splits.py wrote it", sha256(SPLITS_PATH) == manifest["splits_csv_sha256"])
    check("split names are train / validation / test", set(splits["split"]) == set(SPLITS))
    unassigned = sorted(set(df["id"]) - set(splits["id"]))
    unknown = sorted(set(splits["id"]) - set(df["id"]))
    check("split ids are unique and all exist in questions.csv", splits["id"].is_unique and not unknown, f"(unknown ids: {unknown[:5]})")
    if unassigned and not unknown and manifest["questions_rows_at_split_time"] < len(df):
        # The dataset has grown since the split was made. That is expected while we add questions.
        print(f"  [WARN] {len(unassigned)} questions have no split yet (splits were made when the dataset had "
              f"{manifest['questions_rows_at_split_time']} rows). Re-run: python src/make_splits.py --force")
    else:
        check("every question has exactly one split", not unassigned, f"(missing: {unassigned[:5]})")
    merged = df.merge(splits[["id", "split", "family_id"]], on="id", suffixes=("", "_split"))
    check("family_id in splits.csv matches questions.csv", (merged["family_id"] == merged["family_id_split"]).all())
    per_family = merged.groupby("family_id")["split"].nunique()
    leaking = list(per_family[per_family > 1].index)
    check("ZERO FAMILY LEAKAGE: no family appears in more than one split", not leaking, str(leaking))
    counts = merged["split"].value_counts()
    for s, target in zip(SPLITS, (0.60, 0.20, 0.20)):
        print(f"      {s:<11}{counts.get(s, 0):>4} questions ({100 * counts.get(s, 0) / len(merged):.0f}%, target {100 * target:.0f}%)")
    if len(merged) != manifest["questions_rows_at_split_time"]:
        print(f"      NOTE: the dataset has {len(merged)} rows, but the splits were made when it had "
              f"{manifest['questions_rows_at_split_time']}. Re-run make_splits.py if rows or families were added.")

# ------------------------------------------------------------------
print("\n5. BALANCE")
df["lang"] = df["notes"].apply(lambda n: kv(n).get("lang", ""))
df["sub"] = df["notes"].apply(lambda n: kv(n).get("sub", ""))
df["hard"] = df["notes"].apply(lambda n: kv(n).get("hard", ""))
print("   Whole dataset:")
print("     route    :", dict(df["route"].value_counts()))
print("     language :", dict(df["lang"].value_counts()), f"(English {100 * (df['lang'] == 'en').mean():.0f}%)")
print("     SQL types:", dict(sql["query_type"].value_counts()))
print("     CLARIFY  :", dict(df[df['route'] == 'CLARIFY']['sub'].value_counts()))
print("     GENERAL  :", dict(df[df['route'] == 'GENERAL']['sub'].value_counts()))
print("     hard     :", dict(df[df['hard'] != '']['hard'].value_counts()),
      "| typo rows:", int(df['notes'].apply(lambda n: 'typo' in tokens(n)).sum()), "| template rows:", len(templates))
if splits is not None:
    full = df.merge(splits[["id", "split"]], on="id")
    for title, column in [("route", "route"), ("language", "lang"), ("SQL query type", "query_type"), ("hard case", "hard")]:
        data = full[full[column] != ""] if column in ("query_type", "hard") else full
        table = pd.crosstab(data[column], data["split"]).reindex(columns=SPLITS, fill_value=0)
        print(f"   {title} per split:")
        print("     " + table.to_string().replace("\n", "\n     "))
    kinds = full.assign(kind=full["route"] + ":" + full["sub"].where(full["route"] != "SQL", full["query_type"]))
    missing = {s: sorted(set(kinds["kind"]) - set(kinds[kinds["split"] == s]["kind"])) for s in ("validation", "test")}
    for s, m in missing.items():
        print(f"   kinds of question with NO example in {s}: {m if m else 'none'}")

# ------------------------------------------------------------------
print("\n6. DICTIONARY COVERAGE (information only; the same assistant wrote both, so this is NOT independent evidence)")
owner = {}                         # phrase -> (concept, is_weak_hint)
for concept, c in synonyms["unsupported_concepts"].items():
    for lang in ("en", "hinglish", "kannada", "weak"):
        for phrase in c.get(lang, []):
            owner[phrase] = (concept, lang == "weak")
for kind, phrases in synonyms["supported_stock_phrases"].items():
    if kind != "note":
        for phrase in phrases:
            owner[phrase] = ("SUPPORTED:" + kind, False)


def topics_in(question, include_weak=True):
    """Concepts found in the question, longest phrase first. Weak hint words can be left out."""
    s = " " + " ".join(re.sub(r"[^a-z0-9 ]+", " ", question.lower()).split()) + " "
    found = []
    for phrase in sorted(owner, key=len, reverse=True):
        if f" {phrase} " in s:
            concept, weak = owner[phrase]
            if include_weak or not weak:
                found.append(concept)
            s = s.replace(f" {phrase} ", " | ")
    return found


per_lang = collections.defaultdict(lambda: [0, 0])
missed = []
for _, r in df[df["route"] == "CLARIFY"].iterrows():
    topic = kv(r["notes"]).get("topic")
    if topic:
        per_lang[r["lang"]][0] += 1
        if topic in topics_in(r["question"]):
            per_lang[r["lang"]][1] += 1
        else:
            missed.append((r["id"], r["question"], topic))
print("   unsupported topic recognised (found / total):", {k: f"{v[1]}/{v[0]}" for k, v in per_lang.items()})
for m in missed:
    print("   missed:", m)
strong_alarms = [r["id"] for _, r in sql.iterrows()
                 if [t for t in topics_in(r["question"], include_weak=False) if not t.startswith("SUPPORTED")]]
weak_only = [r["id"] for _, r in sql.iterrows()
             if r["id"] not in strong_alarms and [t for t in topics_in(r["question"]) if not t.startswith("SUPPORTED")]]
print(f"   SQL questions wrongly flagged as unsupported by a STRONG phrase: {len(strong_alarms)} {strong_alarms[:5] if strong_alarms else ''}")
print(f"   SQL questions that contain only a WEAK hint word (fine, weak words are hints): {len(weak_only)} {weak_only[:5] if weak_only else ''}")

# ------------------------------------------------------------------
# ------------------------------------------------------------------
print("\n7. FROZEN VERSION")
frozen_dir = "data/frozen"
if "--frozen-dir" in sys.argv:
    frozen_dir = sys.argv[sys.argv.index("--frozen-dir") + 1]
import glob
manifests = sorted(glob.glob(os.path.join(frozen_dir, "v*", "manifest.json")), key=lambda p: int(re.search(r"v(\d+)", p).group(1)))
if not manifests:
    print("   Not frozen yet. Freeze after the agreement check and label review: python src/freeze_dataset.py --confirm-reviewed")
else:
    frozen = json.load(open(manifests[-1]))
    print(f"   Latest frozen version: v{frozen['version']} (frozen on {frozen['frozen_on']}, {frozen['questions']} questions)")
    questions_unchanged = sha256(QUESTIONS_PATH) == frozen["questions_sha256"]
    check(f"questions.csv is unchanged since v{frozen['version']} was frozen", questions_unchanged,
          "" if questions_unchanged else "-> if the change is intended, freeze a new version: python src/freeze_dataset.py --confirm-reviewed --version " + str(frozen["version"] + 1))
    check(f"splits.csv is unchanged since v{frozen['version']} was frozen", sha256(SPLITS_PATH) == frozen["splits_sha256"])

print("\n" + ("ALL CHECKS PASSED" if not failures else f"{len(failures)} CHECK(S) FAILED: {failures}"))
sys.exit(1 if failures else 0)
