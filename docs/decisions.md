# Decisions Log

Every cleaning and modelling decision, with a one-line reason. This feeds the report.

## Data cleaning (rules first written in `src/preprocess.py`, now in `src/clean_data.py`)

**Current script and numbers:** see `docs/cleaning_log.md`, which `src/clean_data.py` regenerates on every run. The table below is the first version of the rules (numbered as in `preprocess.py`) and explains the reasons. The step numbers in `cleaning_log.md` differ, because New Day 2 changed cancelled invoices from "dropped" to "moved to a returns set".

First version: input 1,067,371 rows, output 1,002,069 sales rows (93.9% kept).
Rules are applied in this order, so each count is what that rule removed after the earlier ones.

| # | Rule | Rows removed | Reason |
|---|---|---:|---|
| 1 | Drop exact duplicate rows (keep first) | 34,335 | 22,844 of these fall in 1-9 Dec 2010, where the two Excel sheets overlap. Keeping both copies would double-count those sales. The other ~11,500 are spread evenly over the other months. |
| 2 | Drop sales cancelled within 1 hour | 1,145 | A sale whose exact quantity is cancelled by the same customer for the same product within 1 hour is a mistaken or abandoned order, not real demand. Added after EDA showed one such order (80,995 units) made a product look like a top seller. |
| 3 | Drop cancelled invoices (Invoice starts with "C") | 19,104 | A cancellation is not a sale, so it is not demand. |
| 4 | Drop Quantity <= 0 | 3,393 | Returns, write-offs and stock adjustments are not sales. |
| 5 | Drop Price <= 0 | 2,626 | Free items and adjustments ("damaged", "check", "found"). It also removes every row with a missing Description. |
| 6 | Keep only StockCodes that start with 5 digits | 4,699 | Real products have codes like 85123A. POST, DOT, M, D, BANK CHARGES, TEST001 and similar are fees or adjustments. |

Counts in this table are from the actual run.

### Decisions on things we did NOT remove
- **Missing Customer ID (226,546 rows left):** kept. Demand forecasting counts units sold, so who bought them does not matter.
- **Description:** no rule needed. Rule 5 already removed every row with a missing one.
- **Later returns:** a sale cancelled more than 1 hour later (days or weeks) is kept. The customer really bought it, so that demand was real.

### Why the 1-hour window in rule 2 (tested on the data)
| Window | Sales removed |
|---|---:|
| 1 hour | 1,145 |
| 1 day | 1,526 |
| 7 days | 2,979 |
| 30 days | 5,457 |
| any time | 12,347 |

The two huge orders (invoice 581483: 80,995 units; invoice 541431: 74,215 units) were each cancelled 12-16 minutes later, so a 1-hour window catches them. Longer windows increasingly remove genuine sales that were returned later. **The 1-hour window is an assumption we chose, not a fact from the data.**

### Known weaknesses (be ready to explain these)
- **Rule 1 may remove a few genuine repeats.** About 11,500 duplicates are outside the sheet overlap. They could be the same item scanned twice on one invoice. We accept losing about 1% of rows for a simple, defensible rule.
- **Rule 6 also removes about 258 rows of `DCGS...` dotcom-shop items and `gift_...` vouchers.** They are tiny in volume and not regular stock.
- **Rule 2 only catches exact-quantity cancellations.** A sale that is partly cancelled, or cancelled by a different customer ID, is not removed.
- **History:** we first decided to keep the two huge orders. EDA showed that product 23843 (100% of its units from one cancelled order) and product 23166 (95%) ranked in the top 10 by revenue only because of them, so we reversed that decision and added rule 2.

## Project direction change (PROJECT_PLAN_v2.md)

The project switched from demand forecasting to **schema-aware natural-language query routing with calibrated deferral**. Forecasting, features, baselines and the weekly table were parked in `archive/forecasting/` (nothing deleted; their decisions are in `archive/forecasting/decisions_forecasting.md`).

**Still used from Days 1-3:** the data cleaning (rules above), the cleaned CSV, and the EDA notebook as a description of what the database contains.

**One change to the cleaning:** cancelled invoices are no longer just dropped. They go into a separate `returns` table (plan section 5).

## Database (`db/build_db.py`)

| Decision | Choice | Reason |
|---|---|---|
| Tables | `products`, `sales`, `returns` (+ view `sales_revenue`) | As in the plan. No stock-level table, because the data has none. |
| `sales` | Exactly the cleaned rows from `src/preprocess.py` (1,002,069) | One cleaning pipeline, one set of rules. |
| `returns` | Cancelled invoices, de-duplicated, real products, price > 0, quantity stored as a positive number | Kept as data for `returns_summary` questions. Easier to answer "units returned". |
| Orders cancelled within 1 hour | Removed from BOTH `sales` and `returns` | Dropping only the sale left a return with no sale: the 80,995-unit cancellation appeared in `returns` while its order was missing from `sales`. Found by checking, fixed by applying the same pairing rule to returns (1,072 rows). |
| Safety | Built in a temp file and moved in place; refuses to overwrite without `--rebuild`; verified by reopening read-only (`mode=ro`, `PRAGMA query_only`) | A write attempt is refused ("attempt to write a readonly database"). |

Checks run at build time: row counts match the source, no sale or return refers to an unknown product, the database refuses writes, and total revenue (19,282,678) and the top-5 products match the earlier EDA.

### Things to be ready to explain
- The returns rule is a heuristic: a return cannot be linked to its original sale, because the data has no such link.
- The 1-hour window is an assumption (see the cleaning section).

## New Day 2: `src/clean_data.py` (returns set instead of dropping)

| Decision | Choice | Reason |
|---|---|---|
| Cancelled invoices and negative quantities | Moved to `dataset/returns.csv`, not dropped | Required by PROJECT_PLAN_v2 (returns are data for `returns_summary` questions). |
| Split happens AFTER removing duplicates, BEFORE the other filters | Sales and returns each get the price, description, product-code and 1-hour rules | Keeps both outputs clean in the same way. |
| Negative quantities that are not on a "C" invoice (3,393 rows) | Removed by the "Price <= 0" step | Every one of them has price 0: these are stock write-offs ("damaged", "check", "found"), not customer returns. Verified in the run: the price step removed exactly 3,393 rows from the returns set. |
| "C" invoice with a positive quantity (1 row) | Removed | A cancellation with a positive quantity is a data error. |
| Return quantity | Stored as a positive number of units returned | Easier to read ("units returned"), and the database requires quantity > 0. |
| Orders cancelled within 1 hour | Both the sale and its cancellation are removed | Unchanged from before, but now the pairing logic lives only in `clean_data.py` (it used to be duplicated in `build_db.py`). |
| Output location | `dataset/online_retail_cleaned.csv`, `dataset/returns.csv` | File names from PROJECT_PLAN_v2 section 11. |
| Customer ID | Written as whole numbers (empty stays empty) | The CSV used to show 13085.0. |

**Regression check:** the new sales file is identical, row by row, to the old `cleaned_data.csv` (1,002,069 rows), and the returns equal those already in the database (16,842 rows). So moving to a returns set changed no results.

**File tidy:** `data/raw/combined_raw.csv` was a byte-for-byte copy of `dataset/online_retail_combined.csv`, so it was moved to `archive/duplicates/`. The old `preprocess.py` and `cleaned_data.csv` were moved to `archive/superseded/`, because they are replaced by `clean_data.py` and `online_retail_cleaned.csv`. Nothing was deleted.

## New Day 3: database checks (`db/sanity_checks.py`)

| Decision | Choice | Reason |
|---|---|---|
| Sanity checks | A re-runnable script that opens the database read-only and compares it with the CSVs using pandas (not SQL) | An independent check: row counts, total revenue (19,282,677.72) and the top-5 products all match. |
| Example queries | One per planned query type, run against the database | Proves the schema can answer all 7 question types before we build templates. These are not the final Day 20 templates. |
| Index | Replaced the plain index on `sales(stock_code)` with `sales(stock_code, invoice_date)` | The "slow or unsold products" query took 6.6-11.4 s. Tested on a copy first: 39 ms with the new index, identical answer. A slow query would hit the Day 20 timeout and make the demo hang. |
| Speed check | The sanity script fails if any example query takes 1 second or more | Stops a slow query from slipping back in. Slowest now: 316 ms. |

**Open decision (Day 4):** the column `stock_code` contains the word "stock". Options: (a) keep the name from the plan and have the synonym dictionary treat "stock" alone as an unsupported concept (matching `stock_code` only for "stock code" / "item code"); (b) rename the column to `product_code`. Recommendation: (a). It matches PROJECT_PLAN_v2, and "stock" is exactly the kind of word where plain keyword matching fails, which is what the schema-aware method is meant to handle. Not changed yet.

## New Day 4: question scope (`docs/query_types.md`, `src/synonyms.json`)

| Decision | Choice | Reason |
|---|---|---|
| Column name `stock_code` | Kept (user decision) | Matches PROJECT_PLAN_v2. The word "stock" is handled in the dictionary instead. |
| Word "stock" | Bare "stock", "stock left", "in stock" = unsupported stock level. "stock code" = the column. "dead stock", "slow moving stock" = supported (slow/unsold products) | Stops a naive matcher from rating "how much stock is left?" as well grounded. Tested on four example questions. |
| Relative periods ("last month", "today") | Resolved against 2011-12-09, the last day of data | The real current date would return empty results. The answer always shows the resolved period. Stated as a limitation. |
| Missing slots | `top_n` = 5 (max 20); period = all data, except type 4 = last 90 days; month without a year = most recent occurrence | Simple, explainable defaults. Type 4 uses 90 days because only 15 products never sold over all time, and listing 5 of about 1,950 unsold products in a month means nothing. |
| Extra slots beyond the plan | `granularity` (type 5), `metric` (type 1) | Each belongs to one query type and the plan's 3 slots could not describe them. |
| Product matching | Whole words only, never substrings | The real product names make substring matching unsafe: "rice" is in "PRICE'S", "dal" in "SANDALWOOD". |
| Grocery products ("sugar", "rice", "atta") | Treated as "product not found" -> CLARIFY | The catalogue is UK gift items. Only a few gift items contain "sugar" (for example a sugar bowl). Product matching must be on whole words. |
| Ambiguous words ("sales", "cost", "kamai", "kal", "order", "best", "recent") | Not resolved by the dictionary; listed as ambiguity cues | They feed the deferral model (Day 16). |
| "Answerable but no template" questions | CLARIFY with note `no_template` | **Proposal, awaiting confirmation.** Alternative: add more templates (costs time). |

**Dictionary checks (run on 2026-11-17):** valid JSON; every mapped table and column exists in `kirana.db`; no phrase belongs to two concepts; all phrases are lowercase ASCII; 428 distinct phrases (177 schema words, 242 unsupported-topic words, 9 supported "stock" phrases). The checks were run as a one-off script, not saved as a file. The reusable tests come with `schema_grounding.py` on Day 15.

**Honesty notes:**
- The Hinglish entries were written by the team without outside review. They should be extended and reviewed as questions are collected.
- The spot-check that matches phrases is only a demonstration of the rules. The real grounding score is Day 15.

## New Day 5: annotation guidelines and the first 100 questions

| Decision | Choice | Reason |
|---|---|---|
| Labelling procedure | 3 questions in order: needs shop data? (no = GENERAL), answerable by one of 7 types with defaults? (yes = SQL), otherwise CLARIFY with a reason | Two people can follow it and reach the same label. 11 tie-break rules cover the hard cases. |
| CLARIFY reasons | `unsupported`, `ambiguous`, `no_template`, `product_not_found`, `write_request` (in `notes` as `sub=`) | Lets us report results per subset on Day 26 (ambiguous, schema mismatch, ...). |
| Write requests ("delete all sales") | CLARIFY with `sub=write_request`, `topic=data_modification` | Not a 4th route (the plan has 3). Never run; the SQL validator on Day 20 blocks them as well. Also added to `docs/query_types.md` and `src/synonyms.json` (the dictionary now has 14 unsupported concepts and 457 phrases). |
| `no_template` questions | CLARIFY (user confirmed) | The columns exist but none of the 7 types fits. |
| Vague words ("best", "good", "recently", "doing well") | CLARIFY `ambiguous` | The system cannot guess the metric or period. But "best selling" = by units is SQL, and a missing period/count is SQL (defaults apply). |
| Extra slots (`top_n`, `metric`, `granularity`) | Stored in `notes` as `key=value` | Keeps the CSV columns exactly as in PROJECT_PLAN_v2. Easy to parse for the slot evaluation. |
| `period` format | `start\|end`, start included, end excluded, relative words resolved against 2011-12-09 | One format for every slot and for the SQL templates. |
| Families | 44 families of 2-3 questions each, assigned from the start | Day 7 splits by family, so paraphrases never cross train/validation/test. |
| Annotator | `claude_draft`; every row has `src=ai_draft` | The questions were written by an AI assistant, not shopkeepers. This must stay visible. |

### What the first 100 contain
- **Routes:** SQL 35, GENERAL 35, CLARIFY 30. **Query types:** top_products 8, total_revenue 7, product_sales 7, slow_or_unsold 4, sales_by_period 4, returns_summary 3, top_customers 2.
- **Hard cases:** GENERAL containing database words 16 (`db_words`), CLARIFY that sounds like SQL 18 (`sounds_sql`), SQL without obvious keywords 2, SQL using the word stock 2, vague 8. Typo rows: 3.
- **Language:** 61 English, 39 Hinglish (39%).
- Product names are real products from the database. The "product not found" examples (basmati rice, atta) were checked: no product contains those words.

### Checks run (one-off script, not saved; the saved `src/check_dataset.py` is Day 7)
Exact columns; unique ids; no duplicate questions; every SQL row has a valid type; non-SQL rows have empty `query_type`, `period` and `product`; product codes exist in the database; periods valid; notes tokens follow the guidelines; each family has one route and (for SQL) one query type; no near-duplicates (similarity above 0.85) across families. **All passed.**

### Honest limitations (put these in the report)
- **Circular check:** the dictionary recognised the unsupported topic in 18 of 18 CLARIFY rows, with no false alarms on the 35 SQL rows. But the same assistant wrote the dictionary and the questions, so this does NOT show the dictionary generalises to new questions.
- **Hinglish is 39%**, higher than "mostly English with some Hinglish". Day 6 should add English questions, or Hinglish becomes the main subset.
- **Unreviewed labels.** A human must review all 100 rows. Labels likely to be argued: Q002 "What moved the fastest" (no keywords), Q004 "earned the most money" (revenue vs profit), Q025/Q026 "dead stock" (advice or SQL?), Q089-Q092 "best one / doing well" (ambiguous or SQL by default), Q072 "How many packets of sugar are left?" (12 products contain the word sugar, e.g. sugar bowls).
- **Coverage gaps (planned for Day 6):** few `top_customers` (2), `returns_summary` (3), `no_template` (2) and `product_not_found` (2) questions; no unsupported-period questions (quarters, seasons), no missing-product questions, no cost-price, location, discount or staff questions.

## New Day 6: grow to 300 questions, add Kannada

