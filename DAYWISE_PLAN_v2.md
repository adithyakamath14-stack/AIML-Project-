# DAYWISE PLAN v2 — companion to PROJECT_PLAN_v2.md

**Claude Code: read `PROJECT_PLAN_v2.md` first, then this file. Follow this file one day at a time.**

---

## A. HOW THE PLAN FILES FIT TOGETHER

| File | Purpose | Status |
|---|---|---|
| `project-context.md` | Old forecasting + replenishment + React project | **OBSOLETE. Do not follow.** |
| `PROJECT_PLAN_v2.md` | WHAT we build and WHY: scope, novelty, schema, dataset, models, evaluation, safety | Current |
| `DAYWISE_PLAN_v2.md` (this file) | WHEN and HOW: daily tasks, deliverables, rules for reporting | Current |

Numbering: the old Days 1-3 were spent on the previous plan. **"New Day 1" is the first day of this plan.** Use New Day numbers in all reports.

---

## B. THE PROJECT IN FIVE LINES

1. A kirana shop owner with no SQL knowledge types a question in English or Hinglish.
2. **Stage 1 router** labels it SQL, GENERAL or CLARIFY. A **deferral model** decides when the router is likely wrong and should ask for clarification instead.
3. If SQL, a **Stage 2 classifier** picks one of the query templates, and **slot filling** extracts period, product and top-N.
4. A **template SQL** query runs on a **read-only SQLite** database, and the result is turned into a plain-language answer using templates.
5. Novelty: the deferral model uses a **schema-grounding score** (how well the question matches the database) in addition to classifier confidence. It is compared against ordinary max-probability thresholding.

## C. WHAT IS TRAINED AND ON WHAT (do not get this wrong)

- Models are trained on **labelled questions** (`data/questions.csv`), **not on the SQL data**.
- The database provides the schema, column names, synonyms and product names, used for schema grounding, slot filling and executing queries.
- Models: keyword rules (no training), TF-IDF + Logistic Regression, `all-MiniLM-L6-v2` embeddings (pretrained, not fine-tuned) + Logistic Regression, a deferral Logistic Regression, a Stage 2 query-type classifier. All run on CPU via scikit-learn and sentence-transformers.
- **No forecasting, no replenishment, no stock simulation, no React, no API backend.**
- **Frontend = Streamlit, first started on Day 23 (Week 4).** Do not build any UI before then.

## D. RULES FOR CLAUDE CODE (apply every day)

1. Do **only** the current day's tasks. Do not jump ahead, especially to models before the dataset exists or a UI before Week 4.
2. Beginner-friendly: name exact files, give complete code, explain what and why.
3. Never delete files or modify the original dataset files. Move to `archive/` instead.
4. **The test set is untouched until Day 26.** Development uses the train/validation splits and group-aware cross-validation only. No tuning on test.
5. Never claim improvement without measured results. Report negative or mixed results honestly.
6. Label anything synthetic or simulated as such.
7. If something is ambiguous or a day cannot be finished, **stop and ask** rather than improvising a new direction.
8. Environment: Windows 11, VS Code, Python 3.13, PowerShell.

## E. DAILY REPORT FORMAT (end of each day, append to `docs/progress_log.md`)

```
## New Day N — <date>
Planned: <tasks from this file>
Done: <what was completed>
Files created/changed: <exact paths>
Key numbers: <row counts, metrics, etc.>
Problems / decisions: <anything the user must know or decide>
Deviation from plan: <none, or what and why>
Next: <tomorrow's tasks>
```

---

## WEEK 1 — Data, database, dataset foundation (NO model training, NO frontend)

