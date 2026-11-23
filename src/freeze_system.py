"""
freeze_system.py  (New Day 25)
------------------------------
Freezes the system before the one test run: records the chosen thresholds and a SHA-256 fingerprint of every file that can change a test result.
src/final_test.py refuses to run if any of these files has changed.

The thresholds come from the OUT-OF-FOLD development risk scores only. The test split is not loaded.

Outputs: docs/frozen_config.json, docs/freeze.md
Run from the project root:   python src/freeze_system.py
"""

import datetime
import hashlib
import json
import os

import pandas as pd

FILES = ["src/pipeline.py", "src/scope_rules.py", "src/query_templates.py", "src/sql_validator.py", "src/slots.py", "src/period_parser.py", "src/product_matcher.py",
         "src/schema_grounding.py", "src/ambiguity_cues.py", "src/keyword_router.py", "src/probability_passthrough.py", "src/answers.py", "src/synonyms.json", "src/final_test.py",
         "models/router_final.joblib", "models/deferral_D.joblib", "models/query_type_B2.joblib", "data/questions.csv", "data/splits/splits.csv", "db/kirana.db"]
THRESHOLDS = {"D_90": 0.51, "baseline_90": 0.43, "D_80": 0.342, "baseline_80": 0.353}
EXPECTED_ANSWERED = {"D_90": 551, "baseline_90": 551, "D_80": 490, "baseline_80": 490}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


risk = pd.read_csv("data/results/deferral_oof_risk.csv", dtype={"id": str})
assert len(risk) == 612 and set(risk.split) <= {"train", "validation"}, "development questions only"
coverage = {}
for name, value in THRESHOLDS.items():
    answered = int((risk["risk_D" if name.startswith("D") else "risk_baseline"] <= value).sum())
    assert answered == EXPECTED_ANSWERED[name], f"{name}: {answered} answered"
    coverage[name] = answered

if os.path.exists("data/results/test_run.json"):
    raise SystemExit("The test has already run, so the freeze cannot be changed.")
config = {"frozen_at": datetime.datetime.now().isoformat(timespec="seconds"), "router": "B2", "deferral": "D", "main_setting": "90% coverage on development questions",
          "thresholds": THRESHOLDS, "development_questions_answered_of_612": coverage, "rules": ["least_sold_direction", "we_do_not_have_that_gate"],
          "embedding_model": "sentence-transformers/all-MiniLM-L6-v2", "files": {path: sha256(path) for path in FILES}}
json.dump(config, open("docs/frozen_config.json", "w", encoding="utf-8"), indent=2)

L = ["# System freeze (New Day 25)", "", f"Frozen on {config['frozen_at']}. Machine-readable copy: `docs/frozen_config.json`.", "",
     "After this point no parser, rule, threshold or model changes until the test has run. `src/final_test.py` checks every fingerprint and refuses to run if one has changed.", "",
     "## Final system", "", "- **Router:** B2 (word and character TF-IDF with logistic regression).", "- **Deferral:** D, the schema-aware logistic regression.",
     "- **Rules:** least-sold direction and the \"we do not have that\" gate (`src/scope_rules.py`, `docs/results_rules.md`).", "",
     "## Thresholds, chosen from development data only", "", "A question is deferred when its risk is above the threshold.", "", "| Setting | Threshold | Development questions answered |", "|---|---:|---:|"]
names = {"D_90": "**D, 90% (main setting)**", "baseline_90": "Ordinary thresholding, 90%", "D_80": "D, 80%", "baseline_80": "Ordinary thresholding, 80%"}
L += [f"| {names[k]} | {THRESHOLDS[k]} | {coverage[k]} of 612 ({100 * coverage[k] / 612:.1f}%) |" for k in THRESHOLDS]
L += ["", "**Why 90%:** a shop assistant that asks about more than 1 question in 10 quickly becomes annoying. This reason was written down before the test split was loaded.", "",
      "## Frozen files", "", "| File | SHA-256 (first 16 characters) |", "|---|---|"]
L += [f"| `{path}` | `{digest[:16]}` |" for path, digest in config["files"].items()]
open("docs/freeze.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print(f"Frozen {len(FILES)} files. Thresholds: {THRESHOLDS}. Answered on development data: {coverage}")
