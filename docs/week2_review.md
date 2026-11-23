# Week 2 review (New Days 8-14)

Written on New Day 14 (2026-11-18). It compares what DAYWISE_PLAN_v2 asked for with what exists, says what we now know, and lists what is weak.

## 1. "Week 2 done when" (from the plan)

| Requirement | Status | Evidence |
|---|---|---|
| Dataset frozen with kappa reported | **NOT DONE (blocked on a person)** | No second annotator has been named, so there is no kappa and nothing is frozen. The tools are built and tested (`make_annotation_sheet.py`, `compute_kappa.py`, `freeze_dataset.py`; see `docs/agreement_procedure.md`). I did not substitute an AI second pass. |
| A / B / C evaluated on identical splits | Done | Validation split (Days 11 and 12), then group-aware 5-fold cross-validation over 612 questions (Day 14). |
| Calibration results exist | Done | Day 13 (validation, cross-fitted) and the larger re-check on Day 14. |
| No test-set use | Done, verified | The scripts refuse to load the test split. None of its 153 questions appears in the embedding cache or in any result file (checked on Day 14). |

**This is the most important gap in the project.** Every label is still written by one annotator, an AI assistant. All results below are provisional and have to be re-run if a human review changes labels (each is one command).

## 2. Day by day

| Day | Planned | Actual |
|---|---|---|
| 8 | Libraries; dataset to about 500 | Done: `sentence-transformers`, `rapidfuzz`, `sqlglot` installed and verified; 502 questions; `requirements.txt`, `verify_environment.py`. |
| 9 | Dataset to 700-900; regenerate splits | Done: 765 questions, 311 families; splits 460 / 152 / 153 with zero family leakage and every kind of question in every split. |
| 10 | Agreement, kappa, freeze | **Prepared only** (blind sheet, kappa calculator, freeze script); waiting for a human. |
| 11 | Models A and B | Done: keyword rules, TF-IDF + logistic regression (two feature sets). |
| 12 | Model C | Done: MiniLM embeddings + logistic regression; cached embeddings; language diagnostics. |
| 13 | Calibration | Done: reliability diagrams, ECE, Brier, log loss; cross-fitted sigmoid and isotonic. |
| 14 | Cross-validation; pick the classifier; review | Done: nested group-aware 5-fold CV, pre-registered choice of classifier (B2), calibration re-check on 612 questions. |

## 3. What we now know (cross-validated, 612 questions; macro F1 with 95% interval)

| Model | Pooled macro F1 | Non-SQL sent to SQL |
|---|---:|---:|
| Floor (most common route) | 0.175 | 100% |
| A: keyword rules | 0.837 (0.80-0.87), **optimistic** | 9.1% |
| B1: word TF-IDF + LR | 0.773 (0.73-0.81) | 14.2% |
| **B2: word + character TF-IDF + LR** | **0.795 (0.75-0.83)** | **11.4%** |
| C: MiniLM embeddings + LR | 0.750 (0.71-0.79) | 11.4% |

1. **B2 goes forward to the proposed method.** Chosen by a rule written before the run: B1 and B2 cannot be told apart on macro F1, and C is clearly worse than B2.
2. **Model A's lead is partly an artefact.** Its rules were tuned on train-split questions. On the validation-split questions it never saw, A (0.82) and B2 (0.80) are close. Its dictionary was written by the same author as the questions.
3. **The error that matters is common:** about 11% of questions that should *not* run SQL are sent to SQL by B2. The proposed schema-aware deferral must reduce it at useful coverage.
4. **Kannada is weak** for the trained models (about 0.68 accuracy, against 0.80 for Hinglish and 0.83 for English).
5. **The English-focused MiniLM model does not carry meaning across languages** (Day 12 diagnostics) and is the weakest classifier.
6. **Calibration:** sigmoid clearly improves B2's ECE (0.078 to 0.031) without changing its answers; isotonic clearly hurts log loss. (Day 13's "no method helps" was a small-sample result and is superseded.)
7. **Findings carried into Week 3:** rapidfuzz needs `default_process` and `fuzz.ratio` for product matching (Day 19); the Day 4 "bare stock" rule is wrong for 6 to 16 supported questions (Day 15).

## 4. Weak points (ranked)

1. **No human-reviewed labels, no kappa** (above). If the second annotator is found late, any change to labels invalidates the numbers in section 3, and the report cannot claim reliable labels.
2. **The keyword baseline is not independent of the data.** Say so wherever A is reported.
3. **Kannada and Hinglish:** 66 and 119 development questions; wording unreviewed by a native speaker; the trained models are weakest in Kannada.
4. **The hard-case groups in the test split are tiny** (2 to 4 questions each), so conclusions about them must come from cross-validation, with wide intervals.
5. **Development questions overlap the validation split used for Days 11 to 13**, so those results and the cross-validated ones are not independent evidence.

## 5. Decisions waiting for you

1. **Who is the second annotator** (Day 10), and who reads Kannada? This is the only blocker for finishing Week 2.
2. **Multilingual embedding model ("C2")?** Optional, about 470 MB, changes the plan. It would show whether a semantic classifier can work for Kannada and Hinglish. My recommendation: only if you want that comparison in the report, because B2 is already chosen for model D.
3. **Confidence for the D-baseline:** I recommend B2 with sigmoid calibration and the base model's predicted route. OK?

## 6. Week 3 preview

- Day 15: schema-grounding score (`src/schema_grounding.py`): use whole-word matching, `fuzz.ratio` with `default_process`, and replace the crude "bare stock" rule.
- Day 16: features for the deferral model from the out-of-fold predictions already saved in `data/results/cv_oof_predictions.csv`.
- Days 17 and 18: the deferral model against ordinary max-probability thresholding (the core comparison), risk-coverage curves, ablations.
- Days 19 to 21: query-type classifier and slots, safe SQL, command-line pipeline.