| Day | Tasks | Deliverables |
|---|---|---|
| **1** | **Audit and tidy.** List everything built in old Days 1-3. Mark each item KEEP / PARK / DISCARD. Move forecasting and feature work to `archive/`. Create `db/`, `data/`, `data/splits/`, `docs/`. Create `docs/progress_log.md`. Delete nothing. | Audit table, new folders |
| **2** | **Finalize cleaning** in `src/clean_data.py`. Send invoices starting with "C" and negative quantities to a returns set (do not drop). Remove price <= 0 and missing descriptions. Keep missing Customer ID rows. Convert InvoiceDate to datetime. Remove exact duplicates and log counts. | `online_retail_cleaned.csv`, `returns.csv`, cleaning log with row counts |
| **3** | **Build database.** `db/build_db.py` creates `kirana.db` with `products`, `sales`, `returns`. Run sanity queries (row counts, date range, top 5 products). | `kirana.db`, `docs/schema.md` |
| **4** | **Define question scope.** Fix the query types (see PROJECT_PLAN_v2 section 5), their slots, and the unsupported list (stock left, profit, supplier). Build the synonym dictionary (English + Hinglish) mapping everyday words to tables/columns. | `docs/query_types.md`, `src/synonyms.json` |
| **5** | **Annotation guidelines + first 100 questions.** Write the one-page labelling rules with edge cases. Create `data/questions.csv` with columns `id, family_id, question, route, query_type, period, product, annotator, notes`. | `docs/annotation_guidelines.md`, `questions.csv` (100 rows) |
| **6** | **Grow to ~300 questions.** Add paraphrases, Hinglish and typo variants, and hard cases (GENERAL with database words, SQL without keywords, vague and unsupported CLARIFY). Synthetic questions generated from templates must be flagged in `notes`. | `questions.csv` (~300 rows) |
| **7** | **Splits and checks.** `src/make_splits.py` splits by `family_id` into train/validation/test. `src/check_dataset.py` verifies zero family overlap and reports class balance and query-type counts. Buffer for unfinished work. Week 1 review. | `data/splits/`, check script, Week 1 review |

**Week 1 done when:** `kirana.db` queries return sensible numbers; ~300 questions with balanced classes; zero family leakage; guidelines and schema docs exist.

---

## WEEK 2 — Full dataset and baselines (dataset first, then models)

| Day | Tasks | Deliverables |
|---|---|---|
| **8** | Install and verify libraries: scikit-learn, sentence-transformers, rapidfuzz, sqlglot, matplotlib, seaborn. Grow dataset to ~500 questions. | Working environment, `questions.csv` (~500) |
| **9** | Finish dataset at 700-900 questions (~35% SQL / 35% GENERAL / 30% CLARIFY). Rerun leakage check and regenerate splits. | `questions.csv` (700-900), updated splits |
| **10** | **Inter-annotator agreement.** A second annotator labels ~100 shared questions independently. Compute Cohen's kappa, resolve disagreements, finalize labels. Freeze dataset v1. | Kappa report in `docs/`, frozen dataset |
| **11** | **Models A and B.** `src/baselines.py`: keyword rules (A) and TF-IDF + Logistic Regression (B). Evaluate on validation only. | Metrics table (macro F1, confusion matrices) |
| **12** | **Model C.** MiniLM embeddings + Logistic Regression on identical splits. Cache embeddings to disk. | Model C results, A/B/C comparison on validation |
| **13** | **Calibration.** Reliability diagrams, ECE, Brier score, log loss. Compare uncalibrated vs `CalibratedClassifierCV` (sigmoid, isotonic) fitted on validation. | Calibration figures and table |
| **14** | **Group-aware 5-fold CV** for A/B/C (mean +/- std). Pick the best classifier for the proposed method. Week 2 review and buffer. | CV results table, Week 2 review |

**Week 2 done when:** dataset frozen with kappa reported; A/B/C evaluated on identical splits; calibration results exist; no test-set use.

---

## WEEK 3 — Novelty (schema-aware deferral), Stage 2, safe SQL

