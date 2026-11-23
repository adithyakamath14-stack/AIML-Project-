"""
verify_environment.py
---------------------
Checks that every library in requirements.txt is installed AND does one real job.
Run it on a new machine (or after installing) to make sure the project will work:

    python src/verify_environment.py

The first run downloads the embedding model all-MiniLM-L6-v2 (about 90 MB) from Hugging Face.
No project data is sent anywhere; only the public model files are downloaded.
Exits with an error code if anything fails.
"""

import os
import sys
import time
import warnings

warnings.filterwarnings("ignore")
failures = []


def step(name, function):
    try:
        print(f"  [PASS] {name}: {function()}")
    except Exception as error:              # report any failure, then carry on with the rest
        failures.append(name)
        print(f"  [FAIL] {name}: {type(error).__name__}: {error}")


def versions():
    import matplotlib, numpy, pandas, rapidfuzz, seaborn, sentence_transformers, sklearn, sqlglot, torch
    return ", ".join(f"{m.__name__} {m.__version__}" for m in
                     (pandas, numpy, sklearn, matplotlib, seaborn, rapidfuzz, sqlglot, torch, sentence_transformers))


def scikit_learn():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    X = TfidfVectorizer().fit_transform(["top products", "total revenue", "top items", "revenue last month"])
    return f"TF-IDF + LogisticRegression trained, accuracy {LogisticRegression().fit(X, [0, 1, 0, 1]).score(X, [0, 1, 0, 1]):.1f}"


def rapidfuzz_check():
    from rapidfuzz import fuzz, process, utils
    names = ["WHITE HANGING HEART T-LIGHT HOLDER", "JUMBO BAG RED RETROSPOT", "REGENCY CAKESTAND 3 TIER"]
    # default_process lowercases both sides. Without it, rapidfuzz compares upper and lower case literally.
    best = process.extractOne("jumbo bag red retrospt", names, scorer=fuzz.ratio, processor=utils.default_process)
    assert best[0] == "JUMBO BAG RED RETROSPOT"
    return f"'jumbo bag red retrospt' -> {best[0]} (score {best[1]:.0f})"


def sqlglot_check():
    import sqlglot
    from sqlglot import exp
    select = sqlglot.parse_one("SELECT stock_code FROM sales LIMIT 5", read="sqlite")
    drop = sqlglot.parse_one("DROP TABLE sales", read="sqlite")
    assert isinstance(select, exp.Select) and not isinstance(drop, exp.Select)
    return f"SELECT recognised, DROP recognised as {type(drop).__name__}; 'a; b' parses as {len(sqlglot.parse('SELECT 1; DROP TABLE sales', read='sqlite'))} statements"


def plots():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import seaborn as sns
    fig, ax = plt.subplots(figsize=(3, 2))
    sns.barplot(x=["a", "b"], y=[1, 2], ax=ax)
    fig.savefig("verify_chart.png")
    plt.close(fig)
    size = os.path.getsize("verify_chart.png")
    os.remove("verify_chart.png")
    return f"chart written ({size} bytes)"


def embedding_model():
    from sentence_transformers import SentenceTransformer
    start = time.time()
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu")
    vectors = model.encode(["What are my top 5 selling products last month?"], normalize_embeddings=True)
    return f"all-MiniLM-L6-v2 loaded and encoded a question in {time.time() - start:.0f} s, vector size {vectors.shape[1]}"


def database():
    import sqlite3
    db = sqlite3.connect("file:db/kirana.db?mode=ro", uri=True)
    return f"kirana.db opens read-only, {db.execute('SELECT COUNT(*) FROM sales').fetchone()[0]:,} sales rows"


print("Environment check")
step("versions", versions)
step("scikit-learn", scikit_learn)
step("rapidfuzz", rapidfuzz_check)
step("sqlglot", sqlglot_check)
step("matplotlib + seaborn", plots)
step("sentence-transformers", embedding_model)
step("database", database)
print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILED: {failures}"))
sys.exit(1 if failures else 0)
