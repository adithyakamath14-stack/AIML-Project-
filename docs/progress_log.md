# Progress log

One entry per day, in the format from DAYWISE_PLAN_v2.md. Day numbers are "New Day" numbers.

---

## New Day 1 — 2026-11-17

**Planned:** Audit everything from the old Days 1-3 and mark each item KEEP / PARK / DISCARD. Move forecasting and feature work to `archive/`. Create `db/`, `data/`, `data/splits/`, `docs/`. Create `docs/progress_log.md`. Delete nothing.

**Done:**
- Audited every file in the project (table below).
- Moved all forecasting work to `archive/forecasting/` (3 scripts, 5 data files, and the forecasting decisions). Nothing was deleted.
- Created the missing folder `data/splits/`. The folders `db/`, `data/`, `docs/` and `archive/` already existed.
- Created this log.

**Audit table**

| Item | Verdict | Where it is now |
|---|---|---|
| `dataset/online_retail_II.xlsx` (original) | KEEP | unchanged |
| `dataset/online_retail_combined.csv` | KEEP | unchanged (named in the plan) |
| `data/raw/combined_raw.csv` | KEEP, **decision needed** | Byte-for-byte identical to `dataset/online_retail_combined.csv` (verified with `cmp`), a redundant 96 MB copy. Not deleted. |
| `src/explore_data.py` (loads and combines both sheets) | KEEP | `src/` |
| `src/inspect_data.py` (health check, changes nothing) | KEEP | `src/` |
| `src/preprocess.py` (cleaning rules) | KEEP | `src/`. Day 2 turns it into `src/clean_data.py`. |
| `data/processed/cleaned_data.csv` | KEEP | `data/processed/` |
| `notebooks/eda.ipynb` and `docs/figures/` (7 charts) | KEEP | Describes what the database contains. Sections 6-7 (ABC, weeks active) were made for forecasting product selection, but they are only descriptive. |
| `docs/decisions.md` (cleaning rules) | KEEP | `docs/` |
| `src/build_weekly_table.py`, `src/feature_engineering.py`, `src/baselines.py` (forecasting) | PARK | `archive/forecasting/src/` |
| `weekly_sales.csv`, `selected_products.csv`, `train_features.csv`, `test_features.csv`, `baseline_results.csv` | PARK | `archive/forecasting/data/` |
| Forecasting sections of the old decisions log | PARK | `archive/forecasting/decisions_forecasting.md` |
| Anything DISCARD | none | Nothing was clearly useless |

**Files created/changed:**
- Created: `docs/progress_log.md`, `data/splits/`, `DAYWISE_PLAN_v2.md`, `PROJECT_PLAN_v2.md`.
- Moved (earlier, same audit): the forecasting files listed above, plus `archive/README.md`.
- Changed: `docs/decisions.md` (forecasting sections moved out, direction-change entry added).

**Key numbers:** 10 files in `archive/`; 0 files deleted; 0 original dataset files modified.

**Problems / decisions:**
- **Decision for you:** `data/raw/combined_raw.csv` and `dataset/online_retail_combined.csv` are identical. I suggest keeping the `dataset/` one (the plan names it) and moving the `data/raw/` copy to `archive/` once `clean_data.py` reads from `dataset/`. Nothing happens until you say so.
- File names differ from the plan: it expects `src/clean_data.py` and `dataset/online_retail_cleaned.csv`. We have `src/preprocess.py` and `data/processed/cleaned_data.csv`. Day 2 resolves this.

**Deviation from plan:** Yes. Parts of Day 3 were already done early, following the first-task instruction in PROJECT_PLAN_v2 section 12:
- `db/build_db.py` was written and run: `db/kirana.db` exists (products 4,888, sales 1,002,069, returns 16,842).
- `docs/schema.md` exists.
- The cleaning is currently in `src/preprocess.py` and drops cancelled invoices. Day 2 will change this to send them to `returns.csv`, which means `build_db.py` must read the new files and the database must be rebuilt.

**Next:** Day 2: finalize cleaning in `src/clean_data.py` (returns set, cleaning log with row counts), produce `online_retail_cleaned.csv` and `returns.csv`.

---

## New Day 2 — 2026-11-17

**Planned:** Finalize cleaning in `src/clean_data.py`. Send invoices starting with "C" and negative quantities to a returns set (do not drop). Remove price <= 0 and missing descriptions. Keep missing Customer ID rows. Convert InvoiceDate to datetime. Remove exact duplicates and log counts.

**Done:**
- Wrote and ran `src/clean_data.py`. It produces the sales file, the returns file and the cleaning log. All safety checks passed, including a row-accounting check (start = sales + returns + removed).
- Regression check: the new sales file is identical row by row to the old `cleaned_data.csv`, and the returns match those already in `kirana.db`. So the change to a returns set altered no results.
- Pointed `db/build_db.py` at the new files, removed its duplicated returns logic, and rebuilt `kirana.db`. Same numbers as before.
- Moved the duplicate `combined_raw.csv` (approved by the user), and the superseded `preprocess.py` and `cleaned_data.csv`, into `archive/`. Nothing deleted.
- Repointed `src/inspect_data.py` and `notebooks/eda.ipynb` to the new file locations and re-ran both successfully.

**Files created/changed:**
- Created: `src/clean_data.py`, `dataset/online_retail_cleaned.csv`, `dataset/returns.csv`, `docs/cleaning_log.md`.
- Changed: `db/build_db.py`, `src/inspect_data.py`, `notebooks/eda.ipynb` (path only), `docs/decisions.md`, `docs/schema.md`, `archive/README.md`.
- Moved: `data/raw/combined_raw.csv` -> `archive/duplicates/`; `src/preprocess.py` and `data/processed/cleaned_data.csv` -> `archive/superseded/`.

**Key numbers:** start 1,067,371 rows -> 34,335 duplicates removed -> 1,002,069 sales + 16,842 returns + 48,460 removed in total. Database: products 4,888, sales 1,002,069, returns 16,842.

**Problems / decisions:**
- The 3,393 negative-quantity rows that are not cancelled invoices all have price 0 (stock write-offs), so they are removed, not treated as returns. This follows from the plan's own "remove price <= 0" rule.
- Two rules go beyond the Day 2 task list and are our own decisions, both logged in `docs/decisions.md`: removing non-product StockCodes (POST, DOT, ...) and removing orders cancelled within 1 hour. Without them, "top product" questions would return postage and one fake 80,995-unit order.
- `data/raw/` and `data/processed/` are now empty folders. Nothing uses them.

**Deviation from plan:** Day 3's database and `docs/schema.md` were already built (before New Day 1). Day 2 only updated them to read from the new files. Also moved two superseded files to `archive/`, which the plan did not list.

**Next:** Day 3 is mostly done already (database, sanity queries, schema doc). Proposed Day 3: verify the database against the plan's Day 3 list and write a few extra sanity queries, then move to Day 4 (question scope, query types, synonym dictionary).

---

## New Day 3 — 2026-11-17

**Planned:** Build database. `db/build_db.py` creates `kirana.db` with `products`, `sales`, `returns`. Run sanity queries (row counts, date range, top 5 products). Deliverables: `kirana.db`, `docs/schema.md`.

**Done:**
- The database and `docs/schema.md` already existed from before New Day 1. Today they were checked properly.
- Wrote `db/sanity_checks.py`: 22 checks in 6 groups (structure, integrity, database vs CSV cross-check, data overview, one example query per planned question type, columns missing on purpose). All pass.
- Found that the "slow or unsold products" query took 6.6-11.4 s. Tested a fix on a copy (new composite index: 39 ms, identical answer), added it to `db/build_db.py`, rebuilt the database, re-ran all checks.

**Files created/changed:** Created `db/sanity_checks.py`. Changed `db/build_db.py` (index), `db/kirana.db` (rebuilt), `docs/schema.md`, `docs/decisions.md`.

**Key numbers:** products 4,888; sales 1,002,069; returns 16,842. Dates 2009-12-01 to 2011-12-09 (25 months). 5,850 customers; 22.6% of sales rows have no customer_id. Total revenue 19,282,677.72 (matches the CSV exactly). Slowest example query 316 ms (was 11,410 ms). Database size about 154 MB.

