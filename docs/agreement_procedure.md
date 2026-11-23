# Inter-annotator agreement: how to run it (New Day 10)

**Why:** every label so far was written by one annotator, an AI assistant. We need to show that a second person, working only from the written rules, labels the same way. The measure is Cohen's kappa (see `docs/kappa_report.md` once it exists).

**Status:** everything below is ready except steps 2 and 3, which need a **real person**. No kappa number exists yet, and the dataset is **not frozen**.

## Who should do what
| Role | Who | Task |
|---|---|---|
| Second annotator | A teammate who did **not** write or review the questions | Labels the blind sheet (about 40 to 60 minutes). Should read English; ideally also Hinglish. |
| Kannada reader | A teammate who reads Kannada | Labels the Kannada rows. If the second annotator does not read Kannada, they mark those rows `CANNOT_READ`, and the Kannada reader labels a copy of the sheet (see step 2). |
| Resolver | Two people (the second annotator and one reviewer of annotator 1's labels) | Meet and settle the disagreements in step 5. |

## Steps
1. **Done.** `python src/make_annotation_sheet.py` built `data/annotation/second_annotator_sheet.xlsx`: 100 questions (one per family, shuffled, codes A001 to A100, no labels, drop-down answers, a READ ME tab). It also wrote `data/annotation/private/agreement_key.csv`. **Never send the `private` folder or any other project file to the annotator**, and never rebuild the sheet after it was sent.
2. **Send only `second_annotator_sheet.xlsx`.** Ask them to follow the READ ME tab, not to open anything else, and not to discuss rows with anyone until they finish. For a second reader (Kannada), send an untouched copy of the same file.
3. **Get the file back** and save it as `data/annotation/second_annotator_filled.xlsx` (same columns, same codes). If two people filled two copies, merge them into one sheet first (keep each question's answer from whoever could read it).
4. **Compute agreement:** `python src/compute_kappa.py --sheet data/annotation/second_annotator_filled.xlsx --annotator "teammate"`. It refuses a sheet with blank or invalid answers and tells you which rows to fix. It writes `docs/kappa_report.md` and `data/annotation/disagreements.csv`.
5. **Resolve the disagreements** (about 1 hour). Open `disagreements.csv` and, for each row, agree the label by the **written rule** in `docs/annotation_guidelines.md`, not by who is senior. Fill `final_route`, `final_query_type` and `decision_and_reason`. If the rule was unclear, rewrite it in the guidelines and check the other questions it affects.
6. **Apply the final labels** to `data/questions.csv` (set `annotator` to `resolved` on those rows). Run `python src/check_dataset.py`.
7. **Freeze v1:** `python src/freeze_dataset.py --confirm-reviewed`. It refuses unless a real kappa report exists and the checker passes. After that, any edit to `questions.csv` or `splits.csv` makes the checker fail until a new version is frozen.

## What the numbers will and will not tell you
- It measures whether **two people can follow the rules**, on about 100 questions. It does not measure whether the labels are right in some absolute sense.
- The sample over-represents Hinglish and Kannada and hard cases, and has no typo questions, so the overall kappa describes this mix. The report states these limits.
- Roughly 665 questions are **not** in the sample and remain unreviewed by a human. Suggested priority for the team: (1) every Kannada and Hinglish row, for wording (233 rows, filter `lang=kannada` and `lang=hinglish` in `notes`); (2) the hard cases (`hard=` in `notes`); (3) a skim of the rest.
- If kappa is low, that is a **useful** result: it points at unclear rules. Do not hide it; fix the rules, relabel, and report both the first and the final agreement.
