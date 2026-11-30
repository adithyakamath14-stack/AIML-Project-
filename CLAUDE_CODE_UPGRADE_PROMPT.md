# Prompt for Claude Code — "Ask Your Shop" (reliable Text-to-SQL + clarification engine) and forecast reliability upgrade

> Copy everything below the line into Claude Code, run from the project root (`AIML/`).
> Or save this file in the project root and type: `Read CLAUDE_CODE_UPGRADE_PROMPT.md and follow it.`

---

## Who I am and what this project is

I'm a beginner building an **ML-based inventory management system for small kirana stores** as my AI/ML project. Read `CLAUDE.md` and `README.md` first. They describe the project, and they take priority over this file if anything conflicts.

What already exists (or is planned) in the repo:
- **Data:** UCI Online Retail II (2009–2011, ~1.07M rows; columns Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country). Prices are in **GBP (£)**, not ₹. The dataset has **no stock levels**, so stock is **simulated** and must always be labelled as simulated.
- **ML:** weekly demand forecasting for the top 30–50 products (lag_1, lag_2, lag_4, ma_4, week of year, month), time-based split (last 12 weeks = test), naive / moving-average baselines, Linear Regression and Random Forest, and MAE/RMSE.
- **Restock logic:** safety stock, reorder point, and simulated stock with restock alerts.
- **App:** Flask API (including `/upload-sales`) and a React dashboard (Overview, Product forecast, Restock alerts).
- **Environment:** Windows 11, VS Code, PowerShell, Python 3.13.

## What I want you to build

Two upgrades, plus new features. They are based on two sources:

**Source 1 — Research paper:** *"Reliable Text-to-SQL with Adaptive Abstention"* (Chen, Chen, Koudas, Yu; SIGMOD 2025; arXiv 2501.10858). Key ideas to adapt:
1. **Schema linking first.** Before writing SQL, decide which tables, then which columns, the question needs. The paper shows most Text-to-SQL errors start here.
2. **Branching points.** These are the few places in a generation where the model goes wrong; there are usually only 1–2 per wrong answer. Detect them instead of trusting the whole output.
3. **Conformal prediction.** Use a held-out calibration set to pick a threshold so the true answer is inside the prediction set with probability ≥ 1 − α. The paper also uses a **majority vote across several calibrated detectors** (its mBPP, with a ≥ 1 − 2α bound).
4. **Adaptive abstention + human-in-the-loop.** When an uncertain point is found, the system does one of three things: **abstain**, **ask the user to confirm** a candidate table or column, or **ask the user for a hint**. A cheap **"surrogate" check** can resolve some cases before the user is bothered.
5. **Abstention-aware evaluation:** coverage, extra abstention rate (EAR), true abstention rate (TAR), false abstention rate (FAR), exact set match for schema linking, and execution accuracy.

**Source 2 — Akber Shaikh, "5 AI Engineer projects that will give you unfair advantage in 2026", Project 1: Text-to-SQL System with a Clarification Engine.**
- Users ask the database questions in plain English, and the system writes the SQL.
- **Clarification engine:** before generating SQL, it detects vague or ambiguous questions. Example: "Show me last month's best customer" — does best mean most orders, highest spend, or most repeat visits? The system asks a follow-up question and runs the query only after the user answers.
- **Benchmark** accuracy **with vs. without** the clarification engine and document the result.
- Stack: Python, PostgreSQL, **Pydantic structured outputs**, and a **free tier of Gemini / OpenAI / Groq**. Total cost ₹0.

