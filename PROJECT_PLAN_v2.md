# PROJECT PLAN v2 — READ THIS FIRST (supersedes project-context.md)

**Project title (working):** Schema-Aware Natural Language Query Routing for Kirana Shop Owners, with Calibrated Deferral

**One-line summary:** A kirana/inventory shop owner with no SQL knowledge types a question in plain English or Hinglish. The system decides whether to run a database query, answer directly, or ask for clarification. If it runs a query, it picks the right query template, fills in the details (period, product), executes it safely (read-only), and replies in plain language.

This is an AIML mini-project (20 marks). Faculty review result: **ACCEPTED WITH MAJOR REVISIONS** (details in section 3).

---

## 1. WHAT CHANGED (important for Claude Code)

The earlier context file (`project-context.md`) describes a **different project**: ML demand forecasting + inventory replenishment + React dashboard. **That is no longer the main project.**

| Item | Old plan (project-context.md) | New plan (this file) |
|---|---|---|
| Core ML task | Demand forecasting (predict units sold) | **Question routing/classification** (SQL / GENERAL / CLARIFY) |
| Second ML task | Replenishment / stock-out risk | **Query-type classification** (which template to run) |
| Prediction | Yes, core | **None in core.** Optional tiny moving-average forecast route only if time remains |
| Frontend | React.js dashboard | **Streamlit** demo |
| Backend | Python API | Not needed; Streamlit calls Python modules directly |
| Database | Pandas on CSV | **SQLite** built from the cleaned Online Retail II data |
| Models | Forecasting regressors | Keyword rules, TF-IDF + Logistic Regression, MiniLM embeddings + Logistic Regression |
| Novelty | Not defined | **Schema-aware deferral** (section 4) |
| Inventory/stock data | Simulate it | **Do not simulate in core.** Stock-level questions must route to CLARIFY because the data has no stock column |
| Metrics | MAE/RMSE etc. | Macro F1, calibration (ECE, Brier), incorrect-routing rate, coverage, risk-coverage curve |

### What stays from Day 1-3 (reuse)
- `dataset/online_retail_combined.csv` and the original XLSX (do not modify originals).
- Cleaning logic (duplicates, missing values, datetime conversion, handling of cancelled invoices and negative quantities). Output feeds the SQLite database.
- Understanding of columns: Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country.
- Project folder structure (extended below).

### What is parked (do not continue unless told)
- Demand-forecasting models, feature engineering for forecasting, baseline forecasting model.
- Replenishment logic, stock-out risk, reorder recommendations.
- React dashboard and backend API.
- Any simulated inventory table.

### Day 1-3 audit (Claude Code, do this first, before any new work)
1. List everything created in Days 1-3 (files, notebooks, scripts, outputs).
2. Classify each as **KEEP** (data cleaning, cleaned CSV), **PARK** (forecasting/feature work, move to `archive/`, do not delete), or **DISCARD** (only if clearly useless).
3. Report back in a short table. Do not delete anything without asking.

---

## 2. HONESTY RULES (non-negotiable)

- No performance improvement is claimed before experiments are run. Report results as observed, including negative or mixed results.
- Online Retail II is a **UK online wholesale gift retailer**, not a real kirana store. Always call it a "kirana-style retail transaction dataset" and list this as a limitation.
- The model is **not trained on the SQL data.** It is trained on **labelled questions**. The database tables, column names and product descriptions are used for schema matching (grounding), not as training labels.
- Any simulated or synthetic data must be labelled as such everywhere (code, report, demo, outputs).
- The question dataset is partly synthetic and manually written. State this as a limitation (single schema, mostly English with some Hinglish, small size).

---

## 3. FACULTY REVIEW — REQUIRED CHANGES AND HOW THIS PLAN ADDRESSES THEM

| # | Faculty requirement | How we address it |
|---|---|---|
| 1 | Strengthen novelty (schema-aware calibration / ambiguity-aware routing; explain difference from standard thresholding) | Schema-aware deferral model (section 4) |
| 2 | Improve dataset: ambiguous, out-of-scope, schema-dependent questions; annotation guidelines; balance; paraphrase families in one split | Section 6 |
| 3 | Stronger baselines: keyword rules, TF-IDF+LR, lightweight semantic classifier, identical splits | Section 7 |
| 4 | Rigorous confidence evaluation: calibration, incorrect-routing rate, coverage across thresholds, error-coverage trade-off | Section 8 |
| 5 | Clarify scope and safety: generated vs routed SQL; evaluate routing separately from SQL execution; read-only validated access | Section 9 |

**Priority recommendation from faculty:** show that the proposed method reduces incorrect routing at useful coverage levels compared with ordinary confidence thresholding. State the technical contribution and dataset limitations explicitly.

---

