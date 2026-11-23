# Week 3 review (written on New Day 21)

Written for: the project team, as the honest status check before Week 4 (answers, frontend, final test).
Everything below uses **development questions only** (train + validation, 612). The test split has not been opened. Labels are still **unreviewed** (Day 10 is open).

## 1. The "Week 3 done when" checklist

| Required (DAYWISE_PLAN_v2) | Status | Evidence |
|---|---|---|
| D vs D-baseline risk-coverage results on development folds | **Done, criterion met** against both baselines | `docs/results_risk_coverage.md` |
| Ablations | **Done** | same file; grounding is the main driver, ambiguity cues and model disagreement add nothing clear |
| Stage 2 and slots evaluated | **Done** (measured separately, as the plan asks) | `docs/results_stage2.md`, `docs/results_slots.md` |
| SQL safety tests all block bad input | **Done: 98 of 98**, database file unchanged | `docs/safety_tests.md` |
| CLI pipeline runs | **Done** | `python src/pipeline.py "question"`; measured in `docs/results_pipeline.md` |

## 2. What the system does today, end to end

Out-of-fold predictions for every development question went through the real pipeline code (`src/evaluate_pipeline.py`). A question ends as *correct* (right route, and for SQL the right query type, period and product), *asked* (the system asked the user something) or *wrong content* (an answer that should not have been given).

| Setting | Correct | Asked | Wrong content | Wrong **database result** shown |
|---|---:|---:|---:|---:|
| No deferral | 471 (77%) | 50 | 91 (14.9%) | 62 (10.1%) |
| Ordinary thresholding, 90% coverage | 435 (71%) | 104 | 73 (11.9%) | 51 (8.3%) |
| **D (schema-aware), 90% coverage** | **453 (74%)** | 94 | 65 (10.6%) | **39 (6.4%)** |
| Ordinary thresholding, 80% coverage | 400 (65%) | 159 | 53 (8.7%) | 38 (6.2%) |
| **D (schema-aware), 80% coverage** | **424 (69%)** | 140 | 48 (7.8%) | **33 (5.4%)** |

(612 questions. The 90% / 80% settings use provisional thresholds that let exactly 551 / 490 questions through the deferral gate for both methods.)

**D against ordinary thresholding at the same gate (paired, 95% interval resamples families):**

| Coverage | Measure | D minus ordinary | Clear? |
|---|---|---:|---|
| 90% | wrong database result shown | -2.0 points (-3.8 to -0.3) | **yes** |
| 90% | correct answers | +2.9 points (+0.8 to +5.1) | **yes** |
| 90% | wrong content of any kind, share of answered | -1.8 points (-3.8 to +0.1) | no |
| 80% | wrong database result shown | -0.8 points (-2.1 to +0.3) | no |
| 80% | correct answers | +3.9 points (+1.0 to +6.9) | **yes** |

Read honestly: the clear, repeatable gain is **more correct answers at the same deferral rate**, and at 90% coverage **fewer wrong database results**. The gain is **smaller and less clear end to end than on the route-only measure of Day 18**, because D only knows about route mistakes, and a good share of the remaining mistakes come after the route.

**Where the 218 SQL questions go (D, 90%):** 218 gold SQL → the router sends 187 to SQL (31 are lost: 25 to CLARIFY, 6 to GENERAL) → 184 not deferred → **162 right query type, period and product** (22 wrong type) → **162 fully correct = 74%**. 29 were asked about, 27 got wrong content (22 wrong query + 5 canned reply).

**By language (D, 90%):** English 77% correct (n=427), Hinglish 69% (n=119), Kannada 65% (n=66). Kannada is about 22 families, so this is a hint, not a result.

## 3. What we can and cannot claim

**We can say**
1. On development questions, out of fold, the schema-aware deferral model D ranks the router's mistakes much better than ordinary confidence thresholding (AURC 0.051 against 0.096 plain and 0.125 calibrated; the criterion we fixed before running is met against both).
2. End to end, at the same deferral gate, D leaves more questions correctly handled than ordinary thresholding, and at 90% coverage fewer wrong database results.
3. The SQL path is safe by construction and by test: the database is opened read-only, question text never becomes SQL, 98 attack checks pass, the database file hash is unchanged, and the seven templates match an independent pandas calculation.

**We cannot say**
1. **That any of this holds on new questions.** The thresholds, the deferral features, the slot rules and the question set all come from the same authors/assistant, and the same 612 questions were used to design and to measure. The honest test is Day 26.
2. **That the labels are right.** Single annotator (an AI draft plus the team); Day 10 (second annotator, Kannada reader) is still open.
3. **That slot filling is robust.** It scored 100% on the development questions, but it is rules written from those questions. Typing ten fresh questions on Day 21 exposed **two real parser bugs** (see section 4). Treat 100% as "fits the dataset", not as "works".
4. **That the end-to-end advantage over ordinary thresholding is large.** The interval for wrong content of any kind includes zero.
5. Anything about Hinglish or Kannada beyond "numbers are lower and small".

## 4. Problems found on Day 21 (and what was done)