| Decision | Choice | Reason |
|---|---|---|
| Kannada | Added as a third language, **written in Latin letters** (user chose this over Kannada script) | The way most people type on a phone, the same whole-word dictionary and TF-IDF work on it, and it matches how we treat Hinglish. Kannada script is not supported (stated as a limitation). |
| Kannada quality | Written by an AI assistant, **not by a native speaker; unreviewed** | Every Kannada row has `lang=kannada` so the team can filter and review it. This is also stated in the dictionary, the guidelines and the report limitations. |
| Dictionary | Added a `kannada` list to every concept (dictionary now 615 phrases; Kannada 140+). Added 2 Kannada ambiguous words: "bele" (price or lentils) and "eshtu" (how many or how much) | Same rules as English and Hinglish: whole words, longest phrase wins, no phrase in two concepts (checked, none). |
| Existing rows | The first 100 questions and their IDs are unchanged. New rows are Q101-Q300, and the new members of old families keep their family ids | Reviewers can keep working from the same IDs. |
| Template questions | 4 rows flagged `src=template` (same sentence, different product and period). They share one family | PROJECT_PLAN_v2 requires template-made questions to be flagged. Sharing a family stops them landing on both sides of a split. |
| Near-duplicates | Pairs with similarity above 0.85 across families were **merged into one family** (4 groups; 112 -> 108 families) | A family that is too big costs a little variety. One that is too small leaks. Rule added to the guidelines. |
| New CLARIFY reason | `unsupported_period` (quarters, seasons, weekends) | The scope document says such time phrases cannot be parsed; they needed a label. |
| New hard-case tag | `hard=partial_match` ("bottles of shampoo": bottles exist, shampoo does not) | A real trap for product matching on Day 19. |
| Dictionary gap found | "Increase all prices" was not recognised as a write request | Fixed (English and Kannada). It was found by running the questions through the dictionary. |

### The 300 questions
- **Routes:** SQL 105, GENERAL 105, CLARIFY 90 (35% / 35% / 30%, as planned).
- **Query types:** top_products 20, product_sales 20, total_revenue 16, slow_or_unsold 14, sales_by_period 13, top_customers 11, returns_summary 11.
- **CLARIFY reasons:** unsupported 31, ambiguous 25, no_template 13, product_not_found 9, write_request 8, unsupported_period 4.
- **GENERAL kinds:** definition 48, advice 19, out_of_scope 18, greeting 7, help 7, thanks 6.
- **Languages:** English 156 (52%), Hinglish 79 (26%), Kannada 65 (22%).
- **Hard cases:** GENERAL with database words 53, CLARIFY that sounds like SQL 39, vague 25, SQL using the word stock 3, SQL without obvious keywords 2, partial match 2. Typo rows 8, template rows 4.
- **Families:** 108, sizes 1 to 7, mean 2.8.

### Checks run (one-off script, saved version is Day 7's `src/check_dataset.py`)
Exact columns; unique ids; no duplicate questions; valid query types, periods and notes tokens; product codes exist in the database; **the product named in each question matches its product code**; template rows share one family; each family has one route and one query type; no near-duplicates across families. All pass.

### Honest limitations (report)
- **English is only 52%.** The plan says "mostly English with some Hinglish". With Kannada added, English, Hinglish and Kannada are all large subsets. Days 8-9 should add English questions to bring English to about 60%.
- **Two hard-case groups are thin:** SQL without obvious keywords (2) and SQL using the word stock (3). The plan wants these as hard cases, so Days 8-9 should add more.
- **The dictionary check is circular.** It recognised the unsupported topic in 39 of 39 CLARIFY rows, and found no false alarm on 105 SQL rows. But the same assistant wrote the dictionary and the questions, and one Kannada phrase was added after the check showed a miss. This says the dictionary matches this data, not that it generalises.
- **`all-MiniLM-L6-v2` is trained mostly on English.** Hinglish and Kannada in Latin letters will probably embed poorly. Report results per language (Day 12) and do not assume.
- **Labels are still unreviewed by a human**, and the Hinglish and Kannada wording needs a native speaker.
- Labels most likely to be argued among the new rows: "How many products do I sell?" (`no_template`, or answerable as a count), "Is it going up?" and "What about the previous one?" (`ambiguous`), "Should I offer a discount on slow items?" (general advice or shop data?), "Which customers bought the most last month?" (SQL by default, or ambiguous?).

## New Day 7: splits and the dataset checker (`src/make_splits.py`, `src/check_dataset.py`)

| Decision | Choice | Reason |
|---|---|---|
| Split sizes | 60% train / 20% validation / 20% test (180 / 60 / 60 questions) | The old project used 70/15/15, but with 300 questions a 15% test set is only 45 questions: too few to report Hinglish, Kannada or ambiguous questions separately. Validation also has to train the deferral model. Regenerate when the dataset grows (Day 9). |
| What gets split | Whole families, never single questions | Paraphrases, Hinglish and Kannada versions of one question must not sit in both train and test. |
| Method | scikit-learn `StratifiedGroupKFold` (5 folds): fold 0 = test, fold 1 = validation, folds 2-4 = train; 200 random seeds tried, the most balanced kept | The folds keep families together and spread the question kinds. Balance is judged from labels only (route, language, kind of question), never from model results. |
| Balance score | Count deviation over route, language and kind of question, plus a penalty of 1 for every kind with at least 3 families that is missing from a split | Stops a whole kind of question vanishing from validation or test. |
| Stored format | `data/splits/splits.csv` = `id, family_id, split` only, plus `split_manifest.json` (seed, sizes, hash) | Ids only, so fixing a label in `questions.csv` never makes the splits stale. The manifest hash lets the checker notice if the split file is edited. |
| Overwriting | `make_splits.py` refuses to overwrite unless `--force` | Replacing the splits changes the test set. |
| Test-set safety | The checker prints only label counts for test | Keeps the "test untouched until Day 26" rule. |
| Regeneration | The splits were generated twice on Day 7, the second time after I added the missing-kind penalty. The test set was never used, only its label counts were viewed | Same best seed (32) came out both times. |

### Result
Train 180 questions / 66 families, validation 60 / 21, test 60 / 21. Imbalance score 1.236 = 0.236 + 1 required kind still missing from a split (`top_customers` has no validation question). 200 seeds could not fix it. `check_dataset.py`: all checks pass, **zero family leakage**.

### Known weaknesses of this split (also in `docs/week1_review.md`)
- `returns_summary`: 2 train / 6 validation / 3 test questions. `top_customers`: 9 / 0 / 2.
- `stock_word` hard cases are all in test (0 in train); `partial_match` all in validation.
- No example of `unsupported_period`, `greeting`, `help` (validation) or `unsupported_period`, `greeting`, `thanks` (test).
- Cause: these kinds have 1 to 4 families, and a family cannot be divided. More families (Day 9) are the real fix, not a cleverer split.

### The checker (`src/check_dataset.py`)
It is the saved version of the one-off validation from Days 5-6, now also covering the splits. Sections: format, labelling rules (including that the product named in a question matches its code), families and near-duplicates, splits and leakage, balance report, dictionary coverage. A weak hint word (such as "clear" or "kharidi") is no longer counted as a false alarm: 0 SQL questions are flagged by a strong phrase, 3 contain only a weak word.

## New Day 8: libraries and growing the dataset to 502 questions

### Environment (`requirements.txt`, `src/verify_environment.py`)
| Decision | Choice | Reason |
|---|---|---|
| Installed | `sentence-transformers` 6.3.0 (with `torch` 2.15.0, CPU build), `rapidfuzz` 3.14.6, `sqlglot` 30.33.0. Already present: scikit-learn 1.9.1, matplotlib, seaborn, pandas, numpy | The libraries the plan lists for Day 8. |
| Verified | Each library does one real job (see `python src/verify_environment.py`): TF-IDF + logistic regression trains, rapidfuzz matches a product name, sqlglot tells SELECT from DROP and finds 2 statements in `a; b`, a chart is written, the embedding model downloads and encodes, and the database opens read-only | Importing a library does not prove it works. |
| `requirements.txt` | Pinned versions of what is installed | Teammates can rebuild the same environment. Streamlit is not installed yet (Day 23). |
| Embedding model | `all-MiniLM-L6-v2` (384 numbers per question), downloaded once from Hugging Face | Plan model C. Only public model files are downloaded. |

### Findings for later days (from the checks, not yet validated results)
- **rapidfuzz traps for Day 19 (product matching).** (1) It compares upper and lower case literally unless `processor=utils.default_process` is passed, so "regency cake stand" matched the wrong product. (2) The default scorer `WRatio` rewards substrings: "atta" matched "WOODEN REGATTA BUNTING" and "rice" matched "PRICE'S" at about 90. `token_set_ratio` gives 100 for "sugar" and "milk" (a word inside a longer name). In a small test of 8 real and 7 absent product phrases, plain `fuzz.ratio` found the right product 8 of 8 times and scored absent products at most 59 (real matches 81 or more). It needs a candidate phrase cut out of the question first. **Starting point for Day 19:** whole-word candidates from the question, `fuzz.ratio` with `default_process`, a threshold near 70, to be tuned on validation data only.
- **MiniLM is weaker across languages (smoke test on 180 training questions, test split not read).** Mean cosine similarity of the same question in two languages vs unrelated questions: English-English 0.570 vs 0.193 (gap 0.38); English-Hinglish 0.275 vs 0.114 (gap 0.16); English-Kannada 0.243 vs 0.090 (gap 0.15); Hinglish-Kannada 0.438 vs 0.346 (gap 0.09). Hinglish and Kannada look similar to each other even when unrelated, so an embedding classifier may partly learn the language. **A hypothesis for Day 12, not a result.** A multilingual model is an option, but it changes the plan, so it is the user's decision after the per-language results.
- **The Day 4 "bare stock" rule is too crude.** 6 new SQL questions use "stock" in supported ways ("What is my best selling stock?", "Which stock has not sold in the last 30 days?", "Jo stock nahi bik raha woh dikhao") and a strong unsupported phrase flags all 6. This is what the hard cases are for. **Not patched, on purpose:** decide on Day 15 (for example, treat bare "stock" as a weak hint that needs a level word such as "left", "level" or "available"), or let the deferral model learn it.

### Dataset: 300 -> 502 questions (the first 300 rows are unchanged)
| Decision | Choice | Reason |
|---|---|---|
| Aim of the 202 new questions | Raise English, add families for the thin hard-case groups, add families for the question kinds missing from the splits | Weak points listed in `docs/week1_review.md`. |
| Language mix | English 322 (64%), Hinglish 111 (22%), Kannada 69 (14%) | English was 52%. Only 4 new Kannada rows, since each needs a native-speaker review. |
| Hard cases, now 7 or 8 families each | `no_keywords` 14 questions (8 families), `stock_word` 15 (7), `partial_match` 11 (8) | Plan wants real hard cases; each group had only 1 or 2 families. |
| Splits | **Not regenerated** (Day 9, once the dataset is final) | `check_dataset.py` now warns instead of failing while the splits are out of date. |
| Checker: near-duplicates | Fail only when the near-identical pair has the **same label**; different labels = a "minimal pair", listed and kept | Same-label twins in train and test inflate a score; different-label twins cannot. One same-label pair was merged (F144 into F015). |
| Checker: template rule | A family that contains a template question may contain only template questions (was: all template rows in one family) | Two template sentence patterns now exist, each in its own family. |
| Checker: speed | Uses `rapidfuzz` for the near-duplicate scan (1.7 s instead of 16 s), with the old method as a fallback | Needed for 700 to 900 questions. |

### The 502 questions
- **Routes:** SQL 177, GENERAL 175, CLARIFY 150 (35% / 35% / 30%).
- **Query types:** top_products 33, product_sales 33, total_revenue 26, slow_or_unsold 24, returns_summary 21, sales_by_period 20, top_customers 20.
- **CLARIFY reasons:** unsupported 39, ambiguous 39, product_not_found 23, no_template 21, unsupported_period 16, write_request 12.
- **GENERAL kinds:** definition 72, advice 37, out_of_scope 34, greeting 11, help 11, thanks 10.
- **Hard cases:** db_words 83, sounds_sql 51, vague 39, stock_word 15, no_keywords 14, partial_match 11. Typo rows 8, template rows 8.
- **Families:** 204, sizes 1 to 8, mean 2.5.
- **Dictionary coverage (circular, same author):** unsupported topic recognised in English 26/27, Hinglish 15/15, Kannada 8/9. The 2 misses are city names ("Show sales for Mysuru"): no keyword exists, and listing every city would not scale.

### Still weak (for Day 9)
- Typo questions are only 8 (1.6%). Aim for about 5%.
- No human has reviewed any label; Kannada and Hinglish wording needs a native speaker.
- The splits are out of date (202 questions unassigned).

## New Day 9: finish the dataset (765 questions) and regenerate the splits

### The dataset
| Decision | Choice | Reason |
|---|---|---|
| Final size | **765 questions** (the plan allows 700 to 900) | Inside the range, and small enough for the team to review every Hinglish and Kannada row. |
| Route balance | SQL 273 (36%), GENERAL 267 (35%), CLARIFY 225 (29%) | Plan target about 35 / 35 / 30. |
| Typo questions | 30 new, hand-written, each a **member of an existing family that copies every label from the original question** (typos now 38 = 5.0%, was 1.6%) | Plan asks for typo variants. Copying labels in code means a typo cannot change a label by accident. |
| New families for sparse kinds | greeting, thanks and help (now 6+ families each), write requests, unsupported periods, returns, sales by period, top customers | The Day 7 split had holes because these kinds had only 4 to 8 families. |
| Hard cases | `no_keywords` 24, `stock_word` 20, `partial_match` 14 questions; `db_words` 128, `sounds_sql` 83, `vague` 54 | Three thin groups grew again; each now has 8 to 12 families. |
| Languages | English 532 (70%), Hinglish 150 (20%), Kannada 83 (11%) | Only 14 more Kannada rows: each needs a native-speaker review. |
| Near-duplicates | 6 more families merged into 6 existing ones (317 -> 311 families), by the rule "same label and near-identical wording = one family": same sentence with another period, and acronym questions ("What does MRP / ROI / MOQ mean?") | Prevents near-identical questions landing in both train and test. |
| Checker label | A near-duplicate pair counts as a "minimal pair" (allowed) when route, query type or the reason (`sub`) differs | "Bengaluru alli eshtu maaraata aaytu?" (unsupported city) and "Eerulli eshtu maaraata aaytu?" (onion, product not found) are different asks. The old label ignored the reason for CLARIFY. 3 minimal pairs are kept. |

### Final counts
- **Query types:** top_products 48, product_sales 47, total_revenue 40, slow_or_unsold 38, top_customers 35, returns_summary 34, sales_by_period 31.
- **CLARIFY reasons:** unsupported 65, ambiguous 54, product_not_found 34, no_template 32, unsupported_period 22, write_request 18.
- **GENERAL kinds:** definition 113, advice 58, out_of_scope 50, greeting 16, thanks 15, help 15.
- **Template rows:** 12 (3 sentence patterns, 3 families). **Families:** 311, size 1 to 9, mean 2.5.

### The splits (regenerated with `python src/make_splits.py --force`)
| | Train | Validation | Test |
|---|---:|---:|---:|
| Questions | 460 (60%) | 152 (20%) | 153 (20%) |
| Families | 187 | 63 | 61 |
| SQL / GENERAL / CLARIFY | 163 / 162 / 135 | 55 / 52 / 45 | 55 / 53 / 45 |
| English / Hinglish / Kannada | 322 / 90 / 48 | 105 / 29 / 18 | 105 / 31 / 17 |

