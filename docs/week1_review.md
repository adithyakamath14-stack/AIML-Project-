# Week 1 review (New Days 1-7)

Written on New Day 7 (2026-11-18). Compares what DAYWISE_PLAN_v2 asked for with what exists, and lists what is weak.

## 1. "Week 1 done when" (from the plan)

| Requirement | Status | Evidence |
|---|---|---|
| `kirana.db` queries return sensible numbers | **Done** | `python db/sanity_checks.py`: every check passes. Revenue (19,282,677.72) and the top-5 products match numbers computed independently in pandas from the CSV. All 7 query types have a working example query, the slowest takes about 0.3 s. |
| About 300 questions with balanced classes | **Done** | 300 questions: SQL 105, GENERAL 105, CLARIFY 90 (35% / 35% / 30%). |
| Zero family leakage | **Done** | `python src/check_dataset.py` -> "ZERO FAMILY LEAKAGE" passes. 108 families, each in exactly one split. |
| Guidelines and schema docs exist | **Done** | `docs/annotation_guidelines.md`, `docs/schema.md`, `docs/query_types.md`, plus `cleaning_log.md`, `decisions.md`, `progress_log.md`. |

## 2. Day by day

| Day | Planned | Actual |
|---|---|---|
| 1 | Audit and tidy | Done. Forecasting work parked in `archive/forecasting/`. Nothing deleted. |
| 2 | `clean_data.py`, returns set | Done. `dataset/online_retail_cleaned.csv` (1,002,069 sales rows), `dataset/returns.csv` (16,842), `docs/cleaning_log.md` with row counts for every step. |
| 3 | Build database | Built before Day 1 (the plan's first-task instruction); verified on Day 3 and a slow query fixed with an index (11 s -> 0.06 s). |
| 4 | Question scope, synonym dictionary | Done. `docs/query_types.md`, `src/synonyms.json`. |
| 5 | Guidelines + 100 questions | Done. Also added "changing data" as an unsupported topic. |
| 6 | Grow to about 300 questions | Done, **plus Kannada** (added by the user). 4 near-duplicate family pairs merged. |
| 7 | Splits and checks | Done. `src/make_splits.py`, `src/check_dataset.py`, `data/splits/`. |

## 3. What exists now

- **Data:** original Excel (untouched), cleaned sales (1,002,069), returns (16,842), `kirana.db` (products 4,888; 25 months, Dec 2009 to Dec 2011).
- **Questions:** 300 in `data/questions.csv`; English 156 (52%), Hinglish 79 (26%), Kannada 65 (22%). Splits: train 180 / validation 60 / test 60 questions (66 / 21 / 21 families).
- **Scripts you can re-run:** `src/clean_data.py`, `db/build_db.py`, `db/sanity_checks.py`, `src/make_splits.py`, `src/check_dataset.py`.
- **Not yet installed** (Day 8): `sentence-transformers`, `rapidfuzz`, `sqlglot`. `streamlit` is only needed on Day 23.

## 4. Weak points (ranked by how much they matter)

1. **No human has reviewed any label.** The questions and the labels were written by an AI assistant. The Kannada and Hinglish wording also needs a native speaker. Day 10 needs a **second human annotator** for Cohen's kappa, so someone must be chosen now.
2. **The split has holes** (small dataset, families cannot be cut):
   - `returns_summary` has only 2 training questions (6 in validation, 3 in test).
   - `top_customers` has no validation question.
   - `unsupported_period`, `greeting`, `help` and `thanks` are each missing from validation or test.
   - The hard-case group `stock_word` is entirely in test (0 in train); `partial_match` is entirely in validation.
   - Cause: those groups have only 1 to 4 families, and a family cannot be divided. The seed search (200 tries) could not avoid it. Regenerating after the dataset grows (Day 9) should fix most of this.
3. **Thin hard-case groups:** SQL without obvious keywords (2 questions in 2 families), SQL using the word "stock" (3 in 1 family), partial match (2 in 1 family). The plan wants real hard cases. Days 8-9 should add many more (at least 6 families each).
4. **English is only 52%.** Aim for about 60% by Day 9.
5. **Embedding model:** `all-MiniLM-L6-v2` is English-focused, so Hinglish and Kannada in Latin letters will probably do worse. Day 12 reports results per language. A multilingual model would change the plan, so it needs your decision.
6. **The dictionary evidence is circular.** It recognises all 39 unsupported-topic questions, but the same assistant wrote both, and one phrase was added after a miss. It says nothing about new questions.
7. **Data limits (state in the report):** UK online wholesale retailer, not a kirana store; "today" is fixed at 2011-12-09; 1-hour cancellation rule is an assumption; no stock, cost, supplier or category data; customers are anonymous IDs.

## 5. Decisions waiting for you
1. **Who is the second annotator** for Day 10, and who reviews the Kannada and Hinglish rows?
2. **Split sizes.** I used 60 / 20 / 20 (not the old 70 / 15 / 15) because a 15% test set would be only 45 questions. OK?
3. **Multilingual embedding model** (Day 12): decide after the per-language results.

## 6. Test-set rule
The test split (60 questions) must not be used for tuning or choosing models until Day 26. `check_dataset.py` prints only label **counts** for it, never questions or model results. `split_manifest.json` stores a hash of `splits.csv`, so the checker notices if the split file changes. Regenerating the splits (`make_splits.py --force`) changes the test set, so do it only when the dataset grows.

---

**Update on New Day 9:** the dataset was grown to 765 questions and the splits regenerated (train 460 / validation 152 / test 153). The holes in section 4 (item 2) are fixed: no required kind is missing from any split, and every query type has at least 19 training questions. Items 1, 4 (English now 70%), 5 and 6 still stand. See the Day 9 entries in `docs/decisions.md` and `docs/progress_log.md`.