| # | Problem | What was done |
|---|---|---|
| 1 | **"total revenue for 2015" answered with all-time revenue; "sales in March 2015" answered with March 2011.** The period parser only knew the years 2009 to 2012 and silently ignored others. | Fixed after the fact (any year 1990 to 2039 is read, so a year outside the data gives zeros, as `docs/annotation_guidelines.md` rule 9 requires); tests added. Post-hoc: found by trying questions, not measured. |
| 2 | "kaleda tingalu" (Kannada, last month) fell back to all data: "kaleda" worked for weeks but not months or years. | Fixed after the fact; tests added. |
| 3 | **17 questions that should not run a query did** (D, 90%): 9 about products the shop does not sell (sugar, tea, soap, biscuits, laptops, rice), 7 asking for a count or breakdown no template computes (number of orders, distinct products, busiest weekday, number of invoices), 1 vague. The router said SQL, the pipeline then answered a *different* question (for example "tea" became total revenue). | **Not fixed.** The "unknown word" signal does not separate them from valid questions (13 of the 17 have an unknown word, and so do 66 of 184 valid SQL questions). A real fix needs a design decision, see section 6. |
| 4 | 22 questions got the wrong query type: 10 are top_products with slow_or_unsold_products, 6 returns_summary with total_revenue, 4 customers with products. Same pairs as Day 19. | Not fixed; known Stage 2 limit (88% accuracy). |
| 5 | 26 "wrong canned" cases are mostly the router sending a CLARIFY question to GENERAL (21). This is a lesser harm (text, not a number), but D does not catch these well. | Not fixed. Day 22's canned GENERAL answer should itself say what the system can and cannot do. |
| 6 | `defaults_used` does not list the metric or the granularity (the slot rules always return one), and a request for "top 100" is silently capped at 20. | **Fixed on Day 22**: the slot extractor now says whether metric and granularity were stated, `defaults_used` is complete, the requested count is kept (and "top 500" is no longer ignored), and every answer prints period, metric, count, defaults and any cap. |
| 7 | Speed: the embedding model takes 16 to 22 s to load once, then 0.2 s per question; the first all-time query on a cold database file took up to about 8 s. | Embedding model now loads from the local copy (no network call). **Day 23 must load models once and warm the database file at start-up.** |
| 8 | My statement that D and ordinary thresholding "answer the same number of questions" was wrong in the first report draft (the *gate* is the same, "answered" is not). | Corrected in `docs/results_pipeline.md`. |

## 5. Things that are weaker than they look

- **Model A (keyword rules) has a higher macro F1 than the router B2** on the pooled out-of-fold questions (0.837 against 0.795). A was tuned on the train split, so it is optimistic, and the project is about the deferral method, not the best router. We chose B2 on Day 14 because it gives probabilities. Be ready to explain this.
- **Deferral costs correct answers too.** At 90% coverage D turns 18 answers that would have been correct into questions (471 correct with no deferral against 453 with D) in exchange for removing 26 wrong content cases (91 against 65).
- **The 90% / 80% thresholds were read off the same development questions.** They are placeholders; Day 25 chooses the real one.
- **The deferral model was fitted on out-of-fold features but is applied to features from final models fitted on all 612 questions.** That is normal practice and the live feature code reproduces the stored table exactly (tested on all 612 rows), but a small train/serve difference cannot be excluded.

## 6. Decisions needed from the team

1. **Day 10 (second annotator and Kannada reader).** Still needed before the freeze (Day 25) and the clean test (Day 26). Without it the report must say: single-author labels.
2. **Should we add a "this is about something we do not have" gate for SQL answers (problem 3)?** Options: (a) leave as is and report it as a limitation; (b) add a small, **pre-specified** rule before Day 26 (for example: a SQL route whose question names a product-like word that matches no product, or asks for a count no template computes, becomes a clarification) and let the test split measure it honestly. Recommendation: (b), written down **before** Day 25 so it is not tuned on the test; it targets the largest end-to-end error group.
3. **Multilingual embedding model (C2).** Still undecided. Recommendation: skip it. B2 and D do the job, Kannada is a small subset, and there are 7 working days left.

## 7. Hand-offs to Week 4

- **Day 22 (answers):** show the resolved period, metric, granularity, count (and the cap) and every default; write messages for each outcome (`deferred`, `needs_product`, `needs_period`, `clarify`, `general`); the canned GENERAL answer says what the system can do.
- **Day 23 (frontend):** load the models once, warm the database, show the SQL and the route/risk.
- **Day 25 (freeze):** choose the threshold from development data only; list every file and model that is frozen; no parser or rule changes after that.
- **Day 26 (test):** `src/evaluate_pipeline.py` is the template for the end-to-end test table; the test run happens once.
- **Cut order:** nothing needs cutting yet. If time runs short, cut the side-by-side view (Day 24) before anything in the evaluation.

## 8. Re-running everything

```
python src/fit_final_router.py        # final Stage 1 models on all 612 development questions -> models/router_final.joblib
python src/pipeline.py "your question"   # command line (add --deferral baseline|none)
python src/evaluate_pipeline.py       # end-to-end development results -> docs/results_pipeline.md
python -m unittest discover -s tests  # 113 tests
```
