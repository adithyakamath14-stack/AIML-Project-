# Schema-Aware Natural Language Query Routing for Kirana Shop Owners, with Calibrated Deferral

**Final report, AIML course project**
**Team:** [Team names] | **College:** [College name] | **Guide:** [Guide name] | **Date:** [Submission date]

## Abstract

Small shop owners often hold useful sales data but cannot write SQL. We built a system that takes a question in English, Hinglish or Kannada (Latin letters) and decides whether to run a database query, give a general reply, or ask for clarification. SQL comes only from seven fixed, validated, read-only templates.

Our proposed contribution is **schema-aware deferral**: a small second model that predicts when the router is likely to be wrong, using confidence, model disagreement, schema grounding and ambiguity cues. We compared it with ordinary confidence thresholding on 153 held-out questions from 61 question families, in one frozen test run.

The schema-aware method had a lower routing error than both baselines on all three pre-specified measures. However, only 1 of the 6 paired 95% intervals excluded zero, so **our pre-specified success criterion was not met and we do not claim that the method is better than ordinary thresholding.** The result is encouraging but inconclusive. The dataset is small, was written and labelled by one AI author, and has not had a human annotation review.

## 1. Introduction

A natural-language interface over a shop's database has one especially harmful failure: it can show a confident number for the wrong question. A useful system therefore needs to know when not to answer.

The standard method is **confidence thresholding**: defer when the classifier's top probability is low. Its weakness is that a classifier can be confident about a question the database cannot answer. "How many packets of sugar are left?" sounds like a database question, but our data has no stock levels.

**Research question.** At equal coverage, does a deferral model that also uses schema and ambiguity signals give a lower incorrect-routing rate than ordinary confidence thresholding?

**What we built:**

1. A labelled routing dataset of 765 questions in 311 paraphrase families, in three languages.
2. A two-stage router with baselines, calibration and a schema-aware deferral model.
3. A read-only SQL layer with three independent safety layers.
4. A React and FastAPI demo with owner and admin logins, CSV upload and three suggested queries.

## 2. Related Work

Spider (Yu et al., 2018) established cross-domain text-to-SQL evaluation. We deliberately solve a narrower problem: routing to fixed templates over one schema, which is explainable, offline and safe by construction. Larson et al. (2019) showed the importance of evaluating out-of-scope queries in intent classification, which motivates our CLARIFY class. Geifman and El-Yaniv (2017) formalised selective classification and the risk-coverage trade-off that we use for evaluation. Guo et al. (2017) showed that classifier confidence can be poorly calibrated, which is why we report calibration separately. We use scikit-learn (Pedregosa et al., 2011) and MiniLM sentence embeddings through Sentence-BERT (Reimers and Gurevych, 2019).

## 3. Data

### 3.1 Transaction database

We use **Online Retail II** (Chen, 2012), a UK online wholesale gift retailer, as a *kirana-style retail transaction dataset*. It is not real kirana data. After cleaning, the read-only SQLite database has **4,888 products, 1,002,069 sales rows and 16,842 return rows** from 1 December 2009 to 9 December 2011. It has no stock levels, costs, profit or suppliers, and we did not simulate them.

### 3.2 Question dataset

| Split | SQL | GENERAL | CLARIFY | Total | Families |
|---|---:|---:|---:|---:|---:|
| Train | 163 | 162 | 135 | 460 | 187 |
| Validation | 55 | 52 | 45 | 152 | 63 |
| **Test (held out)** | **55** | **53** | **45** | **153** | **61** |
| **Total** | **273** | **267** | **225** | **765** | **311** |

The questions are 532 English, 150 Hinglish and 83 Kannada. Paraphrases share a `family_id`, and a family is never split across train, validation and test, so a model cannot score well by memorising a near-copy.

