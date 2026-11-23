"""
final_test.py  (New Day 26)
---------------------------
THE ONE AND ONLY RUN ON THE HELD-OUT TEST SPLIT.

    python src/final_test.py                 the real run (153 test questions); refuses to run twice
    python src/final_test.py --dry-run DIR   the same code on 30 VALIDATION questions, to find coding bugs without touching the test split

Before it loads any test question, the real run checks that every frozen file still has the hash recorded in docs/frozen_config.json.
It only saves predictions. The measures are computed from those saved files by src/final_report.py, so a reporting bug never needs a second test run.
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

sys.path.insert(0, os.path.dirname(__file__))
from keyword_router import keyword_router  # noqa: E402
import pipeline as pl  # noqa: E402
from product_matcher import ProductMatcher  # noqa: E402

warnings.filterwarnings("ignore")
FROZEN = "docs/frozen_config.json"
LOCK = "data/results/test_run.json"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def judge(row, r):
    if r.outcome in ("deferred", "needs_product", "needs_period"):
        return "asked"
    if r.outcome == "clarify":
        return "correct" if row.route == "CLARIFY" else "asked"
    if r.outcome == "general":
        return "correct" if row.route == "GENERAL" else "wrong_canned"
    if r.outcome == "sql_answered":
        if row.route != "SQL":
            return "ran_sql_wrongly"
        same = r.query_type == row.query_type and (r.slots.period or "") == row.period and (r.slots.product or "") == row.product
        return "correct" if same else "wrong_query"
    return "error"


def note(notes, key):
    for part in notes.split(";"):
        if part.startswith(key + "="):
            return part.split("=", 1)[1]
    return ""


parser = argparse.ArgumentParser()
parser.add_argument("--dry-run", metavar="DIR", default=None)
args = parser.parse_args()

config = json.load(open(FROZEN, encoding="utf-8"))
changed = [path for path, digest in config["files"].items() if sha256(path) != digest]
if changed:
    raise SystemExit("A frozen file has changed, so the test will not run: " + ", ".join(changed))
if not args.dry_run and os.path.exists(LOCK):
    raise SystemExit("The test split has already been run. It runs only once.")

questions = pd.read_csv("data/questions.csv", dtype=str, keep_default_na=False)
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
data = questions.merge(splits[["id", "split"]], on="id")
if args.dry_run:
    data = data[data.split == "validation"].head(30).reset_index(drop=True)
    assert set(data.split) == {"validation"}
    out_dir = args.dry_run
else:
    data = data[data.split == "test"].reset_index(drop=True)
    assert len(data) == 153 and set(data.split) == {"test"}
    out_dir = "data/results"
os.makedirs(out_dir, exist_ok=True)
prefix = "dry_run" if args.dry_run else "test"

_original = pl.qt.run_query_type
_cache = {}


def cached_run(query_type, slots, **kwargs):
    key = (query_type, slots.period, slots.product, slots.top_n, slots.metric, slots.granularity, slots.product_status)
    if key not in _cache:
        try:
            _cache[key] = ("ok", _original(query_type, slots, **kwargs))
        except Exception as error:                                               # MissingSlot and the rest: same outcome every time
            _cache[key] = ("raise", error)
    kind, value = _cache[key]
    if kind == "raise":
        raise value
    return value


pl.qt.run_query_type = cached_run
t = config["thresholds"]
SETTINGS = [("No deferral", "none", None, False),
            ("Ordinary thresholding, 90%", "baseline", t["baseline_90"], False), ("D, 90%", "D", t["D_90"], False),
            ("Ordinary thresholding, 80%", "baseline", t["baseline_80"], False), ("D, 80%", "D", t["D_80"], False),
            ("Ordinary thresholding, 90%, with rules", "baseline", t["baseline_90"], True), ("D, 90%, with rules (final system)", "D", t["D_90"], True)]
models = pl.Pipeline("none", rules=False)
runners = {name: pl.Pipeline(mode, threshold, rules=rules) for name, mode, threshold, rules in SETTINGS}
router = models._load_router()
matcher = ProductMatcher()
for runner in runners.values():
    runner._router, runner._deferral_model, runner._matcher = models._router, models._deferral_model, matcher

rows, long_rows = [], []
for row in data.itertuples():
    stage1 = models.stage1(row.question)
    p_b1 = router["B1"].predict_proba([row.question])[0]
    p_b2 = router["B2"].predict_proba([row.question])[0]
    p_c = router["C"].predict_proba(models._embed(row.question))[0]
    p_cal = router["B2_sigmoid_calibrator"].predict_proba(p_b2[None, :])[0]
    assert stage1.route == pl.CLASSES[int(p_b2.argmax())] and np.isclose(stage1.risk["baseline"], 1 - p_cal[int(p_b2.argmax())])
    types = models.type_probabilities(row.question)
    record = {"id": row.id, "family_id": row.family_id, "question": row.question, "route": row.route, "query_type": row.query_type, "gold_period": row.period, "gold_product": row.product,
              "lang": note(row.notes, "lang"), "sub": note(row.notes, "sub"), "hard": note(row.notes, "hard"), "pred_A": keyword_router(row.question),
              "pred_B1": pl.CLASSES[int(p_b1.argmax())], "pred_B2": stage1.route, "pred_C": pl.CLASSES[int(p_c.argmax())],
              "risk_D": stage1.risk["D"], "risk_baseline": stage1.risk["baseline"], "risk_baseline_raw": 1 - float(p_b2.max())}
    for j, name in enumerate(pl.CLASSES):
        record[f"p_B2_{name}"], record[f"p_cal_{name}"] = float(p_b2[j]), float(p_cal[j])
    for name, _, _, _ in SETTINGS:
        r = runners[name].run(row.question, stage1=stage1, type_probabilities=types)
        long_rows.append({"setting": name, "id": row.id, "family_id": row.family_id, "lang": record["lang"], "gold_route": row.route, "route": r.route, "risk": r.risk, "outcome": r.outcome,
                          "query_type": r.query_type, "period": r.slots.period if r.slots else None, "product": r.slots.product if r.slots else None, "label": judge(row, r)})
    if row.route == "SQL":                                                        # Stage 2 and slots on every gold-SQL question, whatever the router chose
        slots = pl.extract_slots(row.question, matcher)
        chosen = pl.choose_query_type(types, slots.product_status)
        record.update({"s2_type": chosen, "s2_type_rules": pl.scope_rules.apply_direction(row.question, chosen), "slot_period": slots.period or "", "slot_product": slots.product or "",
                       "period_status": slots.period_status, "product_status": slots.product_status})
    rows.append(record)

predictions, results = pd.DataFrame(rows), pd.DataFrame(long_rows)
predictions.to_csv(os.path.join(out_dir, f"{prefix}_predictions.csv"), index=False)
results.to_csv(os.path.join(out_dir, f"{prefix}_pipeline_results.csv"), index=False)
if not args.dry_run:
    json.dump({"ran_at": datetime.datetime.now().isoformat(timespec="seconds"), "questions": len(predictions), "frozen_config_sha256": sha256(FROZEN),
               "predictions_sha256": sha256("data/results/test_predictions.csv"), "pipeline_results_sha256": sha256("data/results/test_pipeline_results.csv")},
              open(LOCK, "w", encoding="utf-8"), indent=2)
print(f"Saved {len(predictions)} questions to {out_dir} ({prefix}). Measures are computed by src/final_report.py.")