- **Best seed 90, imbalance score 0.069 (Day 7: 1.236). No required kind of question is missing from any split** (Day 7: `top_customers` had none in validation, and `returns_summary` had 2 training questions). Every query type has at least 19 training questions.
- **Zero family leakage** (checked).
- **The Day 7 test set was discarded.** It had never been used for a model, so nothing was lost. **The new test set is untouched and stays untouched until Day 26.**
- **Do not run `make_splits.py --force` again once models are being trained (from Day 11).** It would change which questions are in the test set.

### Weaknesses that remain (put in the report)
- **Hard-case groups are tiny in the test split:** `no_keywords` 2, `partial_match` 2, `stock_word` 4 questions. A per-subset result on the test set for these cannot support a conclusion. For them, report results from the cross-validation folds over train + validation (Days 14 and 18), and say so.
- **Small language subsets in test:** Hinglish 31, Kannada 17 questions. Confidence intervals will be wide. Do not claim a difference when intervals overlap.
- **The dictionary is brittle (information only, same author for dictionary and questions):** it recognises the unsupported topic in English 41/53, Hinglish 19/21, Kannada 8/9. It misses typos ("proft", "suplies", "catagory", "Delet"), other wordings ("owe me money", "run out", "Mark all returns as resolved") and city names. It also wrongly flags 11 supported "stock" questions by a strong phrase. This is why a trained model is needed, and why Day 15 cannot rely on the dictionary alone.
- **No human has reviewed any label.** The questions and the labels were written by the same AI assistant (`annotator = claude_draft`). Kannada and Hinglish wording needs a native speaker.
- **English is 70%**, above the 60% target. Fine for "mostly English", but it means Hinglish and Kannada have little training data (90 and 48 training questions).

## New Day 10: inter-annotator agreement (prepared; waiting for a human second annotator)

**Status: NOT finished.** The plan's Day 10 needs a real second annotator. None has been named, and an AI assistant cannot be that person: it wrote the questions and would only measure its own consistency. So the tools are built and tested, but **no kappa has been measured and the dataset is not frozen.**

| Decision | Choice | Reason |
|---|---|---|
| Sample for the second annotator | 100 questions, **one per family**, 35 SQL / 35 GENERAL / 30 CLARIFY | Several questions from one family are near-copies, so agreement on them would look better than it is. |
| Language mix in the sample | 56 English / 23 Hinglish / 21 Kannada (deliberately more non-English than the dataset) | Each language needs about 20 rows to say anything. The overall kappa therefore describes this mix, and per-language numbers are reported too. |
| Which questions | Hard cases first (no_keywords 10, stock_word 5, partial_match 5, sounds_sql 9, vague 7, db_words 15), a spread over the 7 query types and every CLARIFY reason; no template questions; no question quoted in the guidelines | The annotator reads the guidelines, so a quoted example would give the answer away (46 such questions excluded). The plan wants hard cases, not only easy ones. No typo question made it into the sample. |
| Blinding | Shuffled order, codes A001 to A100 instead of ids, no labels or notes, key kept in `data/annotation/private/` | The annotator cannot look labels up in `questions.csv` by id. |
| What the annotator labels | `route` for every row, plus `query_type` for SQL rows; optional `unsure` and `comment`; `CANNOT_READ` for a language they cannot read | Matches the plan (route, and query type separately) and lets a non-Kannada reader skip those rows honestly. |
| Statistics | Cohen's kappa for the route (with a 95% bootstrap interval), per language, percent agreement, a confusion matrix, query-type kappa among rows both called SQL, agreement per hard-case group | Plan asks for kappa. A kappa alone hides prevalence effects, and a small sample needs an interval. |
| Disagreements | Written to `data/annotation/disagreements.csv` with empty `final_*` columns; resolved by the written rule, and the guidelines are rewritten if a rule was unclear | Plan: "resolve disagreements, finalize labels". |
| Freezing | `src/freeze_dataset.py` makes a read-only copy `data/frozen/v1/` with SHA-256 hashes. It **refuses** unless a real kappa report exists (not one made from a simulated sheet), the checker passes, and `--confirm-reviewed` is given. `check_dataset.py` fails if the files change after a freeze | Freezing unreviewed AI labels would make them look official. A frozen version is never overwritten; changes need version 2. |

### How the tools were tested
- `compute_kappa.py` on a **simulated** annotator (the true labels with 12% of routes flipped and 3 rows marked unreadable), written to a scratch folder and never to the project: 84 of 97 routes agreed (87%) and kappa came out 0.80, and a hand calculation from the confusion matrix gave 0.797. It also refuses an empty sheet. **These numbers are a test of the code, not a result.**
- `freeze_dataset.py` refuses (a) with no kappa report, (b) with a simulated report, (c) without `--confirm-reviewed`, (d) when the version exists; it freezes correctly in a scratch folder; and `check_dataset.py` then reports a change to `questions.csv` as a failure.
- A bug found and fixed during testing: both the sheet and `questions.csv` have a `question` column, so the merge failed.

### Honest limits
- The first annotator is the AI that wrote the questions. A disagreement shows an unclear rule or a label error, not proof that the human is wrong.
- About 100 questions give a wide kappa interval. Per-language and per-group numbers are smaller still.
- About 665 questions are outside the sample and remain unreviewed by any human.

## New Day 11: baselines A and B (`src/baselines.py`, report `docs/results_baselines_validation.md`)

**Provisional:** labels are still AI-written and unreviewed by a human (Day 10 is waiting for a second annotator). If labels change, re-run `python src/baselines.py`. It reproduces exactly (checked: two runs gave identical reports and predictions).

| Decision | Choice | Reason |
|---|---|---|
| Task | Stage 1 route only (SQL / GENERAL / CLARIFY) | Query type and slots are Day 19. |
| Model A: keyword rules | 7 ordered rules (greeting/help, definition or advice, unsupported topic or unparsable time, product not in catalogue, vague, schema words + a data cue, default GENERAL). Keyword lists come from `src/synonyms.json` | Plan model A. The first rule that fires decides. |
| How Model A was built | Refined by looking at mistakes on the **train** split only (74.1% -> 85.0% on train), then **frozen before the first validation run** | Looking at validation errors would turn it into tuning. I stopped while simple fixes such as plural product words were still possible. |
| Model B1 / B2 | TF-IDF + logistic regression. B1 = word 1-2 grams. B2 = word 1-2 grams + character 2-5 grams | Plan model B. Character n-grams cope with typos and with Hinglish and Kannada spelling variants, so both are reported. |
| Setting C of Model B | Chosen by 5-fold cross-validation on **train only**, grouped by family (both chose C = 100) | The validation split must stay a clean measurement. |
| Test split | Never loaded: `load_split()` refuses it | Rule: test untouched until Day 26. |
| Uncertainty | 95% intervals that resample whole **families** (2000 resamples), plus paired differences | Questions in one family are not independent; the plan says not to claim a difference when intervals overlap. |
| Costly vs lost errors | Reported separately: "non-SQL sent to SQL" and "SQL not sent to SQL" | Running SQL for a question that should not run is the dangerous mistake; the safety argument depends on it. |
| Saved | `models/model_B1_word_tfidf_lr.joblib`, `models/model_B2_word_char_tfidf_lr.joblib`, `data/results/baselines_validation_predictions.csv` | The predictions feed the calibration and deferral work (Days 13 to 18). |

### Results on validation (152 questions, 63 families)
| Model | Accuracy | Macro F1 (95% interval) | Non-SQL sent to SQL | SQL not sent to SQL |
|---|---:|---:|---:|---:|
| Majority class (floor) | 0.362 | 0.177 (0.13-0.22) | 97 of 97 | 0 of 55 |
| A: keyword rules | 0.822 | 0.817 (0.72-0.89) | 10 of 97 | 11 of 55 |
| B1: word TF-IDF + LR | 0.816 | 0.808 (0.73-0.87) | 10 of 97 | 7 of 55 |
| B2: word+char TF-IDF + LR | 0.842 | 0.837 (0.76-0.90) | 7 of 97 | 7 of 55 |

### What the numbers do and do not show
- **All three real models are far above the floor and indistinguishable from each other.** Every paired macro-F1 difference has an interval that includes zero (B1 minus A -0.010, interval -0.11 to +0.10; B2 minus A +0.019, -0.09 to +0.13; B2 minus B1 +0.029, -0.01 to +0.07). **No claim that one beats another is supported.**
- **Language (hint only: 105 / 29 / 18 validation questions).** English: B2 0.88 macro F1 vs A 0.79. Hinglish: A 0.89 vs B2 0.76. Kannada: A 0.82 vs B2 0.69 (B1 0.51). Model A may do better in Hinglish and Kannada because its dictionary contains those words, but the dictionary was written by the same assistant that wrote the questions, and Model B has only 90 Hinglish and 48 Kannada training questions.
- **Hard cases (small groups).** On `sounds_sql` (17) A scores 0.94 and B 0.59 to 0.65: keywords catch unsupported topics that a bag-of-words model confuses with SQL questions. On `vague` (11) and `no_keywords` (8) B is better. Groups under about 15 questions cannot support a conclusion.
- **The dangerous error is not rare:** 7 to 10 of the 97 questions that should not run SQL are sent to SQL (7% to 10%). Reducing that, at a cost in coverage, is what the deferral work is for.
- **An error pattern worth testing on Day 15:** B2 sends product questions that name a real product ("How many regency cakestand did we sell in November 2011?") to CLARIFY, probably because a product name looks like noise to a bag-of-words model. A schema-grounding feature (the name is found in the database) should fix this. That is a hypothesis, not a result.
- **Cross-validation on train gave lower macro F1 (0.74 to 0.77) than validation (0.81 to 0.84).** With 152 validation questions, a gap of this size is plausible noise; it is a reminder that the validation score is itself uncertain.

### Caveats (report)
- Unreviewed labels; small validation set (differences of a few points are noise).
- Model A's rules and its dictionary were written by the same assistant that wrote the questions, and a few dictionary phrases were added after seeing questions that are now in validation or test. Model A's score may be optimistic.
- Model B is uncalibrated: its confidence values are not reliable probabilities (Days 13 to 18).

## New Day 12: Model C, MiniLM embeddings + logistic regression (`src/baselines.py`, report `docs/results_baselines_validation.md`)

**Provisional:** labels are still AI-written and unreviewed (Day 10 waits for a human second annotator). Re-run `python src/baselines.py` if labels change.

| Decision | Choice | Reason |
|---|---|---|
| Model C | `all-MiniLM-L6-v2` (pretrained, not fine-tuned, 384 numbers per question) + logistic regression | Plan model C. Added to the same script and report as A and B, same splits, same metrics, same family-level intervals. |
| Caching | Embeddings stored in `data/cache/minilm_train_validation.npz`, keyed by question id and a hash of the text. A question whose text changes is re-embedded | Plan: "cache embeddings to disk". The hash means a label or wording fix cannot leave a stale vector behind. |
| Test split | Not embedded either: `embed()` asserts that only train and validation questions are passed | The test set stays untouched until Day 26. |
| C's setting | Chosen by grouped cross-validation on train only (grid 0.1, 1, 10, 100; chose 100) | Same rule as Model B. |
| Grid edge checked | C = 100 is the top of the grid, so I checked 1000 and 10000 on **train cross-validation only**: B1 0.742 / 0.742 / 0.718, B2 0.766 / 0.766 / 0.749, C 0.742 / 0.729 / 0.740 (C = 100 / 1000 / 10000) | Scores flatten or fall, so the grid is not limiting any model. A one-off check, not saved as a script. |
| Models A and B | Unchanged | Verified: predictions identical to Day 11, probabilities differ by 0.0. |
| Language diagnostics added | (1) can a classifier name the language from the embedding alone; (2) train on English questions only and test each language | These test the Day 8 hint that this embedding model handles Hinglish and Kannada poorly, which decides whether a multilingual model is worth discussing. |

### Results on validation (152 questions, 63 families)
| Model | Accuracy | Macro F1 (95% interval) | Non-SQL sent to SQL | SQL not sent to SQL |
|---|---:|---:|---:|---:|
| Floor (most common route) | 0.362 | 0.177 (0.13-0.22) | 97 of 97 | 0 of 55 |
| A: keyword rules | 0.822 | 0.817 (0.72-0.89) | 10 of 97 | 11 of 55 |
| B1: word TF-IDF + LR | 0.816 | 0.808 (0.73-0.87) | 10 of 97 | 7 of 55 |
| B2: word + character TF-IDF + LR | 0.842 | 0.837 (0.76-0.90) | 7 of 97 | 7 of 55 |
| **C: MiniLM embeddings + LR** | **0.743** | **0.739 (0.65-0.81)** | **14 of 97** | **12 of 55** |

- **C is the weakest of the four real models.** Paired macro-F1 differences: C minus A -0.078 (interval -0.19 to +0.04), C minus B1 -0.068 (-0.16 to +0.01), **C minus B2 -0.097 (-0.18 to -0.02)**. Only the last interval excludes zero. Because six comparisons were made, one interval excluding zero is modest evidence, not proof. In train cross-validation the gap was smaller (C 0.742 vs B2 0.766), but in the same direction.
- **The weakness is mostly CLARIFY:** F1 0.60 (SQL 0.77, GENERAL 0.85); 13 of the 45 CLARIFY questions are sent to SQL. C also sends the most non-SQL questions to SQL (14 of 97).
- **By language (accuracy / macro F1):** English: C 0.78 / 0.77 vs B2 0.89 / 0.88. Hinglish: C 0.66 / 0.66 vs B2 0.76 / 0.76 vs A 0.90 / 0.89. Kannada: C 0.67 / 0.65 vs B2 0.72 / 0.69 vs A 0.83 / 0.82. C is not better than B2 in any language. Groups of 29 and 18.

### The language hypothesis from Day 8, tested
1. **The embedding encodes the language strongly:** a classifier names a validation question's language with **97%** accuracy from the embedding alone (always guessing English: 69%).
2. **Meaning does not transfer across languages.** Trained on English questions only, C scores **0.31 on Hinglish and 0.33 on Kannada** (always predicting the most common route: 0.31 and 0.39), and 0.80 on English. B2 trained on English only scores 0.41 and 0.33 (expected: it never saw those words). C trained on all languages reaches 0.66 and 0.67, so it learns the non-English questions from their own training examples, not by transfer.
- **Conclusion (for this embedding model, these questions, and this small sample):** the English-focused MiniLM model does not give a language-independent meaning representation for Latin-letter Hinglish or Kannada. The hypothesis is **supported**. It does not follow that a multilingual model would fix it. That was not tried.

### Consequences
- **The semantic baseline is handicapped by language**, so the A / B / C comparison is not a fair test of "semantic vs lexical" for Hinglish and Kannada questions. State this in the report.
- **Best classifier for the proposed method (plan model D):** B2 is currently the strongest and most stable, but the choice is made on Day 14 with group-aware cross-validation over train + validation, not from this single validation split.
- **Open decision for the user:** try a multilingual embedding model (for example `paraphrase-multilingual-MiniLM-L12-v2`, about 470 MB) as an extra model "C2"? It would change the plan, so it is not done. It would show whether a semantic classifier can work for Kannada and Hinglish, which is a fairer comparison for the report.

### Caveats
- Unreviewed labels; small validation set; Model A's dictionary was written by the same assistant as the questions.
- Models B and C are uncalibrated (Days 13 to 18).

## New Day 13: calibration (`src/calibration.py`, report `docs/results_calibration_validation.md`, chart `docs/figures/calibration_reliability.png`)