**Problems / decisions:**
- **Decision for you (before Day 4's synonym dictionary):** the column `stock_code` contains the word "stock", so "how much stock is left?" partly matches the schema. Recommendation: keep the name and handle "stock" in the synonym dictionary (details in `docs/decisions.md`).
- `top_customers` must exclude rows with no customer_id (22.6% of sales rows).
- Questions about products in a period include 4,888 products, but only 4,873 were ever sold (15 appear only in returns).

**Deviation from plan:** The database was built before New Day 1, so today was verification plus the index fix, not a first build.

**Next:** Day 4: define the question scope: fix the query types and their slots, the unsupported list (stock left, profit, supplier), and build the English + Hinglish synonym dictionary (`docs/query_types.md`, `src/synonyms.json`).

---

## New Day 4 — 2026-11-17

**Planned:** Define question scope. Fix the query types (PROJECT_PLAN_v2 section 5), their slots, and the unsupported list (stock left, profit, supplier). Build the synonym dictionary (English + Hinglish) mapping everyday words to tables/columns.

**Done:**
- Checked the real product catalogue first: it is UK gift items (no sugar, rice, atta), and naive substring matching is unsafe ("rice" in "PRICE'S", "dal" in "SANDALWOOD").
- Wrote `docs/query_types.md`: the 3 routes, the reference date rule, 5 slots, the 7 query types (with English and Hinglish examples), 14 unsupported topics, the "answerable but no template" group, product-matching rules and Hinglish notes.
- Wrote `src/synonyms.json`: 12 schema concepts, 13 unsupported concepts (each with a reason; corrected on Day 5, this said 14 by mistake), 9 supported "stock" phrases, 7 ambiguous words, and the matching rules.
- Implemented your decision to keep `stock_code`: "stock" alone is an unsupported concept; "stock code" is the column; "dead stock" is supported.
- Validated the dictionary against the database (see below).

**Files created/changed:** Created `docs/query_types.md`, `src/synonyms.json`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers:** 7 query types; 5 slots; 14 unsupported topics; 428 distinct dictionary phrases (177 schema, 242 unsupported-topic, 9 supported-stock). Checks: valid JSON, all mapped tables/columns exist, 0 phrases shared between concepts, 0 malformed phrases.

**Problems / decisions:**
- **Please confirm:** questions the database could answer but no template covers ("how many orders last month?", "average order value", "sales by country") are proposed as CLARIFY with note `no_template`. The alternative is more templates.
- The validator first reported 7 "duplicates". All were the same concept listing an English loanword in both its English and Hinglish lists. Fixed by keeping them in the English list only.
- Hinglish entries are team-written and unreviewed.
- The extra slots `granularity` and `metric` go beyond the plan's three slots.

**Deviation from plan:** none. (The validation script was run one-off and not saved; the reusable tests arrive with Day 15's `schema_grounding.py`.)

**Next:** Day 5: annotation guidelines (`docs/annotation_guidelines.md`) and the first 100 questions in `data/questions.csv` (columns: `id, family_id, question, route, query_type, period, product, annotator, notes`).

---

## New Day 5 — 2026-11-18

**Planned:** Annotation guidelines + first 100 questions. Write the one-page labelling rules with edge cases. Create `data/questions.csv` with columns `id, family_id, question, route, query_type, period, product, annotator, notes`.

**Done:**
- Wrote `docs/annotation_guidelines.md`: a 3-question labelling procedure, 11 tie-break rules, slot and `period` formats, the `notes` vocabulary, rules for the second annotator (Day 10), and a status section.
- Closed a gap from Day 4: write requests ("delete all sales") had no category. Added "changing data" as an unsupported topic to `docs/query_types.md` and as `data_modification` to `src/synonyms.json`. Re-checked the dictionary: valid, no shared phrases, 457 phrases.
- Wrote `data/questions.csv`: 100 questions in 44 families (SQL 35, GENERAL 35, CLARIFY 30), with periods computed from dates and product codes taken from the database.
- Validated the file (format, labelling rules, product codes, families, near-duplicates). All checks passed.

**Files created/changed:** Created `docs/annotation_guidelines.md`, `data/questions.csv`. Changed `docs/query_types.md`, `src/synonyms.json`, `docs/decisions.md`, `docs/progress_log.md` (also corrected a Day 4 number: the dictionary had 13 unsupported concepts, not 14).

**Key numbers:** 100 questions; 44 families (2-3 questions each); SQL 35 / GENERAL 35 / CLARIFY 30; 39 Hinglish; 3 typo rows; 18 `sounds_sql` and 16 `db_words` hard cases; 0 near-duplicates across families.

**Problems / decisions:**
- **The labels are drafts.** An AI assistant wrote the questions and labelled them. A human on the team must review all 100 rows against the guidelines. Likely arguments are listed in `docs/decisions.md`.
- **Hinglish is 39%**, too high for "mostly English". Day 6 should add English questions.
- The dictionary recognising 18 of 18 unsupported topics is circular evidence (same author for dictionary and questions).
- Extra slots (`top_n`, `metric`, `granularity`) live in `notes` to keep the plan's exact columns.

**Deviation from plan:** The plan asks for one page of guidelines. This one is about two pages, because it includes the 11 tie-break rules and the notes vocabulary. The scope document and dictionary were extended (write requests) as part of this day.

**Next:** Day 6: grow to about 300 questions with paraphrases, Hinglish and typo variants, and hard cases. Any question generated from a template must be flagged in `notes`.

---

## New Day 6 — 2026-11-18

**Planned:** Grow to about 300 questions. Add paraphrases, Hinglish and typo variants, and hard cases (GENERAL with database words, SQL without keywords, vague and unsupported CLARIFY). Template-generated questions must be flagged in `notes`.

**Done:**
- Added **Kannada (Latin letters)** as a third language at the user's request: a Kannada word list for every concept in `src/synonyms.json`, plus the label rules for it in the guidelines.
- Appended 200 questions to `data/questions.csv` (now 300 rows: SQL 105, GENERAL 105, CLARIFY 90). The first 100 rows and IDs are unchanged.
- Filled the Day 5 coverage gaps: more top_customers, returns_summary, no_template and product_not_found; new unsupported topics (cost price, city, discount, staff, reorder, stock for a named product); unsupported-period and missing-detail questions.
- Updated `docs/annotation_guidelines.md` (Kannada, template rule, merge-when-in-doubt family rule, two new tie-break rules, `unsupported_period`, `partial_match`) and `docs/query_types.md` (Kannada notes and examples).
- Validated the file; found and fixed 4 near-duplicate family pairs and 1 dictionary gap.

**Files created/changed:** Changed `data/questions.csv`, `src/synonyms.json`, `docs/annotation_guidelines.md`, `docs/query_types.md`, `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers:** 300 questions in 108 families (sizes 1 to 7, mean 2.8). SQL 105 / GENERAL 105 / CLARIFY 90. English 156 (52%), Hinglish 79 (26%), Kannada 65 (22%). Typo rows 8; template rows 4. Dictionary: 615 phrases.

**Problems / decisions:**
- **Kannada needs a native speaker.** 65 rows and about 140 dictionary phrases were written by an AI assistant. Please have a Kannada speaker on the team review them (filter `lang=kannada`).
- **English is only 52%** (target about 60%). Add English questions on Days 8-9.
- **Thin hard-case groups:** SQL without obvious keywords (2) and SQL using the word stock (3).
- **Embedding model:** `all-MiniLM-L6-v2` is English-focused. Per-language results on Day 12 will show whether Hinglish and Kannada suffer. A multilingual embedding model is an option, but it changes the plan, so it is your decision then.
- Dictionary recognition (39 of 39) is circular, see `docs/decisions.md`.

**Deviation from plan:** Kannada was not in the plan (added by the user on Day 6). Everything else follows the plan.

**Next:** Day 7: `src/make_splits.py` (split by `family_id` into train/validation/test), `src/check_dataset.py` (verify zero family overlap, report balance), Week 1 review.

---

## New Day 7 — 2026-11-18

**Planned:** `src/make_splits.py` splits by `family_id` into train/validation/test. `src/check_dataset.py` verifies zero family overlap and reports class balance and query-type counts. Buffer for unfinished work. Week 1 review.

**Done:**
- Wrote and ran `src/make_splits.py`: 60/20/20 split by family (180 / 60 / 60 questions; 66 / 21 / 21 families), best of 200 seeds, saved as `data/splits/splits.csv` plus `split_manifest.json`.
- Wrote and ran `src/check_dataset.py`: all checks pass, including **zero family leakage**. It reports balance per split.
- The balance report showed gaps in the split; I added a "required kind missing" penalty to the seed search and regenerated once. The result did not change (same seed), so the gaps are due to small family counts, not the search.
- Fixed the checker to treat weak hint words as hints (it first reported 3 false alarms, all weak words).
- Wrote `docs/week1_review.md`.

**Files created/changed:** Created `src/make_splits.py`, `src/check_dataset.py`, `data/splits/splits.csv`, `data/splits/split_manifest.json`, `docs/week1_review.md`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers:** 300 questions, 108 families. Train 180 / validation 60 / test 60. Test: SQL 21, GENERAL 20, CLARIFY 19; English 29, Hinglish 18, Kannada 13. Imbalance score 1.236 (0.236 + 1 missing-kind penalty).

**Problems / decisions:**
- **The split has holes** (details in `docs/week1_review.md`): `returns_summary` has only 2 training questions; `top_customers` has none in validation; `stock_word` hard cases are only in test. Fix = more families on Days 8-9, then regenerate with `--force`.
- **Decisions for you:** who is the second annotator (Day 10) and who reviews Kannada and Hinglish; is 60/20/20 OK; later, whether to use a multilingual embedding model.
- No human has reviewed any label yet.

**Deviation from plan:** Split sizes 60/20/20 are my choice (the plan does not give sizes). The plan's "buffer for unfinished work" was used for the Week 1 review and the checker fix; nothing is unfinished.

**Next:** Day 8: install and verify libraries (scikit-learn, sentence-transformers, rapidfuzz, sqlglot, matplotlib, seaborn) and grow the dataset to about 500 questions. Priorities for the new questions: more English (target about 60%), more families for the thin hard-case groups, and the question kinds missing from the splits.

---

## New Day 8 — 2026-11-18

**Planned:** Install and verify libraries: scikit-learn, sentence-transformers, rapidfuzz, sqlglot, matplotlib, seaborn. Grow the dataset to about 500 questions.

**Done:**
- Installed `sentence-transformers` (with the CPU build of `torch`), `rapidfuzz` and `sqlglot`. The install took about 25 minutes because of the PyTorch download.
- Verified that each library does a real job, not just imports. Saved this as `src/verify_environment.py`, plus `requirements.txt`.
- Downloaded and tested `all-MiniLM-L6-v2` (384-number vectors; 180 training questions encode in 1.5 s).
- Grew `data/questions.csv` from 300 to **502 questions** (first 300 unchanged): English up to 64%, 7 or 8 families for each hard-case group, more families for the kinds missing from the splits.
- Upgraded `src/check_dataset.py` (warns instead of failing while splits are stale, minimal pairs allowed, template rule fixed, `rapidfuzz` speed-up). All checks pass.
- Merged one near-duplicate family pair (F144 into F015).

**Files created/changed:** Created `requirements.txt`, `src/verify_environment.py`. Changed `data/questions.csv`, `src/check_dataset.py`, `docs/annotation_guidelines.md`, `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers:** 502 questions, 204 families. SQL 177 / GENERAL 175 / CLARIFY 150. English 322 (64%), Hinglish 111 (22%), Kannada 69 (14%). Hard cases: no_keywords 14, stock_word 15, partial_match 11. Checker run time 1.7 s.

**Problems / decisions:**
- **Three findings for later days** (details in `docs/decisions.md`): rapidfuzz needs `default_process` and `fuzz.ratio`, not `WRatio`, for product matching (Day 19); MiniLM separates languages poorly in a first smoke test (Day 12); the Day 4 "bare stock" rule wrongly flags 6 supported SQL questions (Day 15).
- Splits are out of date: 202 questions have no split. Regenerate on Day 9 with `python src/make_splits.py --force`.
- Typo questions are only 1.6%. No human has reviewed any label.

**Deviation from plan:** none. (`requirements.txt` and `verify_environment.py` were not in the plan; they make the setup repeatable.)

**Next:** Day 9: finish the dataset at 700 to 900 questions (about 35% SQL / 35% GENERAL / 30% CLARIFY), re-run the leakage check and regenerate the splits.

---

## New Day 9 — 2026-11-18

**Planned:** Finish the dataset at 700 to 900 questions (about 35% SQL / 35% GENERAL / 30% CLARIFY). Re-run the leakage check and regenerate the splits.

**Done:**
- Grew `data/questions.csv` from 502 to **765 questions**: 233 new questions in 113 new families, plus 30 hand-written typo variants that join existing families and copy the original labels.
- Merged 6 near-duplicate families (317 -> 311) and made the checker's "minimal pair" test use the reason for CLARIFY/GENERAL questions too.
- Regenerated the splits: train 460 / validation 152 / test 153 questions (187 / 63 / 61 families), seed 90.
- Re-ran `src/check_dataset.py`: all checks pass, **zero family leakage**, every kind of question appears in every split.

**Files created/changed:** Changed `data/questions.csv`, `data/splits/splits.csv`, `data/splits/split_manifest.json`, `src/check_dataset.py`, `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers:** 765 questions, 311 families. SQL 273 / GENERAL 267 / CLARIFY 225. English 532 (70%), Hinglish 150 (20%), Kannada 83 (11%). Typo rows 38 (5.0%). Hard cases: db_words 128, sounds_sql 83, vague 54, no_keywords 24, stock_word 20, partial_match 14. Split imbalance score 0.069 (Day 7: 1.236); no required kind missing.

**Problems / decisions:**
- **The test split has only 2 to 4 questions for each of the three small hard-case groups** (no_keywords 2, partial_match 2, stock_word 4), and Hinglish 31 / Kannada 17. Conclusions about these subsets must come from cross-validation folds over train + validation, with wide intervals on the test set.
- **No human has reviewed any label.** Day 10 needs a **second human annotator**. I can prepare the blind annotation sheet (questions only, no labels) once you name that person.
- **Do not regenerate the splits again** once model training starts (Day 11): it would change the test set.
- Dictionary coverage is now 41/53 (English), 19/21 (Hinglish), 8/9 (Kannada); it misses typos and other wordings and wrongly flags 11 supported "stock" questions. See `docs/decisions.md`.

**Deviation from plan:** none.

**Next:** Day 10: inter-annotator agreement. A second annotator labels about 100 shared questions independently; compute Cohen's kappa, resolve disagreements, freeze dataset v1. **This needs a human second annotator.**

---

## New Day 10 — 2026-11-18

**Planned:** Inter-annotator agreement. A second annotator labels about 100 shared questions independently. Compute Cohen's kappa, resolve disagreements, finalize labels. Freeze dataset v1. Deliverables: kappa report in `docs/`, frozen dataset.

**Done (the preparation):**
- Built the blind annotation sheet `data/annotation/second_annotator_sheet.xlsx` (100 questions, one per family, shuffled, opaque codes, drop-down answers, READ ME tab) and the private key `data/annotation/private/agreement_key.csv` with `src/make_annotation_sheet.py`.
- Wrote `src/compute_kappa.py` (kappa, bootstrap interval, per-language and per-group agreement, disagreement list) and `src/freeze_dataset.py` (read-only versioned freeze with hashes), and added a frozen-version check to `src/check_dataset.py`.
- Tested all three on simulated data in a scratch folder. Found and fixed one bug. The kappa was checked by hand.
- Wrote `docs/agreement_procedure.md`: who does what and the 7 steps.

**NOT done (needs a human):** the second annotator has not labelled anything, so there is **no kappa report, no resolved labels and no frozen dataset yet.** I deliberately did not substitute an AI second pass.

**Files created/changed:** Created `src/make_annotation_sheet.py`, `src/compute_kappa.py`, `src/freeze_dataset.py`, `data/annotation/second_annotator_sheet.xlsx`, `data/annotation/private/agreement_key.csv`, `docs/agreement_procedure.md`. Changed `src/check_dataset.py`, `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers:** sample 100 questions / 100 families (SQL 35, GENERAL 35, CLARIFY 30; English 56, Hinglish 23, Kannada 21). 68 from train, 19 from validation, 13 from test. 46 questions excluded because they are quoted in the guidelines.

**Problems / decisions:**
- **Blocked on a person.** Please name a second annotator (and a Kannada reader). Then send them only `data/annotation/second_annotator_sheet.xlsx`, never the `private` folder.
- The dataset is unfrozen and unreviewed. Day 11 (baselines) can start on the unfrozen data, but any later label correction changes the results. If the human review changes many labels, the baseline numbers will have to be re-run.
- Labels of the other 665 questions remain unreviewed. Suggested priority: the 233 Hinglish and Kannada rows (wording), then the hard cases.

**Deviation from plan:** Day 10 is incomplete by design, for the reason above. The freeze script and the checker's freeze test are additions to the plan.

**Next:** Day 11: models A and B (`src/baselines.py`): keyword rules and TF-IDF + logistic regression, evaluated on validation only. If the second annotator's results arrive first, finish Day 10 (steps 3 to 7 of `docs/agreement_procedure.md`) before training, so the models learn from reviewed labels.

---

## New Day 11 — 2026-11-18

**Planned:** Models A and B. `src/baselines.py`: keyword rules (A) and TF-IDF + Logistic Regression (B). Evaluate on validation only. Deliverable: metrics table (macro F1, confusion matrices).

**Done:**
- Wrote and ran `src/baselines.py`: Model A (7 ordered keyword rules built from `src/synonyms.json`) and Model B in two versions (B1 word TF-IDF, B2 word + character TF-IDF), both with logistic regression, plus a "predict the most common route" floor.
- Evaluated on the validation split only (the test split cannot be loaded by the script). Model A was refined on train errors only and frozen before validation. Model B's setting was chosen by grouped cross-validation on train only.
- Generated `docs/results_baselines_validation.md` (main table, paired differences with family-level intervals, confusion matrices, per-class scores, by language, by hard-case group, example errors, caveats).
- Confirmed that two runs give identical reports and predictions.

**Files created/changed:** Created `src/baselines.py`, `docs/results_baselines_validation.md`, `data/results/baselines_validation_predictions.csv`, `models/model_B1_word_tfidf_lr.joblib`, `models/model_B2_word_char_tfidf_lr.joblib`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (validation, 152 questions):** macro F1: floor 0.177, A 0.817, B1 0.808, B2 0.837. Accuracy 0.362 / 0.822 / 0.816 / 0.842. Non-SQL sent to SQL: A 10, B1 10, B2 7 (of 97). SQL not sent to SQL: A 11, B1 7, B2 7 (of 55).

**Problems / decisions:**
- **No model is significantly better than another** (all paired macro-F1 intervals include zero). The comparison that matters is later: the deferral model against ordinary thresholding at equal coverage.
- **B is weaker on Hinglish and Kannada in this validation set** (hint only, small groups, and Model A's dictionary was written by the same author). Day 12's embedding model will test the language hypothesis.
- **Provisional:** all labels are unreviewed. If the second annotator's review changes labels, re-run `python src/baselines.py`.
- Model A could still be improved with small fixes (plural product words, the word "stock"). I stopped on purpose, to keep the rules frozen before validation.

**Deviation from plan:** none. (Two versions of Model B are reported, and a majority-class floor was added.)

**Next:** Day 12: Model C (MiniLM embeddings + logistic regression) on the same splits, with embeddings cached to disk; A / B / C comparison on validation, per language. Day 10 (second annotator) is still open.

---

## New Day 12 — 2026-11-18

**Planned:** Model C: MiniLM embeddings + Logistic Regression on identical splits. Cache embeddings to disk. Deliverables: Model C results, A/B/C comparison on validation.

**Done:**
- Added Model C to `src/baselines.py`: embeddings from `all-MiniLM-L6-v2` (cached in `data/cache/`, train and validation questions only), logistic regression, setting chosen by grouped cross-validation on train.
- Regenerated `docs/results_baselines_validation.md` as an A / B / C comparison (main table, paired differences with family-level intervals, confusion matrices, by language, by hard-case group, example errors).
- Added two language diagnostics (can the language be read from the embedding; does meaning transfer from English to Hinglish and Kannada).
- Verified that Models A and B reproduce Day 11 exactly (identical predictions, probability difference 0.0).
- Checked that the top of the C grid is not limiting any model (train cross-validation only).

**Files created/changed:** Created `data/cache/minilm_train_validation.npz`, `models/model_C_minilm_lr.joblib`. Changed `src/baselines.py`, `docs/results_baselines_validation.md`, `data/results/baselines_validation_predictions.csv` (new columns `pred_C`, `proba_C_max`), `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (validation, 152 questions):** macro F1: floor 0.177, A 0.817, B1 0.808, B2 0.837, **C 0.739**. Non-SQL sent to SQL: 10 / 10 / 7 / **14** of 97. Language diagnostics: language readable from the embedding with 97% accuracy; C trained on English only scores 0.31 (Hinglish) and 0.33 (Kannada).

**Problems / decisions:**
- **Model C is the weakest real model** (C minus B2 = -0.097, interval -0.18 to -0.02; the other differences include zero). Modest evidence, since six comparisons were made.
- **Day 8's hypothesis is supported:** the English-focused MiniLM does not carry meaning across languages for Latin-letter Hinglish and Kannada.
- **Decision for you:** add an extra model "C2" with a multilingual embedding model (about 470 MB download, changes the plan)? I recommend deciding after Day 14, unless the report needs a fair semantic baseline for Kannada and Hinglish.
- Labels are still unreviewed; Day 10 still waits for a second annotator.

**Deviation from plan:** none.

**Next:** Day 13: calibration. Reliability diagrams, ECE, Brier score and log loss; uncalibrated vs `CalibratedClassifierCV` (sigmoid, isotonic). With only 152 validation questions, calibrating and measuring on the same questions would flatter the result, so I plan to cross-fit and say so.

---

## New Day 13 — 2026-11-18

**Planned:** Calibration. Reliability diagrams, ECE, Brier score, log loss. Compare uncalibrated vs `CalibratedClassifierCV` (sigmoid, isotonic) fitted on validation. Deliverables: calibration figures and table.

**Done:**
- Wrote and ran `src/calibration.py`: loads the trained B1, B2 and C (validation only), builds uncalibrated and **cross-fitted** sigmoid and isotonic probabilities (5 family-grouped folds inside validation), and computes accuracy, mean confidence, ECE, Brier score and log loss with family-level 95% intervals and paired changes.
- Produced the reliability diagrams (`docs/figures/calibration_reliability.png`): small multiples per model with three methods, plus confidence histograms. Colours validated with the visualization skill's validator; the figure was rendered and checked by eye (two layout problems found and fixed: clipped markers, a cut-off footnote).
- Wrote `docs/results_calibration_validation.md` (tables with intervals, changes from uncalibrated, overconfident-mistake counts, caveats).
- Saved cross-fitted probabilities and calibrators fitted on all of validation. Confirmed the results reproduce exactly on a re-run.

**Files created/changed:** Created `src/calibration.py`, `docs/results_calibration_validation.md`, `docs/figures/calibration_reliability.png`, `data/results/calibration_validation_probabilities.csv`, `models/calibrated_{B1,B2,C}_{sigmoid,isotonic}.joblib`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (validation, ECE):** B1 0.082 / 0.097 / 0.051, B2 0.079 / 0.115 / 0.067, C 0.124 / 0.119 / 0.090 (uncalibrated / sigmoid / isotonic). Mean confidence minus accuracy, uncalibrated: B1 +0.037, B2 +0.028, C +0.124. B2: 8 of its 24 wrong answers have confidence of at least 0.9.

**Problems / decisions:**
- **Calibration did not clearly help.** All paired changes include zero except one harm (isotonic raises C's log loss by +0.69). With about 120 questions per calibrator the test is weak.
- **Recommendation:** use uncalibrated B2 confidence as the D-baseline's default; re-check calibration on Day 14 with out-of-fold predictions over 612 questions; never train the deferral model on in-sample calibrated probabilities.
- A design question for Day 17: should routing use the calibrated probabilities, or the base model's predicted route with a calibrated confidence? (Calibration changes B2's accuracy from 0.842 to 0.822 or 0.789.)
- Labels are unreviewed; Day 10 still waits for a second annotator.

**Deviation from plan:** The plan says "fitted on validation"; I cross-fitted inside validation so the scores are out-of-sample. This is stricter, not a change of data.

**Next:** Day 14: group-aware 5-fold cross-validation for A, B and C (mean and standard deviation), pick the best classifier for the proposed method, re-check calibration on the larger out-of-fold set, Week 2 review.

---

## New Day 14 — 2026-11-18

**Planned:** Group-aware 5-fold CV for A/B/C (mean +/- std). Pick the best classifier for the proposed method. Week 2 review and buffer. Deliverables: CV results table, Week 2 review.

**Done:**
- Wrote and ran `src/cross_validation.py`: nested, family-grouped 5-fold cross-validation over the 612 development questions (test split never loaded) for the floor, A, B1, B2 and C, with mean ± std per fold, pooled results with family-level intervals, paired differences, by language, by hard-case group and by original split.
- Chose the classifier for model D with a rule written into the script before running: **B2** (word + character TF-IDF + LR).
- Re-checked calibration on 612 out-of-fold predictions (promised on Day 13): sigmoid clearly improves B2's ECE (0.078 to 0.031); isotonic clearly hurts log loss. This supersedes Day 13's "no method helps".
- Moved Model A's rules into `src/keyword_router.py` and proved no prediction changed (identical to Day 12).
- Verified that no test question appears in the embedding cache or any result file.
- Wrote `docs/week2_review.md`.

**Files created/changed:** Created `src/cross_validation.py`, `src/keyword_router.py`, `docs/results_cross_validation.md`, `docs/week2_review.md`, `data/results/cv_oof_predictions.csv`, `data/results/cv_oof_calibrated_probabilities.csv`. Changed `src/baselines.py` (imports Model A), `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (pooled macro F1 over 612 questions):** floor 0.175, A 0.837 (optimistic), B1 0.773, B2 0.795, C 0.750. Per-fold mean ± std: A 0.837 ± 0.024, B1 0.771 ± 0.039, B2 0.794 ± 0.029, C 0.750 ± 0.036. B2 sends 45 of 394 non-SQL questions (11.4%) to SQL. On the validation-split questions A never saw: A 0.82, B2 0.80.

**Problems / decisions:**
- **Day 10 is still open and is the only blocker for finishing Week 2:** no human annotator, so no kappa and no frozen dataset.
- **Decisions for you:** (1) who is the second annotator and the Kannada reader; (2) whether to try a multilingual embedding model "C2"; (3) OK to use B2 with sigmoid calibration for the D-baseline.
- Model A's cross-validated lead is partly because its rules were tuned on train-split questions; report it with that caveat.

**Deviation from plan:** added nested tuning, a pre-registered selection rule, and the calibration re-check (Day 13 recommendation). The plan's "buffer" was used for these.

**Next:** Day 15 (Week 3): schema-grounding score `src/schema_grounding.py` with unit tests. Whole-word matching, rapidfuzz `fuzz.ratio` with `default_process`, and a better treatment of the word "stock".

---

## New Day 15 — 2026-11-18

**Planned:** Schema-grounding score. `src/schema_grounding.py`: match question words to table/column names, synonyms and product names (rapidfuzz). Unit-test on example questions (e.g. "who sold the most" high, "how much sugar is left" low). Deliverables: grounding module + tests.

**Done:**
- Wrote the 18 unit tests first (`tests/test_schema_grounding.py`, built-in `unittest`, no new dependency), then `src/schema_grounding.py`. 17 of 18 passed first time; the failure ("Hello" scored 1.0 because "hello" is a product name) led to an anchoring rule: product words count only beside a database word.
- Replaced Day 4's "bare stock = unsupported" rule with a context rule (level cue vs sales cue).
- Wrote `src/evaluate_grounding.py` and `docs/results_schema_grounding.md`: mean score by kind of question, AUC against each kind of non-SQL question with family-level intervals, unsupported-concept detection and false alarms, the "stock" check, the lowest-scoring SQL questions.
- The first evaluation showed vocabulary gaps (bought, spends, moved; "ke hisaab se" read as a payment term). Fixed them inside the grounding module only (not in `synonyms.json`, which Model A reads), added 3 tests (21 in total), and re-ran. Before and after numbers are both recorded.

**Files created/changed:** Created `src/schema_grounding.py`, `src/evaluate_grounding.py`, `tests/test_schema_grounding.py`, `docs/results_schema_grounding.md`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (development questions, 612):** AUC of SQL vs all non-SQL 0.92 (train) / 0.88 (validation, 0.80-0.95); vs unsupported data 0.98 / 0.94; vs "no template" 0.60 / 0.58 (about chance, expected). Strongly unsupported concept found in 56 of 66 unsupported questions and in 0 of 218 SQL questions. 0 of 16 supported "stock" questions wrongly flagged; 7 of 9 real stock-level questions detected. Before the fixes: 0.89 / 0.83, with 1 false alarm.

**Problems / decisions:**
- **The "after" numbers are optimistic** (fixes were chosen by looking at these questions); the "before" numbers (0.89 / 0.83) are the safer estimate. The real check is the test split on Day 26.
- Grounding cannot separate "no template" or most "product not found" questions from SQL questions (they use database words); it handles unsupported data, write requests and chit-chat well.
- Dictionary evidence is circular (same author as the questions). Kannada script is not understood.
- Labels are still unreviewed; Day 10 still waits for a second annotator.

**Deviation from plan:** none. (The anchoring rule, the context rule for "stock" and the separate grounding vocabulary are design choices made on the way; all are recorded.)

**Next:** Day 16: ambiguity cues (vague words, unresolved pronouns, missing entity or metric), model disagreement (A / B / C), confidence features (max probability, margin, entropy), and the feature table for the deferral model built from out-of-fold predictions.

---

## New Day 16 — 2026-11-18

**Planned:** Ambiguity cues + disagreement + confidence features (vague words, unresolved pronouns, A/B/C disagreement, max prob, margin, entropy). Build the feature table for the deferral model using out-of-fold predictions. Deliverable: feature table.

**Done:**
- Wrote 13 unit tests first, then `src/ambiguity_cues.py` (vague words, vague time, unresolved pronouns, "tell me about", very short, bare question, no entity or metric). All 34 tests (grounding + ambiguity) pass.
- Wrote `src/build_deferral_features.py`: builds `data/results/deferral_features.csv` (612 development questions, 64 columns, 54 features) from the Day 14 out-of-fold predictions, the cross-fitted calibrated probabilities, the grounding score and the ambiguity cues. Checks: ids unique, no test questions, no missing or infinite values, alignment between raw and calibrated folds and between predicted routes and probabilities.
- Wrote `docs/deferral_features.md` (data dictionary with a first-look AUC per feature, error rates, redundancy, default feature set) and `data/results/deferral_feature_groups.json` (groups, default set, what was dropped and why).
- **Found that the grounding signal is hidden by pooling:** within the questions B2 sent to SQL, low grounding goes with errors (91% wrong at low grounding, 3% at high) and the sign flips for GENERAL / CLARIFY predictions. Added an **interaction group** (15 columns) so a linear model can use it. Rebuilt: the 49 original columns are unchanged.

**Files created/changed:** Created `src/ambiguity_cues.py`, `src/build_deferral_features.py`, `tests/test_ambiguity_cues.py`, `data/results/deferral_features.csv`, `data/results/deferral_feature_groups.json`, `docs/deferral_features.md`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers:** 612 questions; B2 wrong on 119 (19.4%), costly errors 45. AUC for B2's error: `conf_B2_max` 0.28, `dis_B2_C` 0.69, `l1_B2_C` 0.72, pooled grounding 0.51, grounding within predicted SQL 0.14. Model A's disagreement: 0.84 on train rows, 0.85 on validation rows (no sign of inflation). Default feature set 49; dropped 4.

**Problems / decisions:**
- **The grounding finding is exploratory** (found by looking at the development questions; partly built in because the dictionary and the questions share an author). Day 17's cross-validation and the Day 26 test must confirm it.
- **Ambiguity cues show little signal alone** (AUC 0.46 to 0.57); Day 18's ablation will show whether they add anything.
- A plain pooled logistic regression cannot use grounding; the interaction group (or per-route models) is needed.
- Labels are unreviewed; Day 10 still waits for a second annotator.

**Deviation from plan:** added the interaction group and the Model A check; both come from the first look at the data and are recorded.

**Next:** Day 17: the deferral model (`src/deferral.py`): logistic regression predicting "the router is wrong" from these features, with family-grouped cross-validation on the saved folds, and the D-baseline (ordinary max-probability thresholding) on the same out-of-fold predictions.

---

## New Day 17 — 2026-11-19

**Planned:** Deferral model. `src/deferral.py`: Logistic Regression predicting "router is wrong". Implement D-baseline (max-probability threshold) on the same predictions. Deliverables: deferral model, D-baseline.

**Done:**
- Wrote and ran `src/deferral.py`. Pre-specified in the script before running: the primary comparison is D (logistic regression on the 49 default features, including interactions) against the D-baseline (ordinary thresholding of B2's sigmoid-calibrated confidence). Five secondary variants (confidence-only LR, LR without interactions, one LR per predicted route, raw-confidence baseline).
- All risk scores are out-of-fold on the Day 14 family-grouped folds, with C chosen inside each training fold; intervals resample families.
- Generated `docs/results_deferral.md` (AUC and average precision with intervals, paired differences, within-route AUC, per-fold stability, a coverage preview, D's coefficients, caveats).
- Checked that the lower edge of the C grid was not limiting (widened grid: same choices, identical risk scores).

**Files created/changed:** Created `src/deferral.py`, `docs/results_deferral.md`, `data/results/deferral_oof_risk.csv`, `models/deferral_{lr_confidence,lr_no_interaction,D}.joblib`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (612 development questions):** AUC for B2's error: D-baseline 0.690 (0.62-0.76), D 0.868 (0.83-0.91). **D minus the D-baseline +0.178 (+0.114 to +0.243), clear.** For the costly error +0.145 (+0.056 to +0.240). Confidence-only LR is not better than the baseline (+0.020, not clear); interactions were needed (+0.091, clear); one model per route equals D. Preview at 80% coverage: answered questions 90.6% right (baseline 85.3%); costly errors still answered 14 of 45 (baseline 24).

**Problems / decisions:**
- **D's advantage is optimistic:** the signals were designed after looking at these questions; the strongest one restates the labelling rule through the dictionary (same author as the questions); stacking dependency; 119 errors; unreviewed labels. The test split on Day 26 is the first untouched check.
- **Day 18 gets an extra "honesty ablation":** D without the unsupported-concept features.
- Labels are unreviewed; Day 10 still waits for a second annotator.

**Deviation from plan:** none. (Secondary variants and a coverage preview were added.)

**Next:** Day 18: risk-coverage experiments on development data only: threshold sweeps, risk-coverage curves for D versus the D-baseline, AURC, error at 80% and 90% coverage with bootstrap intervals, and the ablations (grounding only, ambiguity only, disagreement only, all, plus the honesty ablation).

---

## New Day 18 — 2026-11-19

**Planned:** Risk-coverage experiments (development folds only). Threshold sweeps, risk-coverage curves for D vs D-baseline, AURC, error at 80% and 90% coverage, bootstrap CIs, ablations (grounding only, ambiguity only, disagreement only, all). Deliverables: curves, ablation table.

**Done:**
- Wrote and ran `src/risk_coverage.py`: risk-coverage curves, AURC, error at 90% and 80% coverage, the plan's threshold sweeps (baseline thresholds 0.50 to 0.95; D thresholds on its predicted risk), matched-coverage table, who-gets-deferred by language, and 12 model variants (14 with the two baselines), with 95% family-level bootstrap intervals and paired differences.
- **Pre-specified criterion** (written before running): D beats the baseline only if the paired interval excludes zero for AURC, error at 90% and error at 80% coverage. **Met.**
- Added the honesty ablation: new option `use_unsupported=False` in `src/schema_grounding.py` (4 new unit tests, 38 in total) so grounding can be recomputed without the unsupported-topic dictionary.
- Found that the pre-specified baseline (calibrated confidence) is weaker than plain max-probability thresholding; applied the criterion to the plain baseline too (added after the first run, labelled as such). **Met against both.**
- Moved the shared logistic-regression code into `src/deferral_utils.py`; verified every Day 17 risk score is unchanged.
- Rendered and checked both charts (fixed a clipped title).

**Files created/changed:** Created `src/risk_coverage.py`, `src/deferral_utils.py`, `docs/results_risk_coverage.md`, `docs/figures/risk_coverage.png`, `docs/figures/ablation_aurc.png`, `data/results/risk_coverage_curves.csv`, `data/results/ablation_oof_risk.csv`. Changed `src/deferral.py` (imports shared code), `src/schema_grounding.py` (new option), `tests/test_schema_grounding.py`, `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (development questions):** AURC: plain baseline 0.096, calibrated baseline 0.125, D 0.051. D minus the plain baseline: AURC -0.045 (-0.065 to -0.025), error at 90% -0.042, error at 80% -0.053 (-0.076 to -0.029). At 80% coverage: 9.4% of answered questions are mistakes (baseline 14.7%). Ablations: grounding is the group whose removal clearly hurts (-0.028); without the unsupported dictionary D scores 0.070 and still beats the plain baseline (-0.026, clear); ambiguity cues add nothing (-0.004, not clear); disagreement adds little (-0.005, not clear).

**Problems / decisions:**
- **Correction:** the baseline recommended on Days 14 and 17 (calibrated confidence) is weaker; quote the plain max-probability baseline.
- **Advantage is flattered** by features designed after looking at these questions; about 40% of the gain over the plain baseline depends on the unsupported-topic dictionary (shared author with the questions). Day 26 is the real test.
- **Negative result to report:** the ambiguity cues did not help.
- Labels are unreviewed; Day 10 still waits for a second annotator.

**Deviation from plan:** added the honesty ablation, the leave-one-group-out ablations and the stronger-baseline comparison; all recorded.

**Next:** Day 19: Stage 2 and slot filling: a query-type classifier for SQL-labelled questions, a period parser (rules and date parsing), product fuzzy matching (whole words, `fuzz.ratio` with `default_process`), and top-N extraction; evaluated separately.

---

## New Day 19 — 2026-11-19

**Planned:** Stage 2 + slot filling. Query-type classifier for SQL-labelled questions; period parser (rules/date parsing), product fuzzy match, top-N extraction. Evaluate separately. Deliverable: Stage 2 accuracy, slot accuracy.

**Done:**
- `src/stage2_classifier.py`: query-type classifier (7 types), family-grouped out-of-fold evaluation with nested tuning, models B1/B2/B2P, final model saved as `models/query_type_B2.joblib`.
- `src/period_parser.py`: rules for English, Hinglish and Kannada time phrases (reference date 2011-12-09), including a flag for unsupported phrases.
- `src/product_matcher.py`: fuzzy product matching on whole words, prefix path, ties reported as ambiguous.
- `src/slots.py`: top-N, metric, granularity and the combined `extract_slots`.
- `src/evaluate_slots.py`: train versus validation slot accuracy, extra checks, every mistake listed.
- 33 new unit tests (71 in total, all pass). The dataset checker still passes.

**Files created/changed:** Created `src/stage2_classifier.py`, `src/period_parser.py`, `src/product_matcher.py`, `src/slots.py`, `src/evaluate_slots.py`, `tests/test_period_parser.py`, `tests/test_slots.py`, `docs/results_stage2.md`, `docs/results_slots.md`, `data/results/stage2_oof_predictions.csv`, `data/results/slot_predictions.csv`, `models/query_type_B2.joblib`. Changed `docs/decisions.md`, `docs/progress_log.md`.

**Key numbers (development questions, labels unreviewed):**
- Stage 2 query type (218 gold-SQL questions, out-of-fold): floor 5.5%; word TF-IDF 75.2%; **word + char TF-IDF 86.2%**; **plus product constraint 88.1% (82.6-92.7%)**, macro F1 0.883. Constraint gain is marginal (+0.016, interval +0.001 to +0.037).
- Slots, first validation run after freezing the rules: period 98.2% (54 of 55); product, top-N, metric, granularity 100%. Unsupported-period flagger: 14 of 14 on train, **0 of 4 on validation**.
- Stress test of 18 unseen phrasings: 7 wrong or silent. Fixed afterwards, so not an accuracy estimate.

**Problems / decisions:**
- **Validation was no longer clean after the post-hoc fixes** (recorded: first-run numbers kept in the report and decisions).
- **A test caught a real bug** (lower-case stock-code variant overwrote the upper-case one).
- My first false-match check used the wrong yardstick (non-SQL rows have a blank product by rule); corrected.
- The product constraint idea came after seeing mistakes; adoption rule was fixed first; disclosed.
- **Data finding:** 170 products have a lower-case twin code (0.32% of sales rows). Day 20 template must compare upper-cased codes.
- Rules and questions share an author, so these numbers are an upper bound; Hinglish/Kannada vocabulary needs a native speaker.

**Deviation from plan:** added `metric` and `granularity` extraction (needed by the Day 20 templates), a stress test, and the product constraint variant.

**Next:** Day 20: safe SQL: `src/query_templates.py` (7 parameterized templates, `UPPER(stock_code)` comparison), `src/sql_validator.py` (single statement, SELECT only, allowlisted tables/columns, LIMIT, timeout), read-only connection, and the injection test table.

---

## New Day 20 — 2026-11-19

**Planned:** Safe SQL. `src/query_templates.py` (parameterised templates), `src/sql_validator.py` (single statement, SELECT only, allowlisted tables/columns, LIMIT, timeout), read-only connection. Write the injection test table. Deliverables: templates, validator, safety test table.

**Done:**
- `src/query_templates.py`: the seven query types as fixed, parameterised SQL with slot checks, defaults, readable period labels, and `run_query_type` for the pipeline.
- `src/sql_validator.py`: sqlglot validator, read-only connection with an SQLite authorizer, a time limit, a row cap.
- `src/safety_tests.py`: the injection test table (98 checks in six groups), writes `docs/safety_tests.md`, fails if anything gets through or the database file changes.
- `tests/test_query_templates.py`, `tests/test_sql_safety.py`: 27 new tests; templates compared with independent pandas calculations.
- `src/evaluate_sql_execution.py`: SQL execution success on gold-SQL development questions.

**Files created/changed:** Created `src/query_templates.py`, `src/sql_validator.py`, `src/safety_tests.py`, `src/evaluate_sql_execution.py`, `tests/test_query_templates.py`, `tests/test_sql_safety.py`, `docs/safety_tests.md`, `docs/results_sql_execution.md`, `data/results/sql_execution.csv`. Changed `docs/decisions.md`, `docs/progress_log.md`. The database file was not changed (SHA-256 identical before and after the safety run).

**Key numbers:**
- Safety table: **98 of 98 passed**; database hash unchanged.
- Templates agree with pandas on all seven query types.
- Execution on 218 gold-SQL development questions: **100% success** (weak criterion; see caveats). Slowest query 7.9 s cold.
- 98 unit tests pass.

**Problems / decisions:**
- First time limit (5 s) was too tight for a cold all-time query; set to 10 s.
- One test expectation of mine was wrong (the shop has no Saturday sales, so a week has 6 days of data).
- Case-twin stock codes handled in SQL (product_sales sums both spellings), verified against pandas.
- The validator cannot detect a legal-looking but expensive query; the time limit is the backstop (shown in the safety table).
- All-time queries are slow (about 2 s warm); Day 23 should warm the file at start-up.
- Hostile question "Delete all sales..." only ends harmless here because Stage 1 is skipped in this test; the real routing is checked on Day 21.

**Deviation from plan:** added an authorizer layer and the SQL-execution-success evaluation (the latter is from plan section 8).

**Next:** Day 21: command-line end-to-end pipeline `src/pipeline.py` (question -> Stage 1 router -> deferral -> Stage 2 -> slots -> template SQL -> raw result), run on the development questions with predicted routes and types, and the Week 3 review (`docs/week3_review.md`).

---

## New Day 21 — 2026-11-20

**Planned:** Command-line end-to-end pipeline (`src/pipeline.py`): question -> router + deferral -> Stage 2 -> slots -> SQL -> raw result. Week 3 review and buffer.

**Done:**
- `src/fit_final_router.py`, `src/probability_passthrough.py`: final Stage 1 models (B1, B2, MiniLM C, B2 sigmoid calibrator) on all 612 development questions -> `models/router_final.joblib`.
- `src/pipeline.py`: the whole path with seven outcomes, three deferral modes (D, ordinary thresholding, none), provisional thresholds, plain-text trace; works live and with out-of-fold numbers for development questions.
- `tests/test_pipeline.py`: live feature code equals the stored Day 16 table on all 612 questions; Stage 2 rule equals Day 19 out-of-fold predictions; behaviour tests (defer, unsupported period asks, ambiguous product asks, 2015 gives zeros).
- `src/evaluate_pipeline.py` -> `docs/results_pipeline.md`, `data/results/pipeline_dev_results.csv`: all 612 development questions through the real pipeline under five deferral settings.
- `docs/week3_review.md`: checklist, end-to-end numbers, what we can and cannot claim, problems found, decisions needed, hand-offs.
- Two parser fixes found by typing fresh questions (see below), with tests.

**Files created/changed:** Created `src/pipeline.py`, `src/fit_final_router.py`, `src/probability_passthrough.py`, `src/evaluate_pipeline.py`, `tests/test_pipeline.py`, `docs/results_pipeline.md`, `docs/week3_review.md`, `data/results/pipeline_dev_results.csv`, `models/router_final.joblib`. Changed `src/period_parser.py` (year range, "kaleda"), `tests/test_period_parser.py`, `docs/decisions.md`, `docs/progress_log.md`; `docs/results_slots.md` regenerated (numbers unchanged).

**Key numbers (612 development questions, out of fold; labels unreviewed):**
- D at 90% coverage: **453 correct, 94 asked, 65 wrong content; wrong database result shown 6.4%** against 8.3% for ordinary thresholding (-2.0 points, interval -3.8 to -0.3) and 10.1% with no deferral. Correct answers +2.9 points over ordinary (clear). Wrong content of any kind among answered: -1.8 points, interval includes zero.
- Gold SQL (218): 162 fully correct (74%), 29 asked, 27 wrong content. English 77% / Hinglish 69% / Kannada 65% correct (Kannada n=66).
- 113 unit tests pass.

**Problems / decisions:**
- Typing ten fresh questions found two real parser bugs: years outside the data were ignored ("revenue for 2015" gave all-time revenue, "March 2015" gave March 2011), and "kaleda" (Kannada, last) did not work for months and years. Fixed post hoc with tests. Slot accuracy on development questions stayed at 100%: that number does not show robustness.
- 17 questions that should not run a query did (products the shop does not sell, counts no template computes): the pipeline answered a different question. Not fixed; needs a team decision (week3_review.md section 6).
- My first report draft wrongly said D and the baseline "answer the same number of questions"; corrected (same gate, different "answered").
- Wrong-database-result measure added after seeing the first table; labelled in the report. The whole end-to-end evaluation is exploratory; thresholds are provisional (Day 25).
- Model load about 16 s, cold all-time query up to about 8 s: Day 23 must load once and warm up.

**Deviation from plan:** refit final Stage 1 models on all 612 (needed for a live pipeline); added an end-to-end development evaluation beyond "pipeline runs".

**Next:** Day 22: answer templates `src/answers.py` (plain-language answers per query type, clarification messages for every outcome, canned GENERAL answer; always show the resolved period, metric, granularity, count and any cap, and the defaults). Do not start until the team says so.

---

## New Day 22 — 2026-11-21

**Planned:** Answer templates: natural-language answers for each query type, clarification messages (including "this data can't answer that"), canned GENERAL answers. Routing is the focus, not answer quality. Deliverables: `src/answers.py`, CLI end to end with plain-language output.

**Done:**
- `src/answers.py`: `make_answer(result)` -> `Answer` (headline, table, "what I used", notes, suggestions, debug). Seven query-type answers, reasons for CLARIFY (unsupported topics from the Day 4 dictionary, write request, unreadable time, vague, generic), four canned GENERAL replies, messages for deferred, needs_product (lists candidate products), needs_period and error.
- `src/slots.py`, `src/query_templates.py`: slots now say whether metric and granularity were stated and keep the requested count, so `defaults_used` is complete and "top 100" can be announced as capped (counts up to 999 are read).
- `src/pipeline.py`: command line prints the plain-language answer (`--trace` for every step); the result carries the candidate products of an ambiguous question.
- `tests/test_answers.py` (26 tests), `src/evaluate_answers.py` -> `docs/results_answers.md` (do the messages fit?) and `docs/answer_examples.md` (a gallery of real answers for every outcome).

**Files created/changed:** Created `src/answers.py`, `src/evaluate_answers.py`, `tests/test_answers.py`, `docs/results_answers.md`, `docs/answer_examples.md`. Changed `src/slots.py`, `src/query_templates.py`, `src/pipeline.py`, `tests/test_pipeline.py` (one expectation updated), `docs/week3_review.md` (problem 6 marked fixed), `docs/decisions.md`, `docs/progress_log.md`; `docs/results_slots.md` and `docs/results_pipeline.md` regenerated (numbers identical).

**Key numbers:**
- Every number in an answer is copied from the database rows (tested for all seven types); every assumption (period, metric, count, granularity, cap, "last month counted back from 9 Dec 2011") is printed.
- Do the messages fit? (gold CLARIFY questions, correct route, rules written from these questions so optimistic): exact 120/135 (89%) train, 41/45 (91%) validation; 2 misleading in total. GENERAL replies 214/214 right after fixes (first run: validation 48/52).
- Day 19 slot accuracy and Day 21 end-to-end labels unchanged by the slot changes (0 of 3,060 rows differ).
- 139 unit tests pass.

**Problems / decisions:**
- First run found misleading messages: phones the shop does not sell were told "customers are anonymous ID numbers" (the dictionary has "mobile", "phones", "iphone" as contact-details cues); 4 validation greetings/help questions missed. Fixed post hoc (message layer only, D unchanged); first-run numbers recorded in the report; validation column no longer clean.
- My Bash tool again turned a regex `\b` into a backspace character in `answers.py`; found by the scan and repaired.
- Printed counts (no text) of test-split questions per sub-category by accident; nothing was designed from it; disclosed in decisions.md.
- Cold start took 181 s once (16 to 22 s on Day 21): Day 23 must preload and warm up; demo from a local copy.
- Still open from Day 21: the "we do not have that" gate (products the shop does not sell, counts no template computes, answered by the router's SQL route as a different question), Day 10 annotators, multilingual embeddings.

**Deviation from plan:** changed Day 19/20 slot code to make defaults visible (needed for honest answers); added an evaluation of message fit and a gallery.

**Next:** Day 23: Streamlit frontend `src/app.py` (text box, route badge with confidence, query type and slots, result table, plain-language answer, clarification message; install streamlit; load models once and warm the database). Do not start until the team says so.

---

## New Day 23 — 2026-11-22

**Planned:** Streamlit frontend. **Changed by the team** to a React + Vite website with owner and admin logins, CSV upload, three suggested queries and natural-language answers.

**Done:**
- Landing page: navbar, animated hero, How it works, Features, real example queries. Footer still to do.
- Backend: `src/api.py`, `src/app_store.py`, `src/csv_import.py`, `src/owner_assistant.py`, `src/create_admin.py`.
- Owner dashboard: upload CSV, confirm columns, ask, pick from three suggestions, see the answer, assumptions and SQL.
- Admin dashboard: totals, owners, full activity history, questions, SQL, answers and uploaded data preview.
- `tests/test_web_app.py` (23 tests); `data/sample/sample_kirana_sales.csv` (made-up demo data).

**Key numbers:** 162 tests pass. Research results unchanged (0 of 3,060 rows differ). Full 1,002,069-row file imports in about 11 s.

**Problems / decisions:**
- Answers always printed pounds: fixed, currency now comes from the owner's file.
- Vague shop questions were treated as small talk, and how-to questions were wrongly refused: both fixed and tested.
- Several Vite servers caused two copies of React and a blank page: fixed with a single React copy and a dedicated port (5175).
- Ports 5173, 5174 and 8000 belong to the team's other projects and were left alone.

**Deviation from plan:** large scope increase (accounts, uploads, admin). Not evaluated on other shops' data.

**Next:** the team creates the admin account and tries the app; footer; then Day 24 demo polish and Day 25 freeze. Still open: Day 10 annotators, the "we do not have that" gate.

---

## New Day 23 update: landing page footer — 2026-11-22

**Done:** Added `frontend/src/components/ui/doodle-footer.tsx`, with the wording in `frontend/src/config/site.ts`. It has the STOCKQL wordmark, tagline, Product/Project/Team columns, three inventory crew characters with speech bubbles, and star, bolt, sparkle and heart doodles.

**Checked in Chrome:** 1280, 768, 375 and 320 px wide. No sideways scrolling, no broken footer links, no page errors. The Team link opens the footer, and the doodles stop moving when the device asks for reduced motion.

**Still to fill in:** team names, college name, and links for source code, report and presentation.

**Note:** The doodle design file was not provided, so the footer is our own build from the written brief. No Python, model or research file changed.

---

## New Day 24 — 2026-11-22

**Planned:** Demo polish: an expander with the SQL and safety check, a side-by-side "ordinary thresholding vs schema-aware" view, and a 10-question demo script including failure cases.

**Done:**
- Owner and admin screens now show the SQL with its real safety check.
- Admin page has **Compare deferral methods**: one question, one router output, both deferral decisions side by side, on the research database.
- `docs/demo_script.md` (10 questions, 2 failures), generated from real runs by `src/make_demo_script.py`, which stops with an error if an answer changes.

**Files created/changed:** `src/make_demo_script.py`, `docs/demo_script.md`, `src/sql_validator.py` (new `safety_report`, validation unchanged), `src/owner_assistant.py`, `src/api.py`, `tests/test_web_app.py`, `frontend/src/components/app/ComparePanel.tsx`, `AdminApp.tsx`, `OwnerApp.tsx`, `shared.tsx`, `frontend/src/lib/api.ts`.

**Key numbers:** 167 tests pass. All 10 demo questions matched on screen in Chrome. 36 fresh hand-written questions were tried and the two methods decided differently on 5. These are illustrations, not results.

**Problems / decisions:**
- **Real failure:** "Sabse kam bikne wale items kaunse hain?" asks for the least sold items and gets the best sellers. Deferral cannot catch it, because the route (SQL) is right and the query type is wrong.
- **Real failure:** "how did the lights do": ordinary thresholding asks the user, while D trusts a wrong GENERAL route.
- Also seen: "compare this month with last month" gets a slow-products answer, and "did we sell more in 2011 than 2010" shows 2011 only. No template compares two periods.
- None of these were fixed. Changing rules because of hand-picked questions would be post hoc, so this is a team decision before the Day 25 freeze.
- Two phone layout bugs found in screenshots (squashed question box, broken activity text) were fixed and re-tested.

**Deviation from plan:** The side-by-side view is on the admin page of the React app instead of Streamlit.

**Next:** Day 25 freeze. Before it, the team decides on the "we do not have that" gate and the least-sold failure. Day 10 annotators are still open.

---

## New Day 25 — 2026-11-23

**Planned:** Freeze code and models. Choose the final deferral threshold from validation/development data only.

**Done:** Wrote the analysis plan first. Added and measured two small rules. Chose D at 90% development coverage. Froze thresholds and 20 file fingerprints.

**Files created/changed:** `src/scope_rules.py`, `src/evaluate_rules.py`, `src/freeze_system.py`, `src/pipeline.py`, `src/owner_assistant.py`, `tests/test_scope_rules.py`, `docs/results_rules.md`, `docs/freeze.md`, `docs/frozen_config.json`.

**Key numbers:** Thresholds D 0.51 and ordinary 0.43 (551 of 612 development questions answered). On development questions the rules removed 17 wrong database answers and lost 0 correct ones. This is post hoc.

**Problems / decisions:** The Day 10 second annotator and Kannada reader were still not done, so the report states single-author labels.

**Deviation from plan:** Two rules were added before the freeze, with team approval.

**Next:** Day 26 single test run.

---

## New Day 26 — 2026-11-23

**Planned:** Run the final evaluation once on the held-out test set.

**Done:** Rehearsed on 30 validation questions, then ran the 153 test questions once at 00:05:58. `src/final_test.py` now refuses to run again.

**Files created/changed:** `src/final_test.py`, `src/final_report.py`, `data/results/test_predictions.csv`, `data/results/test_pipeline_results.csv`, `data/results/test_run.json`, `docs/results_test.md`, `docs/figures/test_risk_coverage.png`.

**Key numbers:**
- **Pre-specified criterion NOT met.** D's error was lower on all 6 comparisons, but only 1 of 6 paired intervals excluded zero.
- AURC: D 0.070, calibrated baseline 0.129, plain baseline 0.112.
- Router B2: 79.7% accuracy, macro F1 0.777. Keyword rules: 80.4%, 0.791.
- Final system: 112 of 153 fully correct, 24 asked, 11 wrong database answers.
- Stage 2: 51/55. SQL ran on 48/48 correctly routed questions.

**Problems / decisions:**
- The two Day 25 rules changed 0 of 153 test results. An audit confirmed this was not a bug.
- Thresholds did not transfer exactly: ordinary answered 97.4% and D 87.6% at their "90%" settings.
- Two Day 24 demo questions have the same wording as test questions. Nothing was tuned on them, and removing their families does not change the verdict.

**Deviation from plan:** None in the analysis. Explanatory lines were added to the report script after the run. Predictions did not change.

**Next:** Day 27 report and README.

---

## New Day 27 — 2026-11-23

**Planned:** Report with figures, tables, honest discussion, limitations and references. Update the README.

**Done:** Wrote `docs/final_report.md` and `README.md`. Updated the demo script with the real test results. Checked the seven references against their publisher or repository pages.

**Files created/changed:** `docs/final_report.md`, `README.md`, `src/make_demo_script.py`, `docs/demo_script.md`, `tests/test_web_app.py`.

**Still needed from the team:** Team names, college, guide and date in the report; footer placeholders; the second annotator and native-speaker review remain undone and are stated as limitations.

**Next:** Day 28 slides, demo rehearsal and buffer for fixes.

---

## New Day 28 — 2026-11-23

**Planned:** Presentation and rehearsal: slides, demo rehearsal, buffer for fixes.

**Done:**
- Built a 17-slide deck with speaker notes: https://claude.ai/artifact/7YBCwos59dLWPByfsn5tuj
- Rehearsed the software demo in Chrome with throwaway accounts: admin login, all 10 demo questions, SQL and safety view, owner sign-up, CSV upload, three suggestions, and a refusal for an item not in the file.

**Files created/changed:** No project code, model or result changed on Day 28. The deck is stored as a private artifact.

**Key numbers:** 10 of 10 demo questions matched on screen. Models were ready about 30 seconds after the backend started. The first demo question took 2.8 s, and later ones took at most 1.0 s. No page errors.

**Problems / decisions:**
- The deck headline is "Encouraging, but not proven", because the pre-specified criterion was not met.
- The team still has to practise speaking and replace the name, college and guide placeholders.
- The deck is private until the team shares it from its Share menu.

**Deviation from plan:** The software was rehearsed by script. The spoken rehearsal is still for the team.

**Next:** Team rehearsal, create the real admin account, fill in the placeholders, and submit.

---

## After New Day 28: admin setup page — 2026-11-23

**Planned:** Not in the day plan. The team asked to create the admin account in the website instead of the terminal.

**Done:**
- Added a one-time `/setup` page. It works only on the computer running the app and locks once an admin exists.
- The login page shows a "Create the admin account" link until then.

**Files created/changed:** `src/api.py`, `src/app_store.py`, `src/create_admin.py` (description only), `frontend/src/App.tsx`, `frontend/src/components/app/AuthPage.tsx`, `tests/test_web_app.py`, `README.md`.

**Key numbers:** 183 of 183 tests pass, including 4 new ones. 12 of 12 browser checks passed with throwaway data. Frozen files are unchanged.

**Problems / decisions:** See `docs/decisions.md`. The real admin account has not been created, because the team must choose its email and password.

**Next:** Create the admin at `/setup`, fill in the placeholders, rehearse, and submit.

---

## After New Day 28: separate logins and animated app pages — 2026-11-23

**Planned:** Not in the day plan. The team asked for the login and app pages to follow the animated website brief.

**Done:**
- Added separate Shop login and Admin login pages, with links to both in the landing page navbar.
- Added the animated stack to the login pages and an animated pipeline banner to the shop and admin dashboards.

**Files created/changed:** `src/api.py`, `src/create_admin.py`, `tests/test_web_app.py`, `README.md`, `frontend/src/App.tsx`, `frontend/src/config/site.ts`, `frontend/src/lib/useStageCycle.ts`, `frontend/src/components/ui/stockql-hero.tsx`, and the files in `frontend/src/components/app/`.

**Key numbers:** 184 of 184 tests pass. 29 of 29 browser checks passed with throwaway data, at desktop and phone widths. Frozen files are unchanged.

**Problems / decisions:** The original Syntra design file is still missing, so the hero remains our own build. See `docs/decisions.md`.

**Next:** Create the admin at `/setup`, fill in the placeholders, rehearse, and submit.

**Update, 2026-11-23:** The team has already created the real admin account at `/setup`. Remaining: fill in the placeholders, rehearse, and submit.

**Fix, 2026-11-23 (CSV import):** "Import my data" could turn grey with no explanation when a required column was set to "Not in my file". The page now names the missing column, marks it in red, and takes the owner to it. Retested in Chrome with the 1,002,069-row file and throwaway accounts. Changed: `frontend/src/components/app/OwnerApp.tsx`.

---

## After New Day 28: final polish and verification — 2026-11-23

**Done:** Polished the forms, tap targets, keyboard focus, labels, page titles, icon and footer. Marked the report as final and added a warning about private app data.

**Key numbers:** 184 of 184 tests pass. 38 of 38 browser checks passed with throwaway data. All 10 demo questions behaved as expected. Frozen files and saved test predictions are unchanged.

**Still for the team:** Fill in the team, college, guide and date placeholders, rehearse aloud, share the deck, and submit without `data/app/` or `frontend/node_modules/`.

**Still undone and disclosed:** Second annotator, Cohen's kappa and native-speaker review.

## Upgrade Phase 2: database description — 2026-11-30

**Done:** Added `src/nlq/__init__.py`, `src/nlq/schema_catalog.py`, `tests/test_nlq_schema_catalog.py` and `.env.example`. The catalog works for the research database and for an imported owner database.

**Checked:** 191 of 191 tests passed. Frozen files are unchanged. The test run rewrote `docs/safety_tests.md` with one row showing a 10 s time-limit stop (still blocked) while the machine was busy; the file was restored.

**Not done yet:** No LLM is connected. Text-to-SQL, clarification, benchmark and website changes are later phases.

## Upgrade Phase 3: Text-to-SQL core — 2026-11-30

**Done:** Added `config.py`, `schemas.py`, `llm_client.py`, `linking.py`, `generate.py`, `sql_guard.py`, `answer.py`, `engine.py` and `cli.py` in `src/nlq/`, with `tests/test_nlq_core.py`.

**Checked:** 204 of 204 tests passed with a fake LLM. Frozen files are unchanged. A search of files Git could upload did not find the API key.

**Live check on the research database (a few hand-picked questions, not a benchmark):** top five products by revenue in October 2011, November 2011 revenue (£1,443,722.01) and November 2011 returned units (8,831) matched known figures; monthly sales and best customer returned answers that were not independently verified; stock, delete and system-table requests abstained. One request hit the free rate limit (HTTP 429) after about 16 calls; a call succeeded shortly afterwards.

**Not done yet:** No clarification questions, calibration, offline fallback, benchmark or website panel. Ambiguous terms are only reported.

## Upgrade Phase 4: clarification and abstention — 2026-11-30

**Done:** Added `ambiguity_glossary.json`, `clarify.py`, `conformal.py`, `uncertainty.py`, `offline.py`, `label_calibration.py` and `calibrate.py` in `src/nlq/`; rewrote `engine.py` and `cli.py`; added `data/nlq_calibration.jsonl` (40 AI-drafted questions, answers empty) and `tests/test_nlq_clarify.py`.

**Live check (six hand-picked questions, not a benchmark):** follow-up questions for "best customer", "last month" and "lanterns" worked; a stock question was refused without an AI call; "How did the lights do?" was answered without asking because only one detector flagged it. A clear question used 4 AI calls. Offline mode was checked on the research database; the "most orders" and "fewer than 10 units" choices are not available offline.

**Not done yet:** Calibration (waits for the team's answers), benchmark, website panel and documents.

## Upgrade Phase 5: benchmark built, not yet run — 2026-12-01

**Done:** Added `make_benchmark.py`, `benchmark.py`, `cache.py`, `evaluate.py` and `review_benchmark.py` in `src/nlq/`, `data/nlq_benchmark.jsonl` and `tests/test_nlq_benchmark.py`.

**Checked:** All correct queries run. Evaluation tested with a fake AI, and live on two questions that are not in the benchmark.

**Not done:** No benchmark results exist. The team still has to label the 40 calibration questions, calibrate, verify the 68 benchmark questions and run `python src/nlq/evaluate.py`.

## Upgrade: first calibration run — 2026-12-01

**Result:** q_hat = 1.0 from 40 labelled questions (28 scored 0, 12 scored 1), `gemini-3.5-flash-lite`, 3 runs. The labels and result are kept in `data/nlq_calibration_first_run.jsonl` and `data/nlq_threshold_first_run.json`.

**Review:** In the 12 questions scored 1, a column in the saved label was never chosen by the model. Several of those labels break the written labelling rules, with "invoice number" and "product name" apparently exchanged. The AI assistant saw the model's choices while checking this and told the team which questions to recheck. Any later labels were therefore changed after seeing a result, and this must be stated with the final number.

## Admin features and login on reload — 2026-12-01

**Done:** Added `frontend/src/components/app/AdminData.tsx`; updated `AdminApp.tsx`, `App.tsx`, `AuthPage.tsx`, `lib/api.ts`, `src/api.py`, `src/app_store.py` and `tests/test_web_app.py`.

**Checked:** 41 of 41 web app tests passed, the website type-checked and built, and 20 of 20 browser checks passed on a throwaway copy of the app. The real accounts were not touched.

## Admin activity database — 2026-12-01

**Done:** Added the views, the endpoints `/api/admin/database/{activity|owners}` with CSV export, and `frontend/src/components/app/AdminDatabase.tsx`.

**Checked:** 44 of 44 web app tests passed, the website built, and 25 of 25 browser checks passed on a throwaway copy of the app.

## Terminal menu for the activity database — 2026-12-01

**Done:** Added `src/view_database.py` (15 numbered options, read-only, no passwords or tokens) and `tests/test_view_database.py`.

**Checked:** 4 of 4 new tests passed, and the menu ran on the real database.
