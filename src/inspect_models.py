"""
inspect_models.py
-----------------
The files in models/ are .joblib files: trained Python objects saved in a binary format. A text editor cannot show them.
This script opens each one with Python and writes a readable summary to docs/models_overview.md (and prints it).
It only READS the models; it changes nothing.

Run from the project root:   python src/inspect_models.py
"""

import glob
import os
import sys

import joblib
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from probability_passthrough import ProbabilityPassThrough  # noqa: E402,F401  (needed so joblib can load the calibrator)

PURPOSE = {
    "router_final": "THE ROUTER USED BY THE PIPELINE. B1, B2 and MiniLM classifiers plus a calibrator, trained on all 612 development questions (Day 21).",
    "deferral_D": "THE DEFERRAL MODEL D (our proposed method). Predicts how likely the router is to be wrong (Day 17). Used by the pipeline.",
    "query_type_B2": "THE STAGE 2 CLASSIFIER USED BY THE PIPELINE. Decides which of the 7 query types an SQL question is (Day 19).",
    "model_B1_word_tfidf_lr": "Day 11 router B1 (word TF-IDF + logistic regression), trained on the train split only. Kept for the experiments.",
    "model_B2_word_char_tfidf_lr": "Day 11 router B2 (word + character TF-IDF + logistic regression), train split only. Kept for the experiments.",
    "model_C_minilm_lr": "Day 12 router C (MiniLM sentence embeddings + logistic regression), train split only. Kept for the experiments.",
    "deferral_lr_confidence": "Day 17 variant of D that sees only the router's confidence. Kept for the ablations.",
    "deferral_lr_no_interaction": "Day 17 variant of D without the interaction features. Kept for the ablations.",
}


def vocabulary_size(pipeline):
    """Number of words / character pieces a TF-IDF step has learned."""
    step = pipeline.steps[0][1]
    parts = [t for _, t in step.transformer_list] if hasattr(step, "transformer_list") else [step]
    return sum(len(p.vocabulary_) for p in parts if hasattr(p, "vocabulary_"))


def describe_pipeline(p, indent="  "):
    lines = []
    try:
        lines.append(f"{indent}steps: " + " -> ".join(name for name, _ in p.steps))
        if vocabulary_size(p):
            lines.append(f"{indent}learned vocabulary: {vocabulary_size(p):,} words / character pieces")
        classifier = p.steps[-1][1]
        lines.append(f"{indent}classes: {list(classifier.classes_)}")
        lines.append(f"{indent}regularisation C: {classifier.C}")
    except Exception as error:                                                    # a summary must never crash
        lines.append(f"{indent}(could not summarise: {error})")
    return lines


def describe(name, obj):
    lines = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "model" and "features" in obj:
                lines.append("- **model** (a standardiser followed by a logistic regression)")
                coefficients = value.named_steps["logisticregression"].coef_[0]
                order = np.argsort(-np.abs(coefficients))[:8]
                lines.append("  - the 8 features with the biggest influence (positive = raises the predicted risk that the router is wrong):")
                lines += [f"    - `{obj['features'][i]}`: {coefficients[i]:+.2f}" for i in order]
            elif hasattr(value, "steps"):
                lines.append(f"- **{key}** (a scikit-learn pipeline)")
                lines += describe_pipeline(value, "  - ")
            elif isinstance(value, dict):
                lines.append(f"- **{key}**: " + ", ".join(f"{k} = {v}" for k, v in value.items()))
            elif key == "features":
                lines.append(f"- **features**: {len(value)} columns the model looks at, for example: {', '.join(value[:6])} ...")
            elif key == "model" and hasattr(value, "named_steps"):
                lines.append("- **model** (a standardiser followed by a logistic regression)")
                if "features" in obj:
                    coefficients = value.named_steps["logisticregression"].coef_[0]
                    order = np.argsort(-np.abs(coefficients))[:8]
                    lines.append("  - the 8 features with the biggest influence (positive = raises the predicted risk that the router is wrong):")
                    lines += [f"    - `{obj['features'][i]}`: {coefficients[i]:+.2f}" for i in order]
            elif hasattr(value, "classes_") and hasattr(value, "C"):
                lines.append(f"- **{key}**: logistic regression, classes {list(value.classes_)}, C = {value.C}")
            elif hasattr(value, "calibrated_classifiers_"):
                lines.append(f"- **{key}**: a probability calibrator (method: {value.method})")
            elif isinstance(value, (str, int, float, bool, list)):
                lines.append(f"- **{key}**: {value}")
            else:
                lines.append(f"- **{key}**: {type(value).__name__}")
    elif hasattr(obj, "steps"):
        lines += describe_pipeline(obj, "- ")
    elif hasattr(obj, "calibrated_classifiers_"):
        lines.append(f"- a probability calibrator, method: {obj.method}, classes: {list(obj.classes_)}")
        lines.append("- it turns a model's raw probabilities into probabilities that match how often the model is really right (Day 13)")
    else:
        lines.append(f"- {type(obj).__name__}")
    return lines


out = ["# What is inside the model files", "",
       "The files in `models/` are `.joblib` files: trained Python objects saved in a binary format, so a text editor cannot show them. "
       "This page was written by `python src/inspect_models.py`, which opens each file with Python and describes it. The script only reads the files.", "",
       "The pipeline (`src/pipeline.py`) uses only the first three. The others were made during the earlier experiments and are kept so those results can be reproduced.", ""]
files = sorted(glob.glob(os.path.join(os.path.dirname(__file__), "..", "models", "*.joblib")))
order = ["router_final", "deferral_D", "query_type_B2"]
files.sort(key=lambda f: (order.index(os.path.basename(f)[:-7]) if os.path.basename(f)[:-7] in order else 99, os.path.basename(f)))
for path in files:
    name = os.path.basename(path)[:-7]
    size = os.path.getsize(path) / 1024
    obj = joblib.load(path)
    out += [f"## `{name}.joblib` ({size:,.0f} KB)", "", PURPOSE.get(name, "Calibrator from Day 13 (sigmoid or isotonic) for one router. Kept for the calibration experiments." if name.startswith("calibrated") else ""), ""]
    out += describe(name, obj) + [""]
text = "\n".join(out)
with open(os.path.join(os.path.dirname(__file__), "..", "docs", "models_overview.md"), "w", encoding="utf-8") as handle:
    handle.write(text + "\n")
print(text)
print("\nSaved docs/models_overview.md")