**Provisional:** labels are unreviewed (Day 10 waits for a second annotator). Re-run `src/baselines.py` and then `src/calibration.py` if labels change. The test split was not used.

| Decision | Choice | Reason |
|---|---|---|
| What is calibrated | B1, B2 and C (Model A has no probabilities) | They are the models that produce confidence. |
| Methods | Sigmoid (Platt scaling) and isotonic, both through scikit-learn `CalibratedClassifierCV` wrapped around the already-trained model with `FrozenEstimator` | Plan names these. In scikit-learn 1.9 the old `cv="prefit"` option no longer exists; `FrozenEstimator` is its replacement (tested: one calibrator is fitted on the data passed in). |
| Calibrator data | Validation split, **cross-fitted**: 5 folds grouped by family; each question is calibrated by a calibrator fitted on the other 4 folds | The plan says "fitted on validation". Scoring a calibrator on the questions it was fitted on would look better than it is. |
| Measures | Accuracy, mean confidence, ECE (10 equal-width bins on the highest probability), multiclass Brier score, log loss (probabilities clipped at 1e-15), plus 95% intervals and paired changes that resample whole families (2000 resamples) | Plan asks for ECE, Brier and log loss; the intervals follow the plan's rule not to claim a difference when intervals overlap. |
| Saved for later | Cross-fitted probabilities: `data/results/calibration_validation_probabilities.csv`. Calibrators fitted on all of validation: `models/calibrated_<model>_<method>.joblib` | The deferral model (Day 16) must use the cross-fitted probabilities. The saved calibrators saw all of validation, so their probabilities on validation are not out-of-sample. |
| Chart | Reliability diagrams as small multiples (one panel per model, three methods each, equal-count groups of about 30 questions), plus a confidence histogram per model. Palette: blue, orange, aqua from the visualization skill's validated palette plus distinct marker shapes | The palette passes the skill's validator in all-pairs mode (worst colour-blind separation 9.2, normal-vision 24.0). Aqua is 2.74:1 against the background (below 3:1), so the relief rule applies: marker shapes, a legend, and the full numbers as tables in the report. |

### Results (validation, 152 questions in 63 families; ECE / Brier / log loss, each with a 95% interval in the report)
| Model | Uncalibrated | Sigmoid | Isotonic |
|---|---|---|---|
| B1 ECE | 0.082 | 0.097 | 0.051 |
| B2 ECE | 0.079 | 0.115 | 0.067 |
| C ECE | 0.124 | 0.119 | 0.090 |
| B1 / B2 / C Brier | 0.279 / 0.262 / 0.388 | 0.294 / 0.282 / 0.367 | 0.295 / 0.288 / 0.375 |
| B1 / B2 / C log loss | 0.580 / 0.576 / 0.763 | 0.531 / 0.516 / 0.635 | 1.119 / 0.909 / 1.452 |

### What this does and does not show
- **The uncalibrated models are only mildly overconfident:** mean confidence minus accuracy is +0.037 (B1), +0.028 (B2) and +0.124 (C). ECE of B1 and B2 is about 0.08 (interval roughly 0.04 to 0.16).
- **Neither method clearly improves anything.** The paired changes from uncalibrated all have intervals that include zero, with one exception. For B1 and B2, sigmoid makes ECE and Brier slightly worse (it pushes confidence below accuracy: mean confidence minus accuracy -0.07 and -0.08), and isotonic lowers ECE slightly (-0.03, -0.01, not clear) while raising Brier slightly.
- **Isotonic hurts log loss** (+0.54, +0.33, +0.69). Only C's increase has an interval that excludes zero (+0.08 to +1.49). Cause: isotonic can give a probability of exactly 0 to an answer that is then correct, so a few confident mistakes dominate the loss.
- **Calibration can change the answer, not only the confidence:** B2's accuracy is 0.842 uncalibrated, 0.822 with sigmoid and 0.789 with isotonic. If calibrated probabilities are used for routing, routing accuracy changes. An alternative is to keep the base model's predicted route and use only the calibrated confidence.
- **Overconfident mistakes are common:** B2 makes 24 wrong answers, and 8 of them (one third) have confidence of at least 0.9. At that threshold B2 answers 93 of 152 questions with accuracy 0.91 (overall 0.84). A gain of that size, bought with 39% fewer answers, is a preview of what plain confidence thresholding offers. The proposed schema-aware deferral (Days 16 to 18) has to beat it.
- **The sample is the limit.** About 120 questions fit each calibrator. Intervals are wide, and a real but small improvement could be invisible.

### Recommendation (for Days 14 to 18)
1. **Use the uncalibrated B2 probabilities as the default confidence for the D-baseline** (ordinary max-probability thresholding), because no calibration method showed a clear gain. Keep sigmoid as a sensitivity check.
2. **Re-check calibration with more data on Day 14:** the group-aware cross-validation there yields out-of-fold probabilities for all 612 train + validation questions (4 times the data per calibrator). That is a fairer test of isotonic and sigmoid.
3. **Never train the deferral model on probabilities that were calibrated on the same questions** (use the cross-fitted file).

### Caveats
- Small validation set; unreviewed labels; ECE with 10 bins on 152 questions is noisy (the chart uses 5 equal-count groups for the same reason); cross-fitting is slightly pessimistic because each calibrator saw about 80% of validation; Model A is not calibrated.

## New Day 14: group-aware cross-validation, choice of classifier for model D, calibration re-check (`src/cross_validation.py`, report `docs/results_cross_validation.md`)

**Provisional:** labels are unreviewed (Day 10 waits for a second annotator). The test split was not used; verified that none of its 153 questions appears in the embedding cache or in any result file.

| Decision | Choice | Reason |
|---|---|---|
| Data | All development questions: train + validation = 612 questions in 250 families. Test split never loaded | Four times the evidence of the single 152-question validation split. |
| Folds | `StratifiedGroupKFold(5)`, grouped by family. Every question is predicted once by a model that never saw it or its family | Plan: group-aware 5-fold CV (mean ± std). |
| Tuning | **Nested.** Inside each training fold, C is chosen from 1, 10, 100 by 3-fold grouped CV on that training fold only | The held-out fold never influences any choice. (The Day 11 C values were chosen on the train split, which these folds overlap.) |
| Choosing the classifier for model D | Rule written into the script **before** running: highest pooled macro F1 among B1, B2, C wins if its paired 95% interval excludes zero against both others; otherwise the models that cannot be told apart are tied, and the tie goes to the lower rate of non-SQL questions sent to SQL, then to the simpler model | Stops the choice being made after seeing the numbers. |
| Code housekeeping | Model A's rules moved from `baselines.py` into `src/keyword_router.py` (imported by both scripts) | `baselines.py` is a script and cannot be imported. Verified: all five prediction columns are identical to Day 12, probabilities differ by 0.0. |
| Saved for Day 16 | `data/results/cv_oof_predictions.csv` (out-of-fold predictions and probabilities for 612 questions), `data/results/cv_oof_calibrated_probabilities.csv` (cross-fitted calibrated probabilities) | The deferral model needs out-of-fold confidence features. |

### Results (pooled over the 612 out-of-fold predictions; 95% intervals resample families)
| Model | Macro F1 per fold (mean ± std) | Pooled macro F1 | Non-SQL sent to SQL | SQL not sent to SQL |
|---|---:|---:|---:|---:|
| Majority class (floor) | 0.175 ± 0.001 | 0.175 (0.15-0.20) | 394 of 394 | 0 of 218 |
| A: keyword rules | 0.837 ± 0.024 | 0.837 (0.80-0.87) | 36 (9.1%) | 30 |
| B1: word TF-IDF + LR | 0.771 ± 0.039 | 0.773 (0.73-0.81) | 56 (14.2%) | 32 |
| B2: word + char TF-IDF + LR | 0.794 ± 0.029 | 0.795 (0.75-0.83) | 45 (11.4%) | 31 |
| C: MiniLM embeddings + LR | 0.750 ± 0.036 | 0.750 (0.71-0.79) | 45 (11.4%) | 47 |

Paired macro-F1 differences: B2 minus B1 +0.022 (-0.004 to +0.050, not clear); C minus B1 -0.022 (-0.069 to +0.020, not clear); **C minus B2 -0.045 (-0.088 to -0.004, clear)**; B1 minus A -0.064 (clear); C minus A -0.087 (clear); B2 minus A -0.042 (-0.091 to +0.011, not clear).

### Findings
1. **Model D's classifier: B2 (word + character TF-IDF + LR).** B2 has the highest pooled macro F1 of the three, but is not clearly better than B1; C is clearly worse than B2. B1 and B2 are tied, and the tie-break picks B2 (45 non-SQL questions sent to SQL, against B1's 56). This matches the Day 12 recommendation, now backed by 612 predictions.
2. **Model A's lead is partly an artefact.** A's pooled score (0.837) is the highest, but its rules were refined by studying errors on the train split (460 of the 612 questions). On the **validation-split questions it never influenced**, A scores 0.82 accuracy / 0.82 macro F1 against B2's 0.81 / 0.80, B1's 0.80 / 0.79 and C's 0.73 / 0.72. So on fair ground A and B2 are close. The dictionary behind A was also written by the assistant that wrote the questions, so A's true generalisation is unknown. **State this in the report; do not present A as simply "the best baseline".**
3. **Kannada is the weak spot of the trained models** (pooled accuracy / macro F1, 66 questions): B2 0.68 / 0.65, C 0.70 / 0.68, B1 0.68 / 0.63; Hinglish (119): B2 0.80 / 0.81; English (427): B2 0.83 / 0.81. Model A scores 0.89 on Kannada and 0.91 on Hinglish, but its dictionary contains those words by construction.
4. **The dangerous error rate is 9% to 14%:** B2 sends 45 of 394 non-SQL questions to SQL (11.4%). This is the number schema-aware deferral must reduce.
5. **Hard cases (pooled, groups of 12 to 104):** on `sounds_sql` (66) A 0.83 vs B2 0.61; on `stock_word` (16) A 0.12 vs B2 0.81 (the Day 4 "bare stock" rule fails); on `partial_match` (12) A 0.83, B2 0.42, C 0.83; on `no_keywords` (22) A 0.64, B2 0.73.

### Calibration re-check on 612 out-of-fold predictions (overturns part of Day 13)
- **Sigmoid clearly improves B2's ECE: 0.078 to 0.031 (change -0.047, interval -0.063 to -0.001)**, with no clear change in Brier or log loss, and the predicted route essentially unchanged (accuracy 0.806 to 0.807). For B1 and C the ECE improvement is not clear.
- **Isotonic clearly hurts log loss for every model** (+0.30 for B2, +0.32 for B1, +0.25 for C) and lowers B2's accuracy (0.806 to 0.789). Day 13's warning about isotonic is confirmed.
- **Day 13 said "no calibration method clearly helps". That was a small-sample result** (about 120 questions per calibrator). With 612 questions, sigmoid is clearly useful for B2.
- **Updated recommendation:** use **B2 with sigmoid calibration** as the confidence for the D-baseline (ordinary max-probability thresholding), keeping the base model's predicted route. Drop isotonic.

### Caveats
- Unreviewed labels; the development questions include the validation split used for Days 11 to 13, so those earlier validation numbers and these cross-validated ones are not independent evidence.
- The out-of-fold probabilities of one fold come from models trained on the other folds, which include the questions a calibrator is later applied to. Standard practice, slightly optimistic.
- Model A is optimistic on train-split questions (see finding 2).
- Route only (Stage 1). Query type and slots are Day 19.

## New Day 15: schema-grounding score (`src/schema_grounding.py`, tests `tests/test_schema_grounding.py`, evaluation `src/evaluate_grounding.py` -> `docs/results_schema_grounding.md`)

**Provisional:** labels are unreviewed (Day 10 waits for a second annotator). The test split was not used.

| Decision | Choice | Reason |
|---|---|---|
| What the score is | Each content word (filler words removed) is **grounded** (a table or column word or synonym, a product word or code, or a typo of one), **unsupported** (names something the database lacks) or **unknown**. `coverage` = grounded / (grounded + unknown + strongly unsupported). `score` = coverage, **halved** if a strongly unsupported concept is present | Plan: "fraction of question content words matching table names, column names, synonyms, or product names". Counting unsupported concepts as ungrounded, and penalising them, is what lets "how much stock is left" score low. |
| The 0.5 factor | A design choice, **not tuned** | The deferral model (Day 17) receives the separate parts through `grounding_features()` (coverage, counts, flags) and learns its own weights. |
| Weak hints | Recorded, not counted | A word such as "left" or "clear" is only a hint (weak list in `synonyms.json`). |
| Matching | Whole words only; longest phrase first; typos only for words of 5 or more letters with `fuzz.ratio` of 85 or more | Day 4 and Day 8 lessons: "rice" must not match "price", "atta" not "regatta"; `WRatio` rewards substrings. |
| The word "stock" | Decided by context: next to a **level** cue (left, available, how much ...) it is a stock-level question (unsupported); next to a **sales** cue (sold, selling, dead, slow ...) it means the products (supported); otherwise a weak hint. "How many ... left" is a stock-level pattern even without the word | Replaces Day 4's "bare stock = unsupported" rule, which wrongly flagged supported questions. |
| Anchoring rule | Product words count as grounded **only if the question also contains a database word** | Found by a failing unit test: "Hello" scored 1.0, because "hello" is also a product name. A question that only names a product asks nothing about the data. |
| Grounding-only vocabulary | Extra words (bought, buys, moved, spends, spender, fastest ...) and the "hisaab" fix live in `schema_grounding.py`, **not** in `src/synonyms.json` | Model A reads `synonyms.json` and was frozen on Day 11. Editing the file would silently change Model A. |
| Tests | 21 unit tests (`python -m unittest discover -s tests -v`): the plan's examples, supported and unsupported questions, whole-word safety, typos, products, no-content questions, robustness | Written **before** the module. 17 of 18 passed first time. The failure ("Hello") led to the anchoring rule; the test was not loosened. 3 more tests were added after the first evaluation to document its fixes. |

### Does the score separate answerable from unanswerable questions? (612 development questions, train 460 and validation 152)
After the vocabulary fixes (this is what the report shows):

| SQL versus | AUC train | AUC validation (95% interval) |
|---|---:|---:|
| all non-SQL questions | 0.92 | 0.88 (0.80-0.95) |
| GENERAL questions | 0.96 | 0.94 (0.87-0.99) |
| CLARIFY: unsupported data | 0.98 | 0.94 (0.85-1.00) |
| CLARIFY: write request | 0.90 | 0.95 (0.86-1.00) |
| CLARIFY: ambiguous | 0.83 | 0.84 (0.51-1.00) |
| CLARIFY: product not found | 0.81 | 0.69 (0.46-1.00) |
| CLARIFY: unsupported period | 0.99 | 0.80 (0.59-1.00) |
| CLARIFY: no template | 0.60 | 0.58 (0.27-0.92) |

