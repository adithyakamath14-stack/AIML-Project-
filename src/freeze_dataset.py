"""
freeze_dataset.py
-----------------
Freezes the question dataset (questions + splits) as a numbered version, e.g. v1.
After freezing, nobody edits data/questions.csv or data/splits/splits.csv without making a new version.
src/check_dataset.py then FAILS if the files differ from the frozen copy, so an accidental change is caught.

Freeze ONLY after:
  1. the second annotator labelled the sample and src/compute_kappa.py produced docs/kappa_report.md,
  2. the disagreements were discussed and the final labels were written into data/questions.csv,
  3. python src/check_dataset.py passes.
This script checks 1 and 3 itself. It cannot check 2, so it asks you to confirm.

Run from the project root:
    python src/freeze_dataset.py --confirm-reviewed
New version later:
    python src/freeze_dataset.py --confirm-reviewed --version 2
"""

import argparse
import datetime
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys

import pandas as pd

parser = argparse.ArgumentParser()
parser.add_argument("--version", type=int, default=1)
parser.add_argument("--confirm-reviewed", action="store_true",
                    help="I confirm that every disagreement was resolved and the final labels are in data/questions.csv")
parser.add_argument("--out-dir", default="data/frozen")
parser.add_argument("--report", default="docs/kappa_report.md", help="the agreement report made by compute_kappa.py")
parser.add_argument("--questions", default="data/questions.csv")
parser.add_argument("--splits", default="data/splits/splits.csv")
args = parser.parse_args()


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


target = os.path.join(args.out_dir, f"v{args.version}")
if os.path.exists(target):
    sys.exit(f"{target} already exists. A frozen version is never overwritten. Use --version {args.version + 1} for a new one.")
if not os.path.exists(args.report):
    sys.exit(f"Not frozen: {args.report} does not exist. Run the agreement check with a real second annotator first "
             "(src/make_annotation_sheet.py, then src/compute_kappa.py).")
if "SIMULATED" in open(args.report, encoding="utf-8").read():
    sys.exit("Not frozen: the agreement report was made from a SIMULATED sheet.")
if not args.confirm_reviewed:
    sys.exit("Not frozen: add --confirm-reviewed once the disagreements are resolved and the final labels are in questions.csv.")

check = subprocess.run([sys.executable, "src/check_dataset.py"], capture_output=True, text=True)
if check.returncode != 0:
    sys.exit("Not frozen: src/check_dataset.py fails. Fix that first.\n" + check.stdout[-1500:])

df = pd.read_csv(args.questions, dtype=str, keep_default_na=False)
splits = pd.read_csv(args.splits, dtype=str)
manifest = {
    "version": args.version,
    "frozen_on": datetime.date.today().isoformat(),
    "questions": len(df),
    "families": int(df["family_id"].nunique()),
    "routes": {k: int(v) for k, v in df["route"].value_counts().items()},
    "split_rows": {k: int(v) for k, v in splits["split"].value_counts().items()},
    "questions_sha256": sha256(args.questions),
    "splits_sha256": sha256(args.splits),
    "agreement_report_sha256": sha256(args.report),
    "rule": "Do not edit questions.csv or splits.csv for this version. To change them, freeze a new version.",
}
os.makedirs(target)
for source, name in ((args.questions, "questions.csv"), (args.splits, "splits.csv"), (args.report, "kappa_report.md")):
    shutil.copy(source, os.path.join(target, name))
    os.chmod(os.path.join(target, name), stat.S_IREAD)             # read-only copy
json.dump(manifest, open(os.path.join(target, "manifest.json"), "w"), indent=2)
print(f"Frozen dataset v{args.version} in {target}/")
print(json.dumps(manifest, indent=2))