## 4. NOVELTY: SCHEMA-AWARE DEFERRAL

**Ordinary confidence thresholding (the baseline):** defer to clarification when the classifier's max probability is below a threshold.

**Proposed method:** train a small second-stage *deferral model* that predicts "the router is about to be wrong," using signals beyond classifier confidence:

| Signal | Meaning |
|---|---|
| Max probability, margin (top1 - top2), entropy | Standard classifier confidence |
| **Schema-grounding score** | Fraction of question content words matching table names, column names, synonyms, or product names/values in the database |
| **Ambiguity cues** | Vague words ("best", "recent", "top"), unresolved pronouns ("it", "that"), no entity or metric mentioned |
| **Model disagreement** | Whether TF-IDF+LR and the embedding classifier disagree |

Examples of why this differs from thresholding:
- "Who sold the most?" looks vague to TF-IDF but grounds well to `sales`/`quantity`, so it can be routed with more confidence.
- "How many packets of sugar are left?" sounds like SQL (classifier may be confident) but there is no stock column, so grounding is low and the system must defer/clarify.

**Hypothesis (not a result):** at equal coverage, schema-aware deferral gives a lower incorrect-routing rate than max-probability thresholding.

**Ablation:** deferral with only grounding, only ambiguity cues, only disagreement, and all combined.

---

## 5. SYSTEM ARCHITECTURE

```
Owner's question (English / Hinglish)
   -> preprocessing
   -> Stage 1: Router (SQL / GENERAL / CLARIFY) + deferral model
        - GENERAL  -> canned/template answer (routing is the focus, not answer quality)
        - CLARIFY  -> clarification message (ask for the missing detail, or say data is unavailable)
        - SQL      -> Stage 2
   -> Stage 2: Query-type classifier (one of 6-7 templates)
   -> Slot filling: period (rules/date parsing), product (fuzzy match to products table), top-N
   -> Template SQL -> validate -> read-only execute
   -> Template-based natural-language answer
```

Scope decisions (state these in the report):
- **SQL is template-based over a fixed schema, not LLM-generated.**
- **Answers are template-based**, not LLM-generated.
- No RAG. No external LLM dependency in the core.

### SQLite schema (built from the cleaned data)
- `products(stock_code, description)`
- `sales(invoice, stock_code, quantity, unit_price, invoice_date, customer_id, country)` (valid sales only)
- `returns(invoice, stock_code, quantity, unit_price, invoice_date, customer_id, country)` (cancelled invoices / negative quantities, kept separate, not blindly dropped)
- Optional views for revenue (`quantity * unit_price`).
- **No stock-level table in core.**

### Query types (templates)
1. `top_products` (period, N): best-selling items by quantity
2. `total_revenue` (period)
3. `product_sales` (product, period)
4. `slow_or_unsold_products` (period)
5. `sales_by_period` (day/month breakdown)
6. `top_customers` (period)
7. `returns_summary` (period)
8. *(optional, only if time remains)* `forecast_next_week` (product) via a simple moving average

Questions about stock left, profit/cost, supplier, or anything not in the schema are **CLARIFY / unsupported**.

---

## 6. DATASET PLAN (question dataset)

**Labels:**
| Gold route | Definition |
|---|---|
| SQL | Answerable from the schema with a read-only template query |
| GENERAL | Answerable without the database (e.g. "What is a reorder point?") |
| CLARIFY | Ambiguous, or database-sounding but not answerable from this schema |

Stage 2 label for SQL questions: one of the query types above. Also store slot annotations (period, product) where relevant.

**Size and balance:** target about 700-900 questions, roughly 35% SQL / 35% GENERAL / 30% CLARIFY, with hard cases in each class:
- GENERAL questions containing database words ("What is a primary key?", "What does stock turnover mean?")
- SQL questions with no obvious keywords ("Who sold the most?", "kya sabse zyada bika?")
- CLARIFY: vague ("Show me the best one"), unsupported ("How much stock is left?", "What is my profit?")
- Hinglish and typo variants.

**Sources:** own questions, teammates' paraphrases, Spider-style questions adapted to this schema, general/out-of-scope examples inspired by CLINC150/Banking77.

**Columns:** `id, family_id, question, route, query_type, period, product, annotator, notes`

**Annotation guidelines (one-page document, `docs/annotation_guidelines.md`):**
- If the answer needs a table/column that exists in the schema -> SQL.
- If it needs one that does not exist -> CLARIFY.
- If it needs no database -> GENERAL.
- Edge-case examples for each class.
- Two annotators label ~100 shared questions independently; report Cohen's kappa; resolve disagreements.

**Splits:** every seed question gets a `family_id` shared by all its paraphrases. Split by family, never by row (`GroupShuffleSplit` / `StratifiedGroupKFold`). Train / validation (calibration + deferral model) / test, plus mean +/- std over 5 group-aware folds.