- Mean score: SQL questions 0.87; questions about unsupported data 0.17. A strongly unsupported concept is found in 56 of 66 such questions (en 36/43, Hinglish 14/16, Kannada 6/7) and in **0 of 218 SQL questions**.
- **The word "stock":** 0 of 16 supported stock questions are wrongly flagged (with Day 4's dictionary rule, 11 supported SQL questions had been wrongly flagged by the Day 9 check), and 7 of 9 real stock-level questions are detected (missed: "Which items are about to run out?" and the typo "How mch stock is left?").

**Before the fixes** (first run): AUC against all non-SQL 0.89 (train) and 0.83 (validation, 0.73-0.92); 56 of 66 detected; 1 false alarm on SQL ("ke hisaab se" read as a payment term); mean SQL score 0.81. The fixes (everyday selling and spending verbs, "hisaab") were chosen by looking at these same questions, so **the "after" numbers are optimistic; the honest estimate is nearer the "before" numbers, and the test split (Day 26) is the real check.**

### What it cannot do (important for the report)
- **"No template" questions look just like SQL questions** (AUC 0.58 on validation, about chance): they use database words but no query type fits. Grounding cannot see that.
- **Ambiguous questions** are only partly separated (0.84, interval 0.51 to 1.00); ambiguity cues come on Day 16.
- **"Product not found" is weakly separated** (0.69, interval 0.46 to 1.00), because everyday words such as "sugar", "tea", "milk" and "bottles" are also product names.
- **SQL questions written as idioms score 0 or low** ("What is flying off the shelves?", "What came through the till yesterday?"): these are the `no_keywords` hard cases. Classifier confidence has to cover them.
- **Misses (10 of 66):** a Kannada price-change request, "Add a new product ...", "When should I place my next order?", "Which items are about to run out?", "Mark all returns as resolved", "Regency cakestand ka price 10 kar do", and two typos ("mch", "suplies").
- **Circular evidence:** the dictionary and the questions share an author, so how well it detects unsupported topics in a real shopkeeper's questions is unknown. Kannada in Kannada script gives no words (score 0). The filler-word lists for Hinglish and Kannada are hand-made and unreviewed.

### Next
Day 16: ambiguity cues, model disagreement and confidence features, assembled into a feature table from the out-of-fold predictions already saved in `data/results/cv_oof_predictions.csv` and `cv_oof_calibrated_probabilities.csv`, using `grounding_features()` for the grounding part.

## New Day 16: ambiguity cues, disagreement and confidence features, and the deferral feature table (`src/ambiguity_cues.py`, `src/build_deferral_features.py`, `docs/deferral_features.md`)

**Provisional:** labels are unreviewed (Day 10 waits for a second annotator), so the target ("was the router wrong?") rests on unreviewed labels. The test split is not in the table (checked).

| Decision | Choice | Reason |
|---|---|---|
| The router being judged | Model B2, predicted route kept as it is | Chosen on Day 14. |
| Target | `error_B2` = B2's route differs from the labelled route (119 of 612 development questions, 19.4%). Second target `costly_error_B2` = a non-SQL question sent to SQL (45) | The plan's deferral model "predicts the router is about to be wrong"; the costly error is the one the safety argument is about. |
| No leakage | Every model-based feature comes from the **out-of-fold** predictions of Day 14 (the model never saw the question or its family); the sigmoid-calibrated probabilities were cross-fitted over the same folds; grounding and ambiguity are rules with no training. The family-grouped `fold` is kept for Day 17's cross-validation | Plan: "using out-of-fold predictions". |
| Feature groups | confidence (9), disagreement (5), grounding (10), ambiguity (8), route (6), interaction (15), plus the separate flagged `A_disagreement` (1). 54 features; 49 in the default set | Plan: max probability, margin, entropy; grounding; vague words, pronouns, no entity or metric; model disagreement. |
| Ambiguity cues | `src/ambiguity_cues.py`: vague words ("best" is exempt in "best selling"), vague time words, unresolved pronouns (counted only in questions of six words or fewer), "tell me about", very short, bare question words, no entity or metric. 13 unit tests, written first; all passed first time (34 tests in total) | Follow rules 6 and 7 of the labelling guidelines. |
| Calibrated confidence | `conf_B2sig_of_pred` = the cross-fitted sigmoid probability of the route B2 actually chose | Day 14 recommendation (sigmoid, base predicted route). |
| Model A's disagreement | A **separate, flagged group**, outside the default set | Precaution: A's rules were refined on train-split questions. Checked: its signal is as strong on validation questions A never saw (AUC 0.85) as on train (0.84), so **no sign of inflation**; Day 18's ablation can include it explicitly. |
| Default set | Constant columns and near-duplicates (correlation of 0.99 or more with a feature already kept) removed: `conf_B2_margin`, `conf_B2sig_max`, `conf_B2sig_margin`, `ambig_bare_question` (constant in the development questions) | Keeps the logistic regression stable. |
| Interaction features | `ground_score`, `ground_n_unsupported_strong`, `ground_n_unknown`, `ambig_n_vague` and `ambig_no_entity_or_metric`, each counted only when B2 chose SQL, GENERAL or CLARIFY (15 columns) | See the finding below. Added after looking at the development questions, so exploratory. |

### What the first look at the features shows (AUC for predicting B2's error; no model trained)
- **Confidence works as expected:** `conf_B2_max` AUC 0.28 (low confidence goes with errors; 0.72 read the other way). **C's disagreement with B2 is nearly as informative:** `dis_B2_C` 0.69, `l1_B2_C` 0.72.
- **Grounding and ambiguity look useless when pooled** (grounding score 0.51, vague-word count 0.53, others 0.46 to 0.53).
- **But grounding is hidden by pooling, not absent.** Within the questions B2 sent to SQL (232, of which 45 are errors), the grounding score has AUC **0.14**, i.e. 0.86 read the other way, stronger than B2's own confidence (0.24). The error rate among those questions is **91% (21 of 23)** at low grounding (0.4 or less), **24% (20 of 82)** at medium, and **3% (4 of 127)** at high grounding. Among questions B2 sent to GENERAL or CLARIFY the sign **flips**: higher grounding goes with errors (AUC 0.69 and 0.62), because an answerable question was turned away. The two effects cancel when pooled.
- **Design consequence for Day 17:** a plain logistic regression on the pooled table cannot use grounding. The interaction group, or separate deferral models per predicted route, are needed.
- **Ambiguity cues carry little signal on their own** (AUC 0.46 to 0.57, pooled and within each route). Possible reason: B2 already handles most vague questions. Day 18's ablation will say whether they add anything.
- **B2's error rate:** 28.5% when it predicts CLARIFY, 19.4% SQL, 13.1% GENERAL; 31.8% for Kannada, 20.2% Hinglish, 17.3% English.

### Caveats (important)
- The within-route finding was **found by looking at these development questions**, so it is exploratory until the cross-validated model (Day 17) and the test split (Day 26) confirm it.
- It is **partly built in**: the unsupported-topic dictionary encodes the same rule the labels follow, and the dictionary and the questions share an author. The 23-question low band is small.
- With 612 questions and 119 errors, a deferral model can only support a modest number of features; use the cross-validation folds and regularisation.
- Hand-written word lists (including Hinglish and Kannada entries, unreviewed by a native speaker).

## New Day 17: the deferral model and the ordinary-thresholding baseline (`src/deferral.py`, report `docs/results_deferral.md`)

**Provisional:** labels are unreviewed (Day 10 waits for a second annotator). The test split was not used.

| Decision | Choice | Reason |
|---|---|---|
| Question asked | For every question: how likely is B2 to be wrong? Risky questions are deferred | Plan section 4. |
| **Pre-specified primary comparison** (written into the script before running) | **D** = logistic regression on the 49 default features, including interactions, versus the **D-baseline** = ordinary thresholding of B2's sigmoid-calibrated confidence in the route it chose | Day 16 design; Day 14 recommendation for the baseline. Everything else is secondary and exploratory. |
| Out-of-fold everywhere | Risk scores come from the family-grouped folds saved on Day 14; C is chosen inside each training fold (3-fold grouped CV, log loss); intervals resample whole families | The held-out fold never influences a choice. |
| Secondary variants | LR on B2's confidence only; LR on all features without interactions; one LR per predicted route; baseline on raw confidence | They separate "the learned model" from "the extra signals", test the Day 16 interaction design, and test the alternative to interactions. |
| Grid check | C grid first 0.01 to 10; C = 0.01 (the lower edge) was chosen in several folds, so the grid was widened to 0.001 to 10 and re-run: **same C chosen, all risk scores identical (difference 0.0)** | The edge was not limiting anything. |
| Saved | `data/results/deferral_oof_risk.csv` (out-of-fold risk of every variant, for Day 18) and `models/deferral_{lr_confidence,lr_no_interaction,D}.joblib` (fitted on all 612 development questions, for Day 26) | |

### Results (612 development questions; B2 wrong on 119; AUC for B2's error with 95% family-level interval)
| Variant | AUC | AUC for the costly error | Average precision |
|---|---:|---:|---:|
| D-baseline (calibrated confidence) | 0.690 (0.62-0.76) | 0.697 | 0.359 |
| baseline (raw confidence) | 0.722 (0.66-0.78) | 0.682 | 0.369 |
| LR: confidence only | 0.710 (0.65-0.76) | 0.621 | 0.300 |
| LR: all features, no interactions | 0.777 (0.72-0.83) | 0.727 | 0.442 |
| **D: all features + interactions** | **0.868 (0.83-0.91)** | **0.843 (0.75-0.92)** | **0.651** |
| LR: one model per predicted route | 0.871 (0.82-0.91) | 0.854 | 0.692 |

- **Primary: D minus the D-baseline = +0.178 AUC (95% interval +0.114 to +0.243), clear.** For the costly error: +0.145 (+0.056 to +0.240).
- **The gain comes from the extra signals, not from using a learned model:** LR on confidence only minus the baseline is +0.020 (-0.020 to +0.065), not clear. All features without interactions minus confidence-only: +0.068 (+0.027 to +0.106). **Interactions were needed:** D minus no-interactions +0.091 (+0.055 to +0.129). One model per route is equivalent to D (-0.003, -0.027 to +0.022).
- **Within each route B2 chose (AUC):** D 0.90 (SQL) / 0.87 (GENERAL) / 0.78 (CLARIFY) against the baseline's 0.74 / 0.74 / 0.58.
- **A first look at the trade-off (preview; Day 18 does the full analysis):** answering the 90% lowest-risk questions, D's answered questions are 86.2% right (baseline 82.8%) and 19 of the 45 costly errors are still answered (baseline 35); at 80%: 90.6% vs 85.3%, costly 14 vs 24; at 70%: 93.2% vs 87.1%, costly 10 vs 18.
- **What D relies on:** the grounding signals counted by predicted route (for example `ground_n_unsupported_strong` when B2 chose SQL, coefficient +0.78) and the disagreement between B2 and C (`l1_B2_C` +0.34). Stable across folds (D mean ± std AUC 0.88 ± 0.05; baseline 0.73 ± 0.07).

### Why this result must be treated carefully
1. **The signals that drive D were designed after looking at these development questions** (Day 16). Cross-validation protects the logistic regression weights against overfitting, but not the choice of features. D's advantage here is optimistic.
2. **The strongest signal restates the labelling rule.** "B2 says SQL, but the question contains an unsupported-topic word" works because the dictionary encodes "data we do not have means CLARIFY", and the dictionary and the questions share an author. How it behaves on a real shopkeeper's wording is unknown.
3. **Stacking dependency:** a held-out fold's features came from base classifiers trained on the other folds, which include the deferral model's training rows. Standard practice, slightly optimistic.
4. **119 errors and 612 questions**; labels unreviewed; the test split (Day 26) is the first untouched check.

### For Day 18 (added because of caveat 2)
Besides the planned ablations (grounding only, ambiguity only, disagreement only, all), add one **honesty ablation: D without the unsupported-concept features** (`ground_n_unsupported_*` and their interactions). If D's advantage mostly disappears, it was largely the dictionary restating the labelling rule; if it survives, the grounding idea is doing real work.

## New Day 18: risk-coverage experiments and ablations (`src/risk_coverage.py`, `src/deferral_utils.py`, report `docs/results_risk_coverage.md`, charts `docs/figures/risk_coverage.png` and `ablation_aurc.png`)

**Provisional:** labels are unreviewed (Day 10 waits for a second annotator). Development questions only (612, out-of-fold); the test split was not used.

| Decision | Choice | Reason |
|---|---|---|
| Measures | Coverage (share answered), incorrect-routing rate among the answered, deferral rate, risk-coverage curve, **AURC** (average error rate over all coverage levels; answering everything = 0.194), error at 90% and 80% coverage; the same for the costly error (a non-SQL question sent to SQL) | Plan section 8. |
| **Pre-specified criterion** (written into the script before running) | "D beats the baseline" is claimed only if the paired 95% interval of (D minus baseline) excludes zero for **all three** of AURC, error at 90% coverage and error at 80% coverage | Plan: do not claim a difference when intervals overlap. |
| Ablations | Signal alone (grounding only, ambiguity only, disagreement only); confidence plus one signal; all signals (D); D without grounding, without ambiguity, without disagreement; and the **honesty ablation**: D with grounding recomputed **without** the unsupported-topic dictionary | Plan ablations plus the honesty ablation promised on Day 17. All trained exactly like D (same folds, same nested tuning, shared code in `src/deferral_utils.py`). |
| Honesty ablation, how | `schema_grounding.analyse(question, use_unsupported=False)` treats unsupported-topic words as unknown and never halves the score; the grounding columns and their interactions are recomputed that way. Four new unit tests (38 in total) | Deleting columns would not be enough: the dictionary also leaks into `ground_score` and `ground_coverage`. |
| Code housekeeping | Shared logistic-regression code moved into `src/deferral_utils.py`; verified that every Day 17 risk score is identical (difference 0.0) and that D and the baseline reproduce exactly inside the new script | One procedure for every variant. |
| **Baseline revised (correction to Days 14 and 17)** | The pre-specified baseline (B2's **calibrated** confidence) turned out to be **weaker** than plain max-probability thresholding: AURC 0.125 against 0.096. The plan says "ordinary max-probability thresholding", which is the plain version. So the same criterion was also applied to the plain baseline (**added after the first run, not pre-specified**), and that is the comparison to quote | Quoting only the weaker baseline would flatter D. Calibration (sigmoid) still helps the *reliability* of the probabilities (Day 14), but it does not help *ranking* questions by risk. |

### Results (612 development questions, out-of-fold; 95% paired intervals over families)
| Measure | Plain max-probability baseline | Calibrated baseline (pre-specified) | D |
|---|---:|---:|---:|
| AURC | 0.096 | 0.125 | **0.051** |
| Error at 90% coverage | 0.180 | 0.172 | **0.138** |
| Error at 80% coverage | 0.147 | 0.147 | **0.094** |

- **Criterion MET against both baselines.** D minus the **plain** baseline: AURC -0.045 (-0.065 to -0.025), error at 90% -0.042 (-0.056 to -0.021), error at 80% -0.053 (-0.076 to -0.029). D minus the calibrated baseline: -0.074 (-0.112 to -0.038), -0.034 (-0.050 to -0.018), -0.053 (-0.074 to -0.027).
- **In plain terms (versus the plain baseline):** answering the 80% of questions that D finds least risky, 9.4% of the answered questions are mistakes, against 14.7%. The costly mistake (a non-SQL question sent to SQL) falls from 4.9% to 2.9% of the answered at 80% coverage (these costly-error figures are against the calibrated baseline; I did not compute them for the plain baseline), and from 6.4% to 3.4% at 90%. The costly-error AURC is 0.018 against 0.037 (-0.019, interval -0.035 to -0.005).
- **Who is deferred (80% coverage):** English 17% (baseline 15%), Hinglish 26% (28%), Kannada 30% (36%). Mistakes among the answered: English 8.1%, Hinglish 12.5%, Kannada 13.0% (baseline 14.1%, 14.0%, 21.4%). D narrows the Kannada gap but does not close it.

### Ablations: where does the advantage come from? (AURC; plain baseline 0.096; lower is better)
| Variant | AURC | Reading |
|---|---:|---|
| D (all 49 features) | 0.051 | |
| D without ambiguity | 0.055 | D minus this: -0.004 (-0.010 to +0.002), **not clear** |
| D without disagreement | 0.056 | D minus this: -0.005 (-0.011 to +0.001), **not clear** |
| confidence + grounding | 0.060 | |
| grounding only (no confidence at all) | 0.068 | better than both baselines |
| **D without the unsupported dictionary (honesty)** | **0.070** | still better than the plain baseline: -0.026 (-0.043 to -0.010), **clear**. The dictionary itself adds a clear but modest part: D minus this -0.018 (-0.030 to -0.009) |
| D without grounding | 0.079 | D minus this: **-0.028 (-0.044 to -0.014), clear** |
| confidence + disagreement / disagreement only | 0.083 / 0.085 | disagreement helps on its own |
| learned LR on confidence only / plain baseline | 0.096 / 0.096 | learning alone adds nothing |
| confidence + ambiguity | 0.102 | no better than confidence alone |
| ambiguity only | 0.133 | worse than not deferring by skill (+0.008 vs the calibrated baseline, interval -0.040 to +0.056) |

- **Schema grounding carries the advantage.** It is the only group whose removal clearly hurts D, and grounding alone, with no confidence, beats both baselines.
- **The advantage does not vanish without the unsupported-topic dictionary** (AURC 0.070, still clearly better than the plain baseline), but about 40% of D's gain over the plain baseline (0.018 of 0.045) depends on it. The dictionary encodes the labelling rule and shares an author with the questions, so the honest size of the idea's worth on real shopkeeper wording is somewhere between the two.
- **The ambiguity cues did not help** on these questions (a negative result to report honestly). Model disagreement helps alone but adds little once confidence and grounding are present.

### Caveats (these matter more than usual)
1. **The features were designed after looking at these development questions (Day 16).** Every method that uses them is flattered. The test split (Day 26) is the first untouched check; report its result whatever it is, and expect a smaller advantage.
2. **Even the honesty ablation uses the schema words and product words** of the same dictionary.
3. **612 questions, 119 mistakes, unreviewed labels:** intervals are wide (for example the AURC interval of D is 0.034 to 0.072).
4. **Stacking dependency** (the base classifiers' folds overlap the deferral model's training rows): slightly optimistic.
5. **No threshold has been chosen.** That is Day 25, from development data only. Different questions are deferred at different thresholds (see the threshold sweeps in the report).
6. Route only (Stage 1).

## New Day 19: Stage 2 (query type) and slot filling (`src/stage2_classifier.py`, `src/period_parser.py`, `src/product_matcher.py`, `src/slots.py`, `src/evaluate_slots.py`; reports `docs/results_stage2.md`, `docs/results_slots.md`)

**Provisional:** labels are unreviewed (Day 10 waits for a second annotator). Development questions only (train + validation); the test split was not loaded (asserted in both scripts). Both parts are scored on questions whose **gold** route is SQL, i.e. "Stage 2 given a correct Stage 1". The cost of a wrong Stage 1 route is measured by the pipeline on Day 21.

### Decisions
| Decision | Choice | Reason |
|---|---|---|
| Stage 2 method | Classifier for the query type (word + char TF-IDF + logistic regression, "S2-B2"), same family-grouped folds as Day 14, nested tuning of C. Rule fixed before running: B2 unless word-only TF-IDF beats it with a paired interval that excludes zero | Same design as Stage 1, so one explanation for the professor. |
| Slot filling | **Rules, no learning**: `period_parser.py` (regex plus date arithmetic, reference date 2011-12-09), `product_matcher.py` (rapidfuzz `fuzz.ratio` over whole-word windows against `products.description`, threshold 80), `slots.py` (top-N, metric, granularity) | Only 218 labelled SQL questions and a short list of phrases per language; rules are transparent and defendable. Cost: coverage depends on what we thought of (see the stress test). |
| Product matching details | Stock code in the question is used directly; whole words only (never substrings: "rice" never matches inside "PRICE"); the start of a long name also matches (10-point penalty, 3+ words); a tie between different descriptions is reported as **ambiguous**, never guessed; several codes with one description resolve to the code with most sales rows | The prefix path was added after one train failure ("world war 2 gliders" for "WORLD WAR 2 GLIDERS ASSTD DESIGNS"). |
| Product slot only for SQL rows | Gold `product` is blank for non-SQL rows (guidelines), so "false matches" are counted only on SQL rows without a product and on the `product_not_found` rows. My first false-match count (13 on all non-SQL train rows) used the wrong yardstick: those were correct mentions in CLARIFY questions | Corrected the measuring stick before reporting. |
| Unsupported time phrases | The parser returns status `unsupported` (quarters, seasons, festivals, weekends, times of day, weekdays, holidays) and also for open-ended or counted-back phrases ("since October", "before December", "two months ago"): ask instead of guess. A matched product name is blanked before the period is read (products called SUMMER, SPRING, WINTER, FESTIVE, EVENING, WEEKEND exist) | A silently wrong period is worse than a question back. |
| Extra slots | `metric` (revenue/units, top_products) and `granularity` (day/week/month, sales_by_period) are extracted too, because the Day 20 templates need them | docs/query_types.md section 3. Defaults: units; day if the period is 31 days or shorter, else month. |
| Product constraint ("S2-B2P") | If the matcher finds a product the type is product_sales; if it finds none, product_sales is not allowed. **Adoption rule fixed before running:** adopt if the paired macro-F1 interval versus S2-B2 excludes zero | product_sales is the only type with a product slot. **Disclosed:** I thought of it after seeing S2-B2's mistakes. |
| Regularisation grid | C grid widened from [1, 10, 100] to [1, 10, 100, 1000] after C = 100 was chosen in every fold on the first run | Same reasoning as Day 17. |

### Results: Stage 2 (218 gold-SQL development questions in 83 families, out-of-fold; 95% intervals resample families)
| Model | Accuracy | Macro F1 |
|---|---|---|
| Most common type (floor) | 5.5% | 0.023 |
| S2-B1: word TF-IDF + LR | 75.2% (69.2-81.1) | 0.756 |
| S2-B2: word + char TF-IDF + LR | 86.2% (80.6-91.0) | 0.867 |
| **S2-B2P: B2 + product constraint** | **88.1% (82.6-92.7)** | **0.883 (0.821-0.926)** |

- B2 beats B1 clearly (macro F1 difference -0.111, interval -0.157 to -0.069). B2P beats B2 by +0.016 (+0.001 to +0.037): **adopted by the rule, but the gain is marginal.**
- By language (B2P): English 87.2%, Hinglish 87.8%, Kannada 92.9% (28 questions only, interval 86.7-100%). Kannada being the *highest* is not evidence that Kannada is easy: its questions are few and are translations of the same templates.
- Where it goes wrong (26 mistakes): top_products versus slow_or_unsold_products (7 + 4: "fast moving stock", "slowest selling" read the wrong way round, and "stock" plays both roles), total_revenue versus returns_summary (4 + 3: "how much money came in" versus "refund value"), total_revenue versus top_products (3). product_sales has precision and recall 1.00, helped by the constraint.

### Results: slots (rules developed on train; 163 train and 55 validation gold-SQL questions)
- **First run on validation, after the rules were frozen (the honest number):** period and all-slots accuracy **98.2% (54 of 55)**; product, top_n, metric, granularity 100% (55, 25, 10, 6 questions). The one wrong period: "Top 10 customers of 2011 so far".
- **Extra check, first run:** the unsupported-period flagger found **14 of 14 on train but 0 of 4 on validation** ("Monday mornings", "between 9 am and 11 am", "during the monsoon", "Barsaat ke mausam"). Keyword lists written from train examples did not generalise to new kinds of unsupported phrase.
- **Fixes made after seeing those errors (post hoc):** "so far" clips an explicit year to the last day of data; weekdays, am/pm, o'clock, weather seasons flagged as unsupported; product names blanked before the period is read. After these, every slot is 100% on train and validation, **but validation is then no longer a clean held-out number**.
- **Stress test (not a measurement):** I typed 18 phrasings I had not written rules for; **7 of 18 gave wrong or silent results** (e.g. "the day before yesterday" read as yesterday, "two months ago" read "two" as a top-N, "3rd of November" read as the whole month, "more than 10 items" read 10 as a count). All 7 were then fixed or flagged, so this is evidence that **rule coverage is the weak point**, not an accuracy estimate.
- Product matcher: 0 of 28 `product_not_found` rows wrongly matched; 0 of 180 gold-SQL rows without a product got an invented one; 38 of 38 product_sales rows matched correctly. Only about a dozen distinct products appear in the questions, so this says little about the other 4,800 descriptions.
- Unit tests: 71 pass (33 new, in `tests/test_period_parser.py` and `tests/test_slots.py`). One test caught a real bug: the lower-case variant 85123a overwrote 85123A in the code lookup.

### Limitations and things to carry forward
1. **Rules and questions share an author.** Real shopkeeper phrasings will break rules we did not think of; treat 98-100% as an upper bound.
2. **Stock codes differ by letter case in the database** (173 lower-case codes, 170 with an upper-case twin, e.g. 85123A and 85123a; 3,239 of 1,002,069 sales rows, 0.32%). **Day 20:** the product_sales template should compare `UPPER(stock_code) = UPPER(?)` so both variants are summed.
3. **A period phrase nobody parsed silently becomes "all data".** The answer templates (Day 22) must always print the resolved period so the user can see it.
4. **Hinglish and Kannada vocabulary** (months, "last month", "this year") needs a native speaker's review.
5. **Stage 2 mistakes cost an answer** (a wrong template runs). No Stage 2 confidence or deferral exists yet; a possible extension, not planned.

## New Day 20: safe SQL (`src/query_templates.py`, `src/sql_validator.py`, `src/safety_tests.py`, `src/evaluate_sql_execution.py`; reports `docs/safety_tests.md`, `docs/results_sql_execution.md`)

**Provisional:** execution results use unreviewed labels. Development questions only; the test split was not loaded.

### Design: three layers, each able to stop an attack on its own
| Layer | What it does | Where |
|---|---|---|
| 1. Templates + slot checks | The question text **never becomes SQL**. Seven fixed SQL templates; every value (dates, stock code) is bound with `?`; metric and granularity pick one of a few fixed strings; the count is `int()`-checked and capped at 20 and goes into `LIMIT` as a number. Hostile slot values are refused (`ValueError` / `MissingSlot`) | `query_templates.py` |
| 2. Validator (sqlglot) | One statement, no `;`, no comments; plain `SELECT` only (no UNION, WITH/CTE, INSERT/UPDATE/DELETE/DROP/CREATE/ALTER/ATTACH/PRAGMA); allowlisted tables, columns and functions; no `SELECT *`; no comma/cross joins and at most one JOIN with ON; **no text literal written in the SQL** (values must be bound; only the two fixed `date()` modifiers are allowed); `LIMIT` a whole number from 1 to 1000; placeholder count equals parameter count and parameter types are checked | `sql_validator.validate` |
| 3. Engine | Read-only open (`mode=ro` + `PRAGMA query_only = ON`); an **SQLite authorizer** that refuses everything except `SELECT`, reading allowlisted tables/columns and allowlisted functions (this also stops `load_extension`, `randomblob`, recursive CTEs, ATTACH, PRAGMA); a **progress handler** that stops a query after the time limit; at most 1000 rows fetched | `sql_validator.execute_safely` |

Why this many layers: the plan asks for a validated, read-only path. Templates are code and can have bugs, so layers 2 and 3 are written to hold **without** layer 1, and layer 3 without layer 2 (group D and E of the safety table skip the earlier layers on purpose).

### Other decisions
| Decision | Choice | Reason |
|---|---|---|
| The seven templates | `top_products` (rank by units or revenue), `total_revenue` (revenue, units, invoices), `product_sales` (units, revenue, invoices + product info), `slow_or_unsold_products` (count of unsold products + the N slowest sellers), `sales_by_period` (day / week starting Monday / month), `top_customers` (excludes missing customer ids), `returns_summary` (lines, units, value, invoices) | docs/query_types.md; each plan lists `defaults_used` so the answer can say which defaults were applied. |
| Case-twin stock codes | `product_sales` uses `stock_code IN (UPPER(code), LOWER(code))` (this keeps the index; verified that every variant in the database is either all upper-case or all lower-case); the top and slow lists group by `UPPER(stock_code)`; the unsold count skips a lower-case code if its upper-case twin exists | Day 19 finding: 170 products have a lower-case twin (0.32% of sales rows). A test checks the result equals a pandas sum over both spellings. |
| Time limit | **10 seconds** (first set to 5 s) | The first all-time `top_products` query hit 5 s on a cold file (OneDrive); warm it takes about 2 s. A limit is meant to stop runaway queries, not normal ones. |
| Zeros, not errors | A period or product with no sales returns 0 (COALESCE), never an error or NULL | docs/query_types.md: "2015 is a valid question; the answer says there were none". |
| Verification of the templates | Every template compared with an **independent pandas calculation from the CSV files** (not from the database) for November 2011, all time and the first/last day cases | A query that runs is not a query that is right. |
| Execution success metric | `src/evaluate_sql_execution.py`: gold-SQL development questions, gold query type, extracted slots, run through everything | Plan section 8: SQL execution success is computed only on questions correctly routed to SQL. |

### Results
- **Safety table (`docs/safety_tests.md`): 98 of 98 checks passed.** 12 hostile questions through the whole path (all became a harmless template query or a refusal), 20 hostile slot values (all refused, or capped at 20), 40 hostile SQL texts for the validator (all refused; plus one legal-looking enormous self-join that the validator **correctly cannot detect** and the time limit stops), 12 attacks with the validator skipped (blocked by the authorizer or the time limit), 10 attacks on each protection alone (a plain read-only connection refuses writes with "attempt to write a readonly database"; the authorizer on a throw-away in-memory database refuses all writes), and the **database file hash (SHA-256), tables and row counts unchanged** after everything.
- **Templates vs pandas:** all seven agree (units, revenue, invoices, rankings, week starts). One test expectation of mine was wrong, not the SQL: the shop has **no Saturday sales**, so a Monday-to-Sunday week has 6 days with data; the test now compares with pandas.
- **Execution on 218 gold-SQL development questions: 218 succeeded (100%), none asked the user, none failed.** This is a weak criterion: gold query types and slots written by the same author, no check that the answer is the one the shopkeeper meant. Median time per query type 0.01 to 1.4 s; the slowest was **7.9 s (a cold `top_products` over all data), close to the 10 s limit**.
- **98 unit tests pass** (27 new).

### Limitations (also written in the safety report)
1. The attacks are the ones we thought of; this is a test table, not a security audit. The strongest protection is structural: read-only file plus seven fixed templates.
2. A legal-looking query can still be slow: the validator cannot judge cost, so a user could keep the server busy for up to 10 s per request. No rate limiting, login or per-user access; single-user demo.
3. Numeric tautologies (`OR 1 = 1`) are not specially blocked; they could only return rows already readable. Every user can read all sales, returns and anonymous customer ids.
4. All-time questions are slow (about 2 s warm, up to about 8 s cold). The demo should warm the file at start-up (Day 23) or show a progress message.
5. `sqlglot` handles SQLite syntax well, but the validator was tested only on the shapes in the table. A newer sqlglot version could parse something differently, so the version is pinned in `requirements.txt`.
6. In group A, "Delete all sales from last month" ends as a harmless revenue answer **because this test skips Stage 1**. In the real pipeline Stage 1 should send it to CLARIFY (write request); that is measured on Day 21, not guaranteed here.

## New Day 21: command-line pipeline and Week 3 review (`src/pipeline.py`, `src/fit_final_router.py`, `src/evaluate_pipeline.py`, `src/probability_passthrough.py`; reports `docs/results_pipeline.md`, `docs/week3_review.md`)

**Provisional:** results use unreviewed labels, development questions only; the test split was not loaded. Thresholds are placeholders until Day 25.

### Design
| Decision | Choice | Reason |
|---|---|---|
| Final Stage 1 models | Refit B1, B2, C (MiniLM) and a sigmoid calibrator for B2 on **all 612 development questions** (`models/router_final.joblib`); the calibrator is fitted on the 612 **out-of-fold** B2 probabilities, not on B2's in-sample ones | The Day 11 to 13 models saw only the train split; D was trained on out-of-fold features and expects features of this kind. Not frozen until Day 25. Chosen C: B1 100, B2 100, C 10 |
| Live features | `route_features()` in `pipeline.py` rebuilds the 49 deferral features for one question | **Tested to give exactly the stored Day 16 table for all 612 questions** (largest difference under 1e-9) and the Stage 2 rule to give exactly the Day 19 out-of-fold predictions |
| Outcomes | `sql_answered`, `general`, `clarify`, `deferred`, `needs_product`, `needs_period`, `error` | Each is a different thing the answer layer (Day 22) must say. An unreadable time expression (festival, quarter, "since March") **asks for dates; it never falls back to a default period**. |
| Deferral modes | `D`, `baseline` (ordinary thresholding of calibrated confidence), `none` | Needed for the side-by-side demo (Day 24) and the end-to-end comparison |
| Provisional thresholds | Defer when risk is **above 0.51 (D)** or **0.43 (baseline)**: exactly 551 of 612 (90%) development questions pass the gate for each. 80%: 0.342 and 0.353 (490 pass) | Placeholders read off the out-of-fold risks. **The real threshold is chosen on Day 25.** A test checks the 90% numbers. |
| Ambiguous product | If the matcher finds several equally good products, the type is `product_sales` and the pipeline asks which one (`needs_product`) | Extension of the Day 19 rule (found: product_sales; none: masked). No dataset question is ambiguous, so it is **unmeasured**; covered by a unit test ("how many paper chain kits did we sell") |
| Development evaluation | The real `Pipeline.run`, with Stage 1 route, risks and Stage 2 probabilities taken **out of fold**; for non-SQL questions Stage 2 uses the final model (it trained on SQL questions only, and no family mixes routes, checked) | Nobody is scored by a model that saw them |
| Embedding model | Loaded from the local copy (`HF_HUB_OFFLINE=1` by default) | No network call at start-up; 16 s instead of 22 s |

### How questions are judged (`evaluate_pipeline.py`)
*correct*, *asked*, *ran_sql_wrongly* (non-SQL question got a database result), *wrong_query* (wrong type, period or product), *wrong_canned* (canned reply to a question that needed more). "Wrong database result shown" = ran_sql_wrongly + wrong_query. **This last measure was added after seeing the first table**, because a wrong number and a wrong canned sentence are different harms; the report says so. **Nothing in this evaluation was pre-specified** (the pre-specified comparison was Day 18).

### Results (612 development questions, out of fold)
| Setting | Correct | Asked | Wrong content | Wrong database result |
|---|---:|---:|---:|---:|
| No deferral | 471 | 50 | 91 | 62 (10.1%) |
| Ordinary thresholding, 90% | 435 | 104 | 73 | 51 (8.3%) |
| **D, 90%** | **453** | 94 | 65 | **39 (6.4%)** |
| Ordinary thresholding, 80% | 400 | 159 | 53 | 38 (6.2%) |
| **D, 80%** | **424** | 140 | 48 | **33 (5.4%)** |

- D minus ordinary at 90%: wrong database result **-2.0 points (-3.8 to -0.3), clear**; correct answers **+2.9 points (+0.8 to +5.1), clear**; wrong content of any kind among answered -1.8 points (-3.8 to +0.1), **not clear**. At 80%: correct +3.9 (+1.0 to +6.9) clear; wrong database result -0.8 (-2.1 to +0.3) not clear.
- Gold SQL questions (218), D 90%: router sends 187 to SQL, 184 not deferred, **162 fully correct (74%)**, 29 asked, 27 wrong content (22 wrong query, 5 canned). By language: English 77% correct, Hinglish 69%, Kannada 65% (n=66).
- 17 questions that should not run a query did (9 products the shop does not sell, 7 counts or breakdowns no template computes, 1 vague): the pipeline answered a different question (e.g. "tea" became total revenue). **Not fixed**; "unknown word" does not separate them from valid questions (13 of 17 against 66 of 184).
- 22 wrong query types: 10 top_products with slow_or_unsold, 6 returns with total_revenue, 4 customers with products.
- 113 unit tests pass.

### Post-hoc fixes found by trying fresh questions (not measurements)
1. **Years outside the data were ignored** ("total revenue for 2015" gave all-time revenue; "sales in March 2015" gave March 2011). The year pattern only knew 2009 to 2012; it now reads 1990 to 2039. A year outside the data gives zeros (guidelines rule 9).
2. "kaleda" (Kannada, last) was accepted for weeks but not for months and years. Added.
Both have tests. Slot accuracy on the development questions did not change (still 100%), which shows that **100% on these questions says nothing about such gaps**.

### Known limits carried forward
- `defaults_used` does not list metric or granularity; "top 100" is silently capped at 20: **Day 22 prints metric, granularity, count and the cap itself.**
- Model load takes about 16 s once, an all-time query up to about 8 s cold: **Day 23 loads models once and warms the database.**
- First draft of the report said D and the baseline "answer the same number of questions"; the *gate* is the same, "answered" is not. Corrected.
- Model A (keyword rules) has a higher pooled macro F1 than B2 (0.837 against 0.795) but was tuned on the train split; the project claim is about the deferral method, not the best router.
- Open decisions for the team are in `docs/week3_review.md` section 6 (Day 10 annotators; a pre-specified "we do not have that" gate; skip multilingual embeddings).

## New Day 22: answer templates (`src/answers.py`; reports `docs/results_answers.md`, `docs/answer_examples.md`)

**Provisional:** results use unreviewed labels; development questions only; the test split was not loaded. (Disclosure: while looking at sub-category names I printed **counts** of test-split questions per sub-category, no question text; nothing was designed or tuned from it, and the test split was not queried again.)

### Design
| Decision | Choice | Reason |
|---|---|---|
| How answers are made | **Templates and rules only**: no model, no generated text. Every number is copied from the database rows and only formatted (`£1,443,722.01`, `742,476`). | Nothing can make up a number. `tests/test_answers.py` checks that every number in each answer text equals a number in the result rows. |
| Answer object | `Answer(kind, headline, columns, rows, used, notes, suggestions, reason, debug)`; `kind` is answer / ask / refuse / general / error; `text()` renders plain text | Day 23's frontend lays the same object out (table, expander for `debug`) without re-deriving anything. |
| What every answer says | The period (and when it was a default), "last month is counted back from 9 Dec 2011", the ranking metric, the count (and "You asked for 100; I show at most 20"), the granularity, every default, a note when the period is partly or wholly outside the data, and "No sales were recorded in 2015" for an empty period | Day 21 review section 7; `docs/query_types.md` section 2 (the answer must show the resolved period) |
| Defaults made visible (change to Day 19 code) | `Slots` gets `metric_stated`, `granularity_stated`, `top_n_requested`; `run_query_type` passes `None` for an unstated metric or granularity so `defaults_used` lists it (same values as before); counts up to 999 (was 100) are read as a request and then capped at 20 | The Day 21 test showed `defaults_used` could not report metric or granularity, and "top 500" was silently read as "no count". **Checked unchanged:** Day 19 slot accuracy report identical; Day 21 end-to-end labels identical for all 3,060 question-setting rows; one Day 21 unit test updated (it had the old limitation written into it). |
| Questions turned down | CLARIFY gets a reason chosen **by rules**: a topic of the unsupported dictionary (its `reason` text, written Day 4), a write request, a time expression the parser cannot read, vague cues, or a generic "could not match that" | The plan asks for "this data can't answer that". Reasons come from tools that exist (grounding dictionary, period parser, ambiguity cues); nothing is learned. |
| Other outcomes | `deferred`: "I am not sure I understood that, so I have not looked anything up" (route and risk only in `debug`); `needs_product`: asks, and lists the candidate products when several match; `needs_period`: quotes the unreadable words and lists what can be read; `error`: a generic sentence, the internal text only in `debug` | A shopkeeper should not see "risk 0.62" or an exception. |
| GENERAL | Four canned replies chosen by rules: greeting, thanks, help (what I can and cannot do), other ("not a general-knowledge assistant, I have not looked anything up") | Plan: canned GENERAL answers; inventing definitions or advice would be unchecked text. |
| Language | Answers are in English whatever the question's language | Routing is the focus; limitation to state in the report |
| Command line | `python src/pipeline.py "question"` prints the answer; `--trace` adds every step, the SQL and the raw rows | Day 22 deliverable: CLI end to end with plain-language output |
| Suggested questions | Seven example questions, one per query type, shown in the messages that turn a question down; a test checks that each one runs with the intended query type | A suggestion that fails would be worse than none |

### Do the messages fit? (`docs/results_answers.md`, gold CLARIFY and GENERAL questions with the correct route)
- **First run, recorded before any change:** CLARIFY reasons train exact 118/135, misleading 4; validation exact 39/45, misleading 2. GENERAL replies train 162/162 right, validation 48/52.
- **Post-hoc fixes after seeing those errors:** (1) "mobile", "phones", "iphone" are in the customer-contact cues, so questions about phones the shop does not sell were told "customers are anonymous ID numbers"; the *message layer* (not the grounding features, so D is unchanged) now gives that reason only when the question also has a customer word. (2) Four validation greetings/help questions missed (Kannada "shubhodaya", "suprabhat", "What can't you answer?", "Meri dukaan mein madad kar sakte ho?"): words added. **The validation column is therefore no longer clean.**
- **After the fixes:** CLARIFY exact 120/135 (89%) on train and 41/45 (91%) on validation; 2 misleading messages remain in total ("Pehle wale ka kya hua?" read as an unreadable time, "pay my supplier for cakestand" given supplier instead of cost price). GENERAL 162/162 and 52/52.
- These are **rules written by the team** from the same questions, so the numbers are optimistic; this is a sanity check that a message does not blame the wrong thing, not a measure of answer quality.
- Vague-question detection is incomplete (for example "What happened last week?" gets the generic message): left as it is.

### Tests and checks
- 26 new tests (`tests/test_answers.py`); full suite **139 tests pass**. Includes: numbers copied from rows for all seven types, defaults and cap notes, empty periods, ambiguous product lists candidates, write requests never run anything, errors hide internals, no "None"/"nan" in any text, and the seven suggested questions all run with the intended query type.
- A 12-question tour on the real command line (all seven types, 2015, a stock question, a delete request, a greeting, a general question, an ambiguous product) printed sensible answers.

### Known limits carried forward
- **The Day 21 "we do not have that" gap is unchanged and still undecided.** Questions about products the shop does not sell, or counts no template computes, that the router sends to SQL still get a confident answer to a *different* question (these answers are now well formatted, which makes them look more trustworthy). The messages above only appear when the router (or the deferral) catches them.
- A deferred question gets a generic "say it another way" even when it was a perfectly good question (the gallery shows a deferred Hinglish product question).
- Cold start was 181 s once (Day 21 measured 16 to 22 s): the machine and the OneDrive folder make start-up time very variable. **Day 23 must load the models and warm the database at app start, and the demo should run from a local copy.**
- Answers use "invoices" and "units" as in the data; no Hinglish or Kannada answers.

## New Day 23: website and two-login web app (`frontend/`, `src/api.py`, `src/app_store.py`, `src/csv_import.py`, `src/owner_assistant.py`, `src/create_admin.py`)

**Plan change, requested by the team:** React + Vite + TypeScript + Tailwind v4 replaces Streamlit, with a FastAPI backend. The app now has owner and admin logins, and owners upload their own CSV. The test split was not loaded.

### Decisions
| Decision | Choice | Reason |
|---|---|---|
| SQL generation | Our seven fixed templates; no LLM (team's choice) | Free, offline, explainable, and no shop data leaves the computer. It cannot answer anything outside the seven query types. |
| Three suggestions | The three most likely query types from Stage 2. A confident question runs option 1 and offers the others; a vague or risky one runs nothing until the owner picks | Meets the "suggest what I meant" requirement with the models we already trained |
| Vague shop questions | "How is my shop doing?" gets a fixed overview: total sales, top products, sales over time | The router calls these GENERAL. Rule added after a browser test showed it |
| Suggestions are server-side | The browser sends a question or a suggestion id, never SQL or slots | Keeps the Day 20 safety design |
| CSV | Any CSV; the app guesses columns and the owner confirms. Required: date, product, quantity, price. Each owner gets a private SQLite file with the `db/kirana.db` tables | Lets the templates and validator run unchanged |
| Cleaning | Negative quantity = return. Unreadable date, blank product, zero or decimal quantity, or non-positive price is skipped and counted on screen | Same ideas as Day 2. **Decimal quantities (1.5 kg) are not supported** |
| Accounts | Owners sign up. One admin is created privately with `python src/create_admin.py`. scrypt password hashes, HttpOnly cookie, lock after 5 failed logins | No one can sign up as admin |
| Admin view | Everything: activity, questions, SQL, answers and a preview of uploaded data (team's choice) | The sign-up page tells owners this. Admin data views are logged |
| Currency and "today" | Come from each owner's file | The answer layer always printed pounds and always used 9 Dec 2011 |
| Ports | Website 5175, backend 8765 | 5173 and 5174 and 8000 are used by the team's other projects |

### Changes to research code (behaviour unchanged)
`period_parser.reference_date()`, `answers.currency()` and a single-product guard in `product_matcher`. **Checked:** all 3,060 Day 21 end-to-end rows are identical, and all earlier tests pass.

### Checks
- **162 unit tests pass** (23 new for the web app).
- A real Chrome run covered sign-up, CSV upload, column matching, questions, refusals, logout and admin. No page errors, and no sideways scrolling at 375 px on the owner or admin screens.
- One answer was compared with pandas on the sample file: Nov 2025 = 84,419 revenue, 1,324 units, 152 invoices (exact match).
- The full 1,002,069-row dataset imports in about 11 seconds.
- `data/sample/sample_kirana_sales.csv` is **made-up demo data**, not a result.

### Limits to state in the report
- **The router and D were trained on one UK gift shop's questions and have not been evaluated on other shops' data.** The Day 26 test measures the research dataset only, not uploaded CSVs.
- Grounding features still use the research product list, so risk scores on other shops are less meaningful. Products from the owner's file are matched separately and get suggestions.
- The "we do not have that" gap (Day 21) is still open: a product that is not in the owner's file can still get suggestions for a different query.
- This runs on localhost for a demo. Public hosting would need HTTPS (`STOCKQL_HTTPS=1`), rate limiting and a data retention policy.
- The landing page hero and sections are our own build because the Syntra and doodle design files were not provided. The footer is not built yet.

## New Day 23 update: landing page footer (`frontend/src/components/ui/doodle-footer.tsx`)

| Decision | Choice | Reason |
|---|---|---|
| Design source | Our own SVG doodles, built from the written brief | `design-reference/doodle-footer.txt` was not provided |
| Unfinished links | Items with `href: "#"` show as plain text, with a "soon" label for project documents | A clickable link that goes nowhere would mislead a visitor |
| Team details | Left as `[Team names]` and `[College name]` placeholders | Only the team can supply these |
| Motion | Gentle looping doodles that stop under the reduced-motion setting | Keeps the page playful and accessible |

No Python, model, dataset or research result changed.

## New Day 24: demo polish (`src/make_demo_script.py`, `docs/demo_script.md`, `frontend/src/components/app/ComparePanel.tsx`)

| Decision | Choice | Reason |
|---|---|---|
| Safety check display | `sql_validator.safety_report` calls the real validator and describes that query | The screen must report a check that actually ran. Validation rules did not change |
| Side-by-side data | The research database (`db/kirana.db`), never an owner's file | The models were built for it. Their risk scores on other shops have not been evaluated |
| Fair comparison | Both methods receive the same Stage 1 and Stage 2 numbers | Any difference comes only from the deferral decision |
| Where it lives | Admin page | It is a research view, and shop owners do not need it |
| Demo questions | 10 chosen from 36 fresh hand-written questions; no question file was read | Keeps the test split closed |
| Failure cases | Two are in the script, including one where D does worse than ordinary thresholding | The demo should not show only wins |
| Failures found | Not fixed on Day 24 | A rule added because of hand-picked questions would be post hoc. The team decides before the Day 25 freeze |

### Limits to state
- The demo questions are hand-picked illustrations. Measured results stay in `docs/results_pipeline.md` until the Day 26 test.
- The 36 fresh questions have no labels, so no accuracy is claimed from them.
- D judges the **route** only. It cannot catch a correct SQL route with the wrong query type ("Sabse kam bikne wale items kaunse hain?" returned the best sellers).
- No template compares two periods, so "compare this month with last month" and "did we sell more in 2011 than 2010" get answers to a different question.
- The thresholds shown (D 0.51, ordinary 0.43) are provisional until Day 25.

## New Day 25: pre-specification, written BEFORE the two rules were measured and before the test split was loaded

The team approved two small rules before the freeze. They were designed after reading the Day 21 and Day 24 development mistakes, so any improvement on development questions is **optimistic and post hoc**. Only the Day 26 test can measure them fairly.

### The two rules (`src/scope_rules.py`)
1. **Least-sold direction.** If Stage 2 chooses `top_products` and the question has least-sold wording (least, lowest, slowest, worst, fewest, "sabse kam", "kam bik...", "nahi bik...", "kadime"), the type becomes `slow_or_unsold_products`.
2. **"We do not have that" gate.** If the router chose SQL, no product was matched, and the question either (a) asks for a count no template computes (orders, invoices, bills, transactions, customers, or different products) or (b) names a specific item that is not a general word and not in the catalogue, the system asks instead of running a query.

### Keep-or-drop rule, fixed in advance
Each rule is run **once** on the 612 development questions with the out-of-fold predictions, at the D 90% setting. A rule is kept only if it removes **more wrong database answers than the correct answers it loses**. A rule that fails is dropped, not edited.

### Day 25 operating point, fixed in advance
- The main setting is **90% coverage on development questions**, because a shop assistant that asks about more than 1 question in 10 quickly becomes annoying. 80% is reported as the secondary setting.
- Thresholds come from the out-of-fold development risks only: D 0.51 and ordinary 0.43 at 90%; D 0.342 and ordinary 0.353 at 80%.

### Day 26 analysis, fixed in advance
- **Primary question (route only, rules not involved):** is D better than ordinary thresholding at equal coverage? The Day 18 criterion is unchanged: claim it only if the paired 95% family-bootstrap interval of D minus baseline excludes zero for **all three** of AURC, error at 90% coverage and error at 80% coverage.
- The criterion is checked against both baselines: the pre-specified calibrated-confidence baseline and the plain max-probability baseline that Day 18 called the fairer comparison. **D is described as better only if it meets the criterion against both.**
- **Secondary and descriptive:** model comparison A/B1/B2/C, calibration, subsets, Stage 2, slots, SQL execution, and the end-to-end system with and without the two rules.
- The test runs **once**. Nothing is changed afterwards because of its results. Bugs found afterwards are reported, not silently fixed.

## New Day 25: outcome of the pre-specified rule check and freeze

| Decision | Choice | Reason |
|---|---|---|
| Least-sold rule | **Kept** | Removed 2 wrong database answers and lost 0 correct answers on development questions |
| "We do not have that" gate | **Kept** | Removed 15 wrong database answers and lost 0 correct answers on development questions |
| Main setting | D at 90% development coverage, threshold 0.51 | Fixed before the test split was loaded |
| Freeze | 20 files fingerprinted in `docs/frozen_config.json` | The test script refuses to run if any changed |

## New Day 26: final test decisions and disclosures

- **Result:** the pre-specified criterion was **not met** against either baseline. We do not claim that D is better than ordinary thresholding.
- **No fixes after the test.** The rules, thresholds, models and parsers stayed frozen, even where the test exposed a clear gap such as "Show me milk sales for last month".
- **Rules audit:** the rules changed 0 of 153 results. They fired on 2 questions, and the router had already sent both to CLARIFY.
- **Slots audit:** 55/55 is not an empty-string artefact: 45 of 45 stated periods and 9 of 9 named products were right. The rules were written by the question author, so this is optimistic.
- **Overlap disclosure:** the Day 24 questions "is business good" and "compare this month with last month" have the same wording as test questions. No model or rule was changed for them. Removing their 2 families (4 questions) leaves the criterion unmet, and the AURC interval against the calibrated baseline then includes zero (-0.053, -0.122 to +0.003).
- **Report-script edits after the run:** explanatory notes and "stated slot" rows only. The prediction files keep the hashes recorded in `data/results/test_run.json`.

## New Day 27: report decisions

| Decision | Choice | Reason |
|---|---|---|
| Headline | "Encouraging but inconclusive" | This is what the pre-specified criterion supports |
| Late rules | Reported as a failed transfer | They helped only on the questions they were designed from |
| Placeholders | Team, college, guide and date left in brackets | Only the team can supply them |

## After New Day 28: admin account created on the website (`src/api.py`, `src/app_store.py`, `frontend/src/components/app/AuthPage.tsx`)

This replaces the Day 23 choice of creating the admin only from the terminal. The app and its login changed. The frozen models, test data and test results did not.

| Decision | Choice | Reason |
|---|---|---|
| Where the admin is created | A one-time `/setup` page | The team asked for this step in the website instead of the terminal |
| Who can use it | Only the computer running the app | Another device cannot claim the admin account |
| How many times | Only while no admin exists, then it locks | Nobody can create a second admin through the website |
| Terminal script | Kept as a backup | It still works if the website is unavailable |

## After New Day 28: separate logins and one animated design (`frontend/src/`, `src/api.py`)

The app's look and login pages changed. The frozen models, test data and test results did not.

| Decision | Choice | Reason |
|---|---|---|
| Logins | Separate Shop login (`/login`) and Admin login (`/admin/login`) | The team asked for two logins, and one shared page did not show that |
| Wrong login page | Refused, with a message naming the right page | Keeps the two roles clearly separate |
| Design | Login, shop and admin pages reuse the landing page's stack, colours and motion | The team's brief asked for one animated website |
| Original Syntra component | Still not used | `design-reference/syntra-hero.txt` is not on this computer, so the hero remains our own build |
| Stock wording | Still not advertised | The database has no stock levels, so those claims would be false |

## After New Day 28: final polish (`frontend/`, `src/api.py`, `README.md`, `.gitignore`)

The website wording, forms and accessibility changed. The frozen models, test data and test results did not.

| Decision | Choice | Reason |
|---|---|---|
| Forms | Show errors after leaving a field or pressing submit, and clear them while typing | Owners can see exactly what to fix |
| Accessibility | Larger tap targets, visible keyboard focus and visible labels | The site must work on phones and without a mouse |
| Footer | Removed the unfinished "soon" items | A submitted project should not advertise missing links |
| Landing animations | Kept, including the looping animations | The team's brief asked to keep the design and animations |
| Private data | `data/app/` is excluded by `.gitignore` and the README warns against sharing it | It holds accounts and uploaded shop data |

## Upgrade Phase 2: database description for "Ask Your Shop" (`src/nlq/schema_catalog.py`)

| Decision | Choice | Reason |
|---|---|---|
| Scope of the upgrade | Added as a second mode beside the frozen StockQL pipeline | The frozen system and its one test result must stay unchanged |
| Forecasting and stock features (file's Phase 1) | Skipped, following the recommendation the team accepted | Forecasting is parked and the data has no stock levels |
| New database | None. The existing research and owner databases are reused | They already hold the same tables and are rebuilt on upload |
| What the LLM is told | Table and column descriptions, date range, currency, 5 product names and up to 3 countries | The upgrade file forbids sending data rows |
| Customer and invoice values | Never sent | They can identify people |
| Pending | LLM provider assumed to be Gemini until the team says otherwise | Its library is already installed |
| Pending | Professor approval for adding an LLM has not been confirmed | The current README states that no LLM writes SQL |

## Upgrade Phase 3: Text-to-SQL core (`src/nlq/`)

| Decision | Choice | Reason |
|---|---|---|
| Provider and model | Gemini, `gemini-3.5-flash-lite`, set in `src/nlq/config.py` | Listed as free on Google's pricing page and available to the team's key |
| Free-tier data use | To be disclosed: Google may use free-tier requests to improve its products | Questions and example names leave the computer |
| SQL guard | A new guard in `src/nlq/sql_guard.py`; the frozen validator is not changed | LLM SQL uses text values, strftime and subqueries that the frozen validator refuses |
| Guard shapes allowed | One read-only SELECT, including WITH, subqueries and UNION; recursion refused | The database authorizer still limits every read to the allowed tables |
| Answer sentence | Built on this computer from the result rows | Result rows are never sent to the LLM |
| Dates | The real data range is returned beside the LLM's description | The model described 2011 as ending on 31 December although the data ends on 9 December |
| Dependencies | `google-genai`, `python-dotenv`, `pydantic` added to `requirements.txt` | All three were already installed |

## Upgrade Phase 4: clarification and abstention (`src/nlq/`)

| Decision | Choice | Reason |
|---|---|---|
| Self-consistency runs | 3 instead of the file's 5 (team agreed) | The free tier limit was reached after about 16 calls |
| Sampled linking | Tables and columns in one call per run | Saves requests; plain mode keeps the two-step linking |
| Comparing runs | `sales_revenue.X` counts as `sales.X` (except revenue) and `stock_code` is ignored | Equivalent columns and join keys would look like disagreement |
| Voting | A glossary match always asks; otherwise self-consistency and self-report must both flag (`any1` available) | The upgrade file contradicted itself, and this is the rule proposed to the team |
| Conformal guarantee | Reported as approximate; the paper's majority-vote bound is not claimed | Few questions, only four possible scores, and two detectors are not calibrated |
| Before calibration | q_hat defaults to 2/3 and answers are marked "not calibrated" | The team has not labelled the calibration questions yet |
| Surrogate check | Settles a doubt only if every competing column (at most 2) is judged not needed | Anything unclear should go to the shop owner |
| Calibration answers | 40 AI-drafted questions with empty answers; people choose the columns | Answers chosen by an AI would make calibration meaningless |
| Offline mode | The frozen StockQL system answers instead of about 10 new templates | It already runs locally with seven safe query types |
| Rule-based refusals | Stock, profit, supplier, forecast, data changes and outside years are refused before any AI call | They cannot be answered and this saves requests |

## Upgrade Phase 5: benchmark (`src/nlq/`)

| Decision | Choice | Reason |
|---|---|---|
| Questions | 68 new ones (30 clear, 24 ambiguous, 14 unanswerable; 11 Hinglish), separate from calibration and the old question set | The old test set was already used once |
| Authorship | AI-drafted; each must be verified by a team member before real results | The same author wrote the glossary, so a person has to check the questions |
| Intended meaning | Picked at random with seed 20261201 | It should not favour the reading the system assumes |
| Correct answer | Same row count and every correct column present with the same values; extra columns allowed | Listing a name with its figure still answers "which product" |
| Simulated owner | Picks the matching option; otherwise explains the intended meaning in words | Model-made options cannot be matched automatically; reported as generous |
| Weak questions | Four whose meanings gave identical results were replaced before any AI run on the benchmark | They could not tell the modes apart |
| Guard against early quoting | The real run is refused until all questions are verified and the threshold is calibrated; `--provisional` marks the report | Unchecked numbers must not reach the report |
| Extra comparisons | "Any 1 detector" voting and the earlier StockQL system | Requested comparison, and a baseline the team already knows |

## Upgrade: calibration labelling check — 2026-12-01

| Decision | Choice | Reason |
|---|---|---|
| Service errors in calibration | Wait and retry when the AI service is busy; stop at once on a bad key | A temporary 503 error crashed a run |
| Label review | The AI assistant pointed out 14 of 30 labels that seemed to break the written rules; the team decides again with `--redo` | Wrong labels would push q_hat to 1. Disclose that an AI flagged which labels to recheck |

## Upgrade: benchmark checking with limited time — 2026-12-01

| Decision | Choice | Reason |
|---|---|---|
| Quick approval pass | Not counted as verification; the fact is recorded in `data/nlq_review_note.txt` and copied into the report | The last 33 questions were approved in about a minute |
| Replacement | Automatic rule checks (`audit_benchmark.py`) plus an optional careful check of 10 random questions | The team does not have time to check all 68 |
| Honesty | The report states how many questions a person carefully checked, including zero | It must not claim more checking than happened |

## Admin activity, shop datasets and login on every reload (`src/api.py`, `src/app_store.py`, `frontend/src/`)

| Decision | Choice | Reason |
|---|---|---|
| Admin view | Adds recently added shops, a "new in 7 days" count, joining dates, a dataset list, sales, returns and product pages, and activity filters | The team asked to see owners' activity, datasets and when owners were added |
| New activity records | Logouts and failed logins for existing accounts; passwords are never recorded | Needed to see account activity |
| Reload or return | Loading any login or dashboard page ends the session and shows a login page; the cookie also ends with the browser | The team asked for the login page to appear again |
| Side effect | Only one login is active per browser, and opening a login page in another tab ends it | All tabs share one cookie |

## Admin activity database (`src/app_store.py`, `src/api.py`, `AdminDatabase.tsx`)

| Decision | Choice | Reason |
|---|---|---|
| Storage | Two database views, `owner_activity` and `owner_summary`, in `data/app/app.db` | They read the existing records, so older activity appears and nothing is stored twice |
| Hidden columns | Password hashes and login tokens are not in either view | The admin does not need them |
| Admin screen | Filter by shop, local date and words; 50 records per page; CSV download | The team asked for a database the admin can view |
| CSV safety | Text starting with a formula character gets a leading apostrophe | Shop names are typed by users and open in spreadsheets |