**Labelling status.** All 765 questions were drafted and labelled by an AI assistant. The planned second annotator and agreement check (Cohen's kappa) were **not completed**, and no native speaker reviewed the Hinglish or Kannada text. All results therefore rest on single-author, partly synthetic labels.

## 4. System

```text
Question
  -> Stage 1 router (B2): SQL / GENERAL / CLARIFY
  -> Deferral model D: is the router likely to be wrong?
        high risk -> ask the user
  -> SQL route only:
        Stage 2 query type (7 templates)
        Slot rules: period, product, top-N, metric, granularity
        Two scope rules (added on Day 25)
        Fixed SQL template -> validator -> read-only execution
  -> Plain-language answer, with assumptions shown
```

**Router.** We compared keyword rules (A), word TF-IDF with logistic regression (B1), word and character TF-IDF with logistic regression (B2), and MiniLM embeddings with logistic regression (C). Among the learned models, B2 had the highest pooled macro F1 on development data but was not clearly better than B1. A pre-specified tie-break chose B2 because it sent fewer non-SQL questions to SQL (45 against 56).

**Deferral model D.** A logistic regression on 49 features predicts whether B2 is wrong. The features cover confidence, disagreement between models, schema grounding, ambiguity cues, and their interactions with the predicted route. It was trained on out-of-fold router predictions.

**Baselines.** The pre-specified baseline defers on one minus the sigmoid-calibrated confidence. Because calibration weakened that baseline on development data, we also compare against plain maximum-probability thresholding.

**Safety.** SQL comes only from templates with bound parameters. Three independent layers protect the data: a `sqlglot` allowlist validator, a read-only SQLite connection, and an SQLite authorizer with a time limit. All **98 of 98** hostile-input safety checks passed.

**Web demo.** Owners upload a CSV into a private database, confirm column mappings, ask questions, and choose among three suggested queries when a question is vague. An admin can view activity. The models have not been evaluated on uploaded shops' data.

## 5. Evaluation Method

- **Development:** all model selection, feature design and threshold choice used the 612 train and validation questions, with five family-grouped folds.
- **Freeze:** on Day 25 we recorded the thresholds and SHA-256 fingerprints of 20 code, model and data files. The test script refused to run if any had changed.
- **Single test run:** the 153 test questions were scored once, after a rehearsal on validation questions.
- **Measures:** macro F1, incorrect-routing rate, coverage, calibration (ECE, Brier, log loss), risk-coverage, AURC, per-subset results, Stage 2 accuracy, slot accuracy and SQL execution success.
- **Uncertainty:** 95% intervals from 2,000 bootstrap resamples of whole families.

**Pre-specified success criterion.** We claim D is better only if the paired 95% interval of D minus baseline excludes zero for **all three** of AURC, error at 90% coverage and error at 80% coverage, against **both** baselines.

## 6. Results

### 6.1 Development results

On out-of-fold development questions, D met the criterion against both baselines, with AURC 0.051 against 0.125 (calibrated) and 0.096 (plain). These numbers are optimistic because the features were designed after studying these same questions.

### 6.2 Router models on the test split

| Model | Accuracy (95% interval) | Macro F1 (95% interval) | Non-SQL sent to SQL |
|---|---|---|---:|
| A: keyword rules | 80.4% (71.9 to 87.8) | 0.791 (0.701 to 0.865) | 11 |
| B1: word TF-IDF + LR | 80.4% (71.3 to 88.7) | 0.792 (0.700 to 0.871) | 14 |
| **B2: word + char TF-IDF + LR (router)** | 79.7% (70.3 to 88.3) | 0.777 (0.677 to 0.854) | 17 |
| C: MiniLM + LR | 73.2% (63.6 to 81.8) | 0.717 (0.618 to 0.798) | 14 |

The intervals overlap heavily, so these results do not establish a best router. Simple keyword rules performed about as well as the learned models, and B2 sent the most non-SQL questions to SQL. Sigmoid calibration reduced B2's ECE from 0.124 to 0.065 and its log loss from 0.642 to 0.540.

### 6.3 Primary result: D against ordinary thresholding

![Risk-coverage on the test split](figures/test_risk_coverage.png)

| Measure | Calibrated baseline | Plain max-probability | D |
|---|---:|---:|---:|
| AURC | 0.129 | 0.112 | **0.070** |
| Error at 90% coverage | 0.174 | 0.181 | **0.145** |
| Error at 80% coverage | 0.164 | 0.156 | **0.115** |

| Paired difference, D minus baseline | Against calibrated baseline | Against plain baseline |
|---|---|---|
| AURC | -0.059 (-0.126 to -0.002) **excludes zero** | -0.042 (-0.093 to +0.004) |
| Error at 90% coverage | -0.029 (-0.071 to +0.008) | -0.036 (-0.077 to +0.008) |
| Error at 80% coverage | -0.049 (-0.095 to +0.009) | -0.041 (-0.090 to +0.018) |

**Verdict: the criterion was not met against either baseline.** All six point estimates favour D, but five of the six intervals include zero. The data is compatible with a useful improvement and also with no improvement.

### 6.4 The complete system

| Setting | Fully correct | Asked user | Wrong database answer | Wrong canned reply |
|---|---:|---:|---:|---:|
| No deferral | 119 (77.8%) | 9 | 18 (11.8%) | 7 |
| Ordinary thresholding, 90% setting | 117 (76.5%) | 13 | 16 (10.5%) | 7 |
| **D, 90% setting, final system** | **112 (73.2%)** | **24** | **11 (7.2%)** | **6** |
| Ordinary thresholding, 80% setting | 115 (75.2%) | 17 | 15 (9.8%) | 6 |
| D, 80% setting | 105 (68.6%) | 35 | 9 (5.9%) | 4 |

Deferral traded correct answers for fewer wrong ones. **These settings do not have equal coverage on the test split.** Thresholds came from out-of-fold development scores, but the final models were more confident on new questions: ordinary thresholding answered 97.4% at its "90%" threshold, while D answered 87.6%. The paired difference between them in wrong database answers was -3.3 points (-8.6 to +0.7), which includes zero.

### 6.5 Stage 2, slots and SQL

On the 55 gold-SQL test questions, Stage 2 chose the right query type for 51 (92.7%). The period was right on all 45 questions that stated one, and the product on all 9 that named one. All 48 correctly routed SQL questions executed, with no validator or database errors. The slot rules were written by the same author who wrote the questions, so real shopkeeper wording is likely to be harder.

### 6.6 Subsets

| Subset | Questions | Router error | Ordinary 90%: coverage, error | D 90%: coverage, error |
|---|---:|---:|---:|---:|
| Ambiguous | 11 | 63.6% | 100%, 63.6% | 81.8%, 66.7% |
| Schema mismatch | 31 | 41.9% | 100%, 41.9% | 67.7%, 23.8% |
| Keyword-confusing GENERAL | 24 | 0.0% | 95.8%, 0.0% | 95.8%, 0.0% |
| Hinglish | 31 | 16.1% | 96.8%, 16.7% | 77.4%, 8.3% |
| Kannada | 17 | 11.8% | 94.1%, 6.2% | 100%, 11.8% |
| English | 105 | 22.9% | 98.1%, 22.3% | 88.6%, 16.1% |

These groups are small and were not tested for significance. The clearest pattern is on **schema mismatch**, where D deferred more and made fewer errors, which is what the method was designed to do. D did not help on the 11 ambiguous questions.

### 6.7 The two late rules did not transfer

Before the freeze we added a least-sold rule and a "we do not have that" rule. On the development questions they were designed from, they removed 17 wrong database answers and lost no correct ones. On the test split they **changed 0 of 153 results**. The rules fit the wording of development mistakes and did not generalise.

## 7. Discussion

**Did the hypothesis hold?** Not by our pre-specified standard. D's estimates are consistently better, particularly on questions the schema cannot answer, but the test split is too small and its intervals too wide to separate that from chance.

**What still goes wrong.** The final system showed 11 wrong database answers on the test split. They fall into clear groups:

- vague questions ("What happened last week?")
- questions no template covers, such as comparing two periods or sales by hour
- an item not in the catalogue that the late rule missed ("Show me milk sales for last month")
- an off-topic Kannada question sent to SQL
- correct SQL routes with the wrong query type

Deferral judges only the route, so it cannot catch the last group.

**Value of the work.** The safety layer held on every check, and the system shows its SQL and assumptions. The honest negative result is also useful: strong development results, including our late rules, shrank or vanished on held-out data.

## 8. Limitations and Disclosures

- **Labels:** single AI author, no second annotator, no kappa, and no native-speaker review.
- **Dataset:** small, partly synthetic and mostly English. Questions and grounding dictionaries share an author, which can favour D.
- **Domain:** one UK wholesale gift retailer and one schema. **The system was not evaluated on real kirana data or uploaded CSVs.**
- **Coverage:** only seven query types. Decimal quantities such as 1.5 kg are not supported.
- **Thresholds:** they did not transfer exactly from out-of-fold scores to the final models.
- **Deployment:** the demo is localhost only. Public use would need HTTPS, rate limiting and a data retention policy.
- **Test-split exposure (1):** during development, test-split question counts per sub-category were accidentally printed. No question text was shown and nothing was tuned on them.
- **Test-split exposure (2):** two hand-written Day 24 demo questions turned out to have the same wording as test questions. No model or rule was changed for them. With their two families (4 questions) removed, the criterion is still not met, and the one interval that excluded zero then includes zero (AURC against the calibrated baseline: -0.053, from -0.122 to +0.003).
- **Report changes after the run:** after the test, we added explanatory lines and "stated slot" counts to the report script. The saved predictions and all earlier measures did not change.

## 9. Conclusion and Future Work

We built a working, safe, multilingual routing system and tested schema-aware deferral under a frozen, pre-specified protocol. The method looked promising, but **the evidence is not strong enough to claim that it beats ordinary confidence thresholding.**

The most valuable next steps are:

1. Complete independent human labelling and native-speaker review.
2. Collect real questions from kirana owners.
3. Evaluate on a larger held-out set and on real shop data.
4. Calibrate deferral thresholds on the final models.
5. Add query types for period comparisons and order counts.

## References

1. Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D
2. Geifman, Y., and El-Yaniv, R. (2017). Selective Classification for Deep Neural Networks. *Advances in Neural Information Processing Systems 30*, 4878-4887.
3. Guo, C., Pleiss, G., Sun, Y., and Weinberger, K. Q. (2017). On Calibration of Modern Neural Networks. *Proceedings of the 34th International Conference on Machine Learning*, PMLR 70, 1321-1330.
4. Larson, S., Mahendran, A., Peper, J. J., et al. (2019). An Evaluation Dataset for Intent Classification and Out-of-Scope Prediction. *Proceedings of EMNLP-IJCNLP 2019*, 1311-1316. https://doi.org/10.18653/v1/D19-1131
5. Pedregosa, F., Varoquaux, G., Gramfort, A., et al. (2011). Scikit-learn: Machine Learning in Python. *Journal of Machine Learning Research*, 12(85), 2825-2830.
6. Reimers, N., and Gurevych, I. (2019). Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks. *Proceedings of EMNLP-IJCNLP 2019*, 3982-3992. https://doi.org/10.18653/v1/D19-1410
7. Yu, T., Zhang, R., Yang, K., et al. (2018). Spider: A Large-Scale Human-Labeled Dataset for Complex and Cross-Domain Semantic Parsing and Text-to-SQL Task. *Proceedings of EMNLP 2018*, 3911-3921. https://doi.org/10.18653/v1/D18-1425