**Important honesty note for the README:** the paper trains classifiers on the **hidden layers** of an open-weight LLM. Free API models are black boxes, so we **cannot** copy that exactly. We adapt the idea with black-box uncertainty signals (self-consistency sampling, a rule-based ambiguity glossary, and the model's own structured ambiguity flag), calibrated with conformal prediction. Say this clearly in the README and report, and never claim we reproduced the paper.

---

## Ground rules (follow these throughout)

1. **Inspect first, then plan, then wait.** Read the repo (structure, `src/`, `models/`, saved prediction files, Flask routes, React components). Then write a short plan listing the exact files you will create or change in each phase, and **stop and wait for me to type "go"**.
2. **One phase at a time.** After each phase: show what changed, tell me how to run it (PowerShell commands), run the tests, and wait for "go" before the next phase.
3. **Don't change the direction or stack.** Keep weekly forecasting, the top 30–50 products, the time-based split, Flask, and React. New dependencies are allowed only if they are small and pure-Python: `pydantic`, `python-dotenv`, `sqlglot`, `rapidfuzz`, `pytest`, and one LLM SDK (`groq` or `google-genai`). Before adding any, tell me why.
4. **Database:** use **SQLite** (built into Python, so nothing to install on Windows) as the default. Write the code so PostgreSQL could be swapped in via a `DATABASE_URL` setting, but **don't require** PostgreSQL to run. Mention PostgreSQL as an option in the README.
5. **API keys:** read them from a `.env` file (`GROQ_API_KEY` or `GEMINI_API_KEY`) via `python-dotenv`. Add `.env` to `.gitignore` and create `.env.example`. Never hardcode a key or print it. Keep the provider and model name in one config file. Check the provider's current docs for a free-tier model name; don't guess.
6. **Demo must never break:** if there's no API key, the rate limit is hit, or there's no internet, fall back to an **offline mode** (see Phase 4) and show a small "offline mode" badge.
7. **Privacy:** send the LLM only the **schema, column descriptions, and a few example values** — never full data rows. Run all queries locally.
8. **Safety:** every generated query goes through a SQL guard (Phase 3). **Read-only** database connection only.
9. **Honest labelling:** any answer that touches stock shows "Stock levels are simulated". Show currency as **£** (the dataset is UK). Resolve relative dates like "last month" against the **latest date in the data** (Dec 2011), not today's date, and state the date range used in every answer.
10. **Tests:** add `pytest` tests for all new logic in `tests/`.
11. **Explain like I'm a beginner:** for every new file, give 3–5 lines on what it does and why. Keep functions small with docstrings. I need to defend this in a viva.

---

## Phase 1 — Forecast reliability (paper idea → my ML model) — MUST

Apply the paper's conformal + abstention idea to the **demand forecasts**:
- `src/conformal.py`: hand-written **split conformal prediction** using numpy only (no extra library). Take the last few weeks of the **training** period as the calibration set (never the test weeks). Compute absolute residuals and the quantile `q̂` for α = 0.1. Prediction interval = `forecast ± q̂`. Clip the lower bound at 0.
- Report **empirical coverage** on the 12 test weeks per product and overall. It should be close to 90%; explain in the report why it may not be exact (seasonality breaks exchangeability).
- **Forecast abstention ("Needs your check"):** flag a product instead of giving a confident number when its interval is very wide relative to its forecast, it has fewer than 8 weeks of history, or its recent weeks are far outside the calibration range. Make thresholds config values.
- **Restock uses the upper bound:** reorder quantity is based on the conformal **upper bound** instead of the point forecast (safer against stock-outs). Keep the old method behind a flag for comparison.
- Save the intervals and flags into the existing precomputed prediction files and expose them through the existing Flask endpoints. On the dashboard, show the range ("12–18 units") and a "Needs your check" badge.

## Phase 2 — Shop database for questions — MUST

- `src/build_shop_db.py` builds `data/shop.db` (SQLite) from existing outputs. Suggested tables (adapt to what really exists):
  - `products(stock_code, description, abc_class, avg_price_gbp)`
  - `sales(invoice, stock_code, quantity, price_gbp, invoice_date, customer_id, country)` — cleaned rows (top products only if size is a problem)
  - `weekly_sales(stock_code, week_start, units, revenue_gbp)`
  - `forecasts(stock_code, week_start, forecast_units, lower_units, upper_units, needs_check)`
  - `restock(stock_code, current_stock, safety_stock, reorder_point, reorder_qty, stock_status, is_simulated)` — `is_simulated` is always 1
- `src/schema_catalog.py` holds one place that describes every table and column in plain English, including units (units vs £), example values, and synonyms (e.g. "sales" can mean units **or** revenue). This catalog is what the LLM sees.
- Rebuild the DB automatically after `/upload-sales` so questions see new data.

## Phase 3 — Text-to-SQL core with structured outputs — MUST

Pipeline in `src/nlq/` (one small file per step):
1. **Schema linking (two steps, like the paper):** first pick tables, then columns. The LLM returns a **Pydantic model**, e.g. `SchemaLink(tables: list[str], columns: list[str], ambiguous_terms: list[AmbiguousTerm], answerable: bool, reason: str)`. Validate it; if validation fails, retry once, then fall back.
2. **SQL generation** uses only the linked tables and columns. Pydantic output: `SQLAnswer(sql: str, assumptions: list[str], date_range: str, result_kind: Literal["number","table","chart"])`.
3. **SQL guard (`sql_guard.py`):** parse with `sqlglot`; allow a single `SELECT` only (no INSERT, UPDATE, DELETE, DROP, ATTACH, PRAGMA, or multiple statements); allow only known tables and columns; add `LIMIT 200` if missing; open SQLite with `mode=ro`; apply a query timeout. If the guard rejects the query → abstain with a clear message.
4. **Execute and answer:** run locally, then return the result, a one-sentence plain-language answer, the SQL (hidden behind "Show SQL"), the assumptions, and the date range.

## Phase 4 — Clarification engine + adaptive abstention (paper + video combined) — MUST

This is the heart of the upgrade. In `src/nlq/clarify.py` and `src/nlq/uncertainty.py`:

**A. Three ambiguity detectors (black-box versions of the paper's branching-point predictors):**
1. **Self-consistency:** run schema linking **K = 5** times (temperature ~0.7, or varied few-shot order). Each candidate table or column gets an agreement score = fraction of runs that chose it. Disagreement marks a branching point.
2. **Rule-based glossary (`ambiguity_glossary.yaml`):** known kirana and retail ambiguities with their options:
   - "best / top / most popular" → by units sold, by revenue (£), or by number of orders
   - "sales" → units or revenue
   - "last month / recently" → previous calendar month or last 30 days (relative to the data's end date)
   - "running out / low stock" → below reorder point or below safety stock
   - "fast-moving / slow-moving" → which threshold
   - "best customer" → spend, order count, or repeat visits (straight from the video)
   - product names matching several items (use `rapidfuzz` against `products.description`, e.g. "lantern" → 3 products)
3. **LLM self-report:** the `ambiguous_terms` field from Phase 3.

**B. Conformal calibration (paper Section 3.2, adapted):**
- Create `data/nlq_calibration.jsonl` (~40 questions with the **gold tables/columns** written by hand) and keep it separate from the benchmark test set.
- Nonconformity score for a schema element = `1 − agreement score`. Compute the conformal threshold `q̂` for α = 0.1, so the **prediction set** = all elements with score ≤ q̂. This is the set that contains the truly needed elements ~90% of the time.
- **Decision rule:**
  - prediction set == the linked set and no glossary or self-report flag → **answer directly**
  - prediction set contains extra competing elements (e.g. `quantity` vs `revenue_gbp`) or a glossary term fires → **ask a clarifying question** with 2–4 clickable options built from the competing elements or glossary options
  - question needs data that doesn't exist (profit margin, supplier names, cost price, anything after Dec 2011) or `answerable=False` → **abstain** with an honest explanation of what data is missing, and ask for a hint or a rephrase
- **Majority vote:** a branching point is flagged if **at least 2 of the 3 detectors** agree (the paper's mBPP idea). Make it configurable, and compare "any 1" vs "2 of 3" in the benchmark.

**C. Surrogate check before asking the human (paper's surrogate filter):** for borderline cases, make **one extra cheap LLM call** that asks "Is table X really needed for this question? yes/no", and ask the user only if it's still unresolved. Count how many questions this saves from asking.

**D. Conversation flow:** the clarification response is a Pydantic model `Clarification(question: str, options: list[Option], term: str)`. After the user picks an option, re-run linking with the choice injected as a constraint, then generate SQL. Ask at most **2 clarifying questions** per question. After that, answer with stated assumptions.

**E. Offline fallback mode:** with no API key or no network, use ~10 **template intents** matched by keywords + `rapidfuzz` (top products by units or revenue, sales of product X in period Y, products below reorder point, next week's forecast for X, slow movers, etc.). The **same glossary-based clarification still works offline**.

## Phase 5 — Benchmark (what makes it portfolio-worthy) — MUST

- `data/nlq_benchmark.jsonl`: **60–80 questions**, never used for calibration or few-shot examples. Each entry has: question, category (`clear` / `ambiguous` / `unanswerable`), gold SQL (for clear questions), the list of acceptable interpretations each with its gold SQL (for ambiguous ones), and the **intended interpretation** (so a **simulated user** can answer the clarification automatically). Include ~10 questions in **Hinglish** (e.g. "pichle mahine sabse zyada kya bika?").
- `src/nlq/evaluate.py` runs the benchmark in **four modes**: (1) plain Text-to-SQL; (2) + clarification engine; (3) + conformal abstention; (4) + surrogate check. Report:
  - **Execution accuracy**: result set matches the gold result for the intended interpretation
  - **Schema linking exact set match**
  - **Clarification rate** (how often we asked), and **useful-clarification rate** (asked when the question really was ambiguous)
  - **TAR / FAR** (abstained correctly on unanswerable questions vs. wrongly on answerable ones)
  - **Coverage / EAR** for the conformal detector on the calibration-style labels
  - average LLM calls and latency per question (cost awareness)
- Save results to `reports/nlq_benchmark.md` and `reports/nlq_benchmark.csv`, plus one bar chart (accuracy by mode). The headline line for my resume: **"Accuracy on ambiguous questions improved from X% to Y% with the clarification engine, while asking only on Z% of clear questions."** Use the real numbers; don't invent them.
- Use a fixed random seed and cache LLM responses to a local JSON file so reruns are reproducible and don't burn the free tier.

## Phase 6 — Flask + React integration — MUST

- `POST /ask` → `{question, session_id, clarification_answer?}` returns one of `answer | clarify | abstain` (Pydantic-validated JSON).
- React **"Ask your shop"** panel: a chat-style box, clarifying options shown as **clickable chips**, answer card with number/table/chart, "Show SQL" toggle, assumptions list, date-range line, "simulated stock" and "offline mode" badges.
- Keep the existing three pages working. If React integration runs late, the fallback is a CLI demo: `python -m src.nlq.cli`.

## Phase 7 — New features NOT in the paper or the video — SHOULD / OPTIONAL

Build in this order; stop wherever time runs out:
1. **Clarification memory / shop glossary (SHOULD):** when the shopkeeper answers "best = revenue", save it per shop in `data/shop_preferences.json`. Next time, don't ask again; say "Using your setting: best = revenue (change)". Measure how the clarification rate drops on a second benchmark pass.
2. **Verified-query library (SHOULD):** when the user marks an answer 👍, store the question → SQL pair. Use the nearest verified examples (`rapidfuzz` similarity) as **few-shot examples** and as an exact-match **cache** that answers repeated questions with zero API calls. The system improves with use, and that's a great viva point.
3. **Question → action (SHOULD):** answers about low stock or forecasts get buttons: "Add to supplier order list" and "Open restock alert". The supplier order list exports to CSV or WhatsApp-ready text.
4. **Answer explainer (SHOULD):** a 2–3 line plain-language "How I got this" explanation generated from the SQL (which table, which filter, which date range), readable by a shopkeeper who doesn't know SQL.
5. **Budget-aware reorder (OPTIONAL):** "I have £500 this week, what should I reorder?" → greedy pick by stock-out risk × margin proxy, using conformal upper bounds.
6. **Dead-stock and slow-mover alerts (OPTIONAL)** from `weekly_sales`.
7. **Drift / retrain alert (OPTIONAL):** after `/upload-sales`, if recent MAE or conformal coverage drops below a threshold, show "Model may be outdated — retrain suggested" (ties in with the existing "keep the new model only if MAE improves" rule).
8. **Festival what-if (OPTIONAL):** a slider "+X% demand for N weeks" that recomputes reorder quantities, clearly labelled as a scenario, not a prediction.
9. **Voice input (OPTIONAL):** a microphone button using the browser's built-in Web Speech API (no backend cost). Hindi/English.

## Phase 8 — Documentation and viva prep — MUST

- Update `README.md`: architecture diagram (Mermaid), how to run (PowerShell), `.env` setup, offline mode, and the benchmark table.
- `reports/reliability_summary.md`: forecast interval coverage, abstention counts, and the NLQ benchmark — with an explicit **"What we adapted from the paper and what we could not"** section (hidden-state BPP → black-box signals; exchangeability caveats; small calibration set means the guarantee is approximate).
- `reports/viva_qa.md`: 15 likely examiner questions with short answers. For example: why conformal and not just ±2σ? Why abstain instead of guessing? How is SQL injection prevented? Why SQLite? What if the LLM is down? Why is stock simulated? What does α mean? Why majority vote?
- Future Scope: PostgreSQL deployment, real billing-system integration, hidden-state BPP with an open-weight model, multi-shop support.

---

## Start now

Do the inspection and write the plan (ground rule 1). For each phase, list the files to create or change and the new dependencies. Flag anything in my repo that doesn't match the description above. Then **wait for "go"**.