| Day | Tasks | Deliverables |
|---|---|---|
| **15** | **Schema-grounding score.** `src/schema_grounding.py`: match question words to table/column names, synonyms and product names (rapidfuzz). Unit-test on example questions (e.g. "who sold the most" high, "how much sugar is left" low). | Grounding module + tests |
| **16** | **Ambiguity cues + disagreement + confidence features** (vague words, unresolved pronouns, A/B/C disagreement, max prob, margin, entropy). Build the feature table for the deferral model using out-of-fold predictions. | Feature table |
| **17** | **Deferral model.** `src/deferral.py`: Logistic Regression predicting "router is wrong". Implement D-baseline (max-probability threshold) on the same predictions. | Deferral model, D-baseline |
| **18** | **Risk-coverage experiments (development folds only).** Threshold sweeps, risk-coverage curves for D vs D-baseline, AURC, error at 80% and 90% coverage, bootstrap CIs, ablations (grounding only, ambiguity only, disagreement only, all). | Curves, ablation table |
| **19** | **Stage 2 + slot filling.** Query-type classifier for SQL-labelled questions; period parser (rules/date parsing), product fuzzy match, top-N extraction. Evaluate separately. | Stage 2 accuracy, slot accuracy |
| **20** | **Safe SQL.** `src/query_templates.py` (parameterized templates), `src/sql_validator.py` (single statement, SELECT only, allowlisted tables/columns, LIMIT, timeout), read-only connection. Write the injection test table. | Templates, validator, safety test table |
| **21** | **Command-line end-to-end pipeline** (no UI): question -> router + deferral -> Stage 2 -> slots -> SQL -> raw result. Week 3 review and buffer. | `src/pipeline.py`, Week 3 review |

**Week 3 done when:** D vs D-baseline risk-coverage results exist on dev folds; ablations done; Stage 2 and slots evaluated; SQL safety tests all block bad input; CLI pipeline runs.

---

## WEEK 4 — Answers, frontend, final evaluation, report

| Day | Tasks | Deliverables |
|---|---|---|
| **22** | **Answer templates.** Natural-language answers for each query type, clarification messages (including "this data can't answer that"), and canned GENERAL answers. Routing is the focus, not answer quality. | `src/answers.py`, CLI end-to-end with plain-language output |
| **23** | **Streamlit frontend (first UI work).** `src/app.py`: text box, route badge with confidence, query type and slots, result table, plain-language answer, clarification message. | Working Streamlit app |
| **24** | **Demo polish.** Expander showing the SQL that ran and the safety check; side-by-side "ordinary thresholding vs schema-aware" view; prepare a 10-question demo script including failure cases. | Polished demo, demo script |
| **25** | **Freeze.** Freeze code and models. Choose the final deferral threshold using validation/dev data only. | Frozen config in `docs/` |
| **26** | **Final test evaluation (run once).** All models A/B/C/D/D-baseline on the held-out test set: macro F1, incorrect-routing rate, coverage, calibration, risk-coverage with bootstrap CIs, per-subset results (ambiguous, schema-mismatch, keyword-confusing GENERAL, Hinglish), Stage 2 accuracy, SQL execution success (only on correctly routed SQL questions). | Final results tables and figures |
| **27** | **Report.** Figures, tables, honest discussion (including whether the hypothesis held), limitations (UK wholesale dataset, single schema, small partly synthetic dataset, mostly English), references (Yu et al. 2018, Larson et al. 2019, Pedregosa et al. 2011). Update README. | Draft report, README |
| **28** | **Presentation and rehearsal.** Slides, demo rehearsal, buffer for fixes. | Slides, rehearsed demo |

**Week 4 done when:** demo runs end to end; final results are from a single test-set run; report and slides are ready.

---

## F. CUT ORDER IF TIME RUNS SHORT

1. Optional forecast route (not scheduled above)
2. Extra Hinglish variants
3. Ablations beyond the main three
4. Isotonic calibration
5. Side-by-side thresholding view in the demo

**Never cut:** dataset quality, family-based splits, D vs D-baseline comparison, safety tests, single final test run.