---

## 7. MODELS / BASELINES (identical splits for all)

| Model | Description |
|---|---|
| A | Keyword rules |
| B | TF-IDF + Logistic Regression |
| C | Sentence embeddings (`all-MiniLM-L6-v2`) + Logistic Regression (CPU) |
| D (proposed) | Best of B/C + schema-aware deferral |
| D-baseline | Same classifier + ordinary max-probability thresholding |

D vs D-baseline is the core comparison.

---

## 8. EVALUATION PLAN

- **Routing:** accuracy, macro precision/recall/F1, confusion matrix, incorrect-routing rate (among answered questions), coverage.
- **Calibration:** reliability diagram, ECE, Brier score, log loss; uncalibrated vs `CalibratedClassifierCV` (sigmoid, isotonic) fitted on validation.
- **Threshold sweep:** e.g. 0.50 to 0.95 step 0.05; report coverage, incorrect-routing rate, deferral rate.
- **Risk-coverage curve:** D vs D-baseline on the same axes; AURC; error at 80% and 90% coverage.
- **Uncertainty:** bootstrap CIs or fold-wise std; do not claim a difference when intervals overlap.
- **Subset analysis:** ambiguous, schema-mismatch, keyword-confusing GENERAL, Hinglish.
- **Separately:** query-type accuracy (Stage 2) and slot-filling accuracy.
- **Separately:** SQL execution success, computed only on questions correctly routed to SQL.
- No test-set tuning. Fixed held-out test set.

---

## 9. SAFETY (SQL)

- Open SQLite read-only: `sqlite3.connect("file:kirana.db?mode=ro", uri=True)` plus `PRAGMA query_only = ON`.
- Only template SQL with bound parameters; validate with `sqlglot` or a strict check: single statement, `SELECT` only, allowlisted tables/columns.
- Reject `;` chaining and `DROP/DELETE/UPDATE/INSERT/ATTACH/PRAGMA`.
- Enforce `LIMIT` and a query timeout.
- Write a test table of injection-style inputs (e.g. "show sales; DROP TABLE sales") showing each is blocked.

---

## 10. TIMELINE (restart counting from "New Day 1"; Days 1-3 were spent under the old plan)

| Week | Work |
|---|---|
| **Week 1** | Day 1-3 audit; build SQLite DB from cleaned data (products/sales/returns); finalize schema + synonym dictionary; write annotation guidelines; collect first 300 questions with `family_id`; set up group-aware splits |
| **Week 2** | Finish dataset (700-900), kappa on shared subset; baselines A/B/C; calibration experiments |
| **Week 3** | Schema-grounding + ambiguity features; deferral model; threshold sweep and risk-coverage experiments; Stage 2 query-type classifier + slot filling; template SQL + validator |
| **Week 4** | Natural-language answer templates; Streamlit demo; ablations; safety tests; final evaluation; report and presentation |

**Cut order if time runs short:** (1) optional forecast route, (2) Hinglish extras, (3) ablations beyond the main three, (4) isotonic calibration. **Never cut:** dataset quality, family-based splits, D vs D-baseline comparison, safety tests.

---

## 11. REPOSITORY STRUCTURE

```
AIML/
├── dataset/ (online_retail_II.xlsx, online_retail_combined.csv, online_retail_cleaned.csv — originals untouched)
├── db/ (kirana.db, build_db.py)
├── data/ (questions.csv, splits/)
├── docs/ (annotation_guidelines.md, schema.md, limitations.md)
├── notebooks/
├── models/
├── src/
│   ├── clean_data.py            (kept from earlier)
│   ├── build_db.py
│   ├── schema_grounding.py
│   ├── baselines.py             (A, B, C)
│   ├── deferral.py
│   ├── query_templates.py
│   ├── sql_validator.py
│   ├── evaluate.py
│   └── app.py                   (Streamlit)
├── archive/                     (parked forecasting work)
└── README.md
```

---

## 12. HOW CLAUDE CODE SHOULD WORK ON THIS

- Beginner-friendly, step by step, **one task at a time**; name the exact files created or changed.
- Explain what code does and why. Give complete code when needed.
- Do not change the stack: Python, pandas, NumPy, scikit-learn, sentence-transformers, SQLite, sqlglot, Streamlit, matplotlib/seaborn.
- Do not start the forecasting, replenishment, React, or backend API work.
- Preserve original dataset files. Never delete files without asking.
- Environment: Windows 11, VS Code, Python 3.13, PowerShell.
- Keep the deadline in mind and aim for something demoable.
- **First task:** the Day 1-3 audit (section 1), then build `db/build_db.py`.
