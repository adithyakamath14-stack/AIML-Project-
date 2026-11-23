# What is inside the model files

The files in `models/` are `.joblib` files: trained Python objects saved in a binary format, so a text editor cannot show them. This page was written by `python src/inspect_models.py`, which opens each file with Python and describes it. The script only reads the files.

The pipeline (`src/pipeline.py`) uses only the first three. The others were made during the earlier experiments and are kept so those results can be reproduced.

## `router_final.joblib` (585 KB)

THE ROUTER USED BY THE PIPELINE. B1, B2 and MiniLM classifiers plus a calibrator, trained on all 612 development questions (Day 21).

- **classes**: ['CLARIFY', 'GENERAL', 'SQL']
- **embedding_model**: sentence-transformers/all-MiniLM-L6-v2
- **trained_on**: all 612 development questions (train + validation)
- **chosen_C**: B1 = 100, B2 = 100, C = 10
- **B1** (a scikit-learn pipeline)
  - steps: tfidfvectorizer -> logisticregression
  - learned vocabulary: 2,699 words / character pieces
  - classes: ['CLARIFY', 'GENERAL', 'SQL']
  - regularisation C: 100
- **B2** (a scikit-learn pipeline)
  - steps: featureunion -> logisticregression
  - learned vocabulary: 10,715 words / character pieces
  - classes: ['CLARIFY', 'GENERAL', 'SQL']
  - regularisation C: 100
- **C**: logistic regression, classes ['CLARIFY', 'GENERAL', 'SQL'], C = 10
- **B2_sigmoid_calibrator**: a probability calibrator (method: sigmoid)

## `deferral_D.joblib` (4 KB)

THE DEFERRAL MODEL D (our proposed method). Predicts how likely the router is to be wrong (Day 17). Used by the pipeline.

- **features**: 49 columns the model looks at, for example: conf_B2_max, conf_B2sig_of_pred, conf_B2_entropy, conf_B2sig_entropy, conf_B1_max, conf_C_max ...
- **model** (a standardiser followed by a logistic regression)
  - the 8 features with the biggest influence (positive = raises the predicted risk that the router is wrong):
    - `ground_n_unsupported_strong_x_pred_SQL`: +0.78
    - `ground_n_unsupported_strong_x_pred_CLARIFY`: -0.46
    - `ground_score_x_pred_CLARIFY`: +0.41
    - `ground_n_unknown_x_pred_GENERAL`: -0.39
    - `ground_n_unknown_x_pred_SQL`: +0.36
    - `ground_n_unknown_x_pred_CLARIFY`: +0.35
    - `l1_B2_C`: +0.34
    - `ground_score_x_pred_GENERAL`: +0.33
- **chosen_C**: 0.1
- **fitted_on**: all 612 development questions

## `query_type_B2.joblib` (330 KB)

THE STAGE 2 CLASSIFIER USED BY THE PIPELINE. Decides which of the 7 query types an SQL question is (Day 19).

- **model** (a scikit-learn pipeline)
  - steps: featureunion -> logisticregression
  - learned vocabulary: 4,483 words / character pieces
  - classes: ['product_sales', 'returns_summary', 'sales_by_period', 'slow_or_unsold_products', 'top_customers', 'top_products', 'total_revenue']
  - regularisation C: 100
- **types**: ['top_products', 'total_revenue', 'product_sales', 'slow_or_unsold_products', 'sales_by_period', 'top_customers', 'returns_summary']
- **kind**: B2
- **C**: 100
- **product_constraint**: True
- **trained_on**: development SQL questions (train + validation)

## `calibrated_B1_isotonic.joblib` (103 KB)

Calibrator from Day 13 (sigmoid or isotonic) for one router. Kept for the calibration experiments.

- a probability calibrator, method: isotonic, classes: ['CLARIFY', 'GENERAL', 'SQL']
- it turns a model's raw probabilities into probabilities that match how often the model is really right (Day 13)

## `calibrated_B1_sigmoid.joblib` (101 KB)

Calibrator from Day 13 (sigmoid or isotonic) for one router. Kept for the calibration experiments.

- a probability calibrator, method: sigmoid, classes: ['CLARIFY', 'GENERAL', 'SQL']
- it turns a model's raw probabilities into probabilities that match how often the model is really right (Day 13)

## `calibrated_B2_isotonic.joblib` (384 KB)

Calibrator from Day 13 (sigmoid or isotonic) for one router. Kept for the calibration experiments.

- a probability calibrator, method: isotonic, classes: ['CLARIFY', 'GENERAL', 'SQL']
- it turns a model's raw probabilities into probabilities that match how often the model is really right (Day 13)

## `calibrated_B2_sigmoid.joblib` (383 KB)

Calibrator from Day 13 (sigmoid or isotonic) for one router. Kept for the calibration experiments.

- a probability calibrator, method: sigmoid, classes: ['CLARIFY', 'GENERAL', 'SQL']
- it turns a model's raw probabilities into probabilities that match how often the model is really right (Day 13)

## `calibrated_C_isotonic.joblib` (7 KB)

Calibrator from Day 13 (sigmoid or isotonic) for one router. Kept for the calibration experiments.

- a probability calibrator, method: isotonic, classes: ['CLARIFY', 'GENERAL', 'SQL']
- it turns a model's raw probabilities into probabilities that match how often the model is really right (Day 13)

## `calibrated_C_sigmoid.joblib` (7 KB)

Calibrator from Day 13 (sigmoid or isotonic) for one router. Kept for the calibration experiments.

- a probability calibrator, method: sigmoid, classes: ['CLARIFY', 'GENERAL', 'SQL']
- it turns a model's raw probabilities into probabilities that match how often the model is really right (Day 13)

## `deferral_lr_confidence.joblib` (2 KB)

Day 17 variant of D that sees only the router's confidence. Kept for the ablations.

- **features**: 4 columns the model looks at, for example: conf_B2_max, conf_B2sig_of_pred, conf_B2_entropy, conf_B2sig_entropy ...
- **model** (a standardiser followed by a logistic regression)
  - the 8 features with the biggest influence (positive = raises the predicted risk that the router is wrong):
    - `conf_B2_max`: -1.37
    - `conf_B2sig_entropy`: -1.06
    - `conf_B2_entropy`: +0.41
    - `conf_B2sig_of_pred`: -0.09
- **chosen_C**: 1
- **fitted_on**: all 612 development questions

## `deferral_lr_no_interaction.joblib` (3 KB)

Day 17 variant of D without the interaction features. Kept for the ablations.

- **features**: 34 columns the model looks at, for example: conf_B2_max, conf_B2sig_of_pred, conf_B2_entropy, conf_B2sig_entropy, conf_B1_max, conf_C_max ...
- **model** (a standardiser followed by a logistic regression)
  - the 8 features with the biggest influence (positive = raises the predicted risk that the router is wrong):
    - `l1_B2_C`: +0.18
    - `dis_B2_C`: +0.15
    - `ground_n_content_words`: +0.13
    - `n_agree_with_B2`: -0.12
    - `dis_B1_C`: +0.12
    - `ground_product_match`: +0.12
    - `conf_B2_max`: -0.11
    - `conf_C_max`: -0.11
- **chosen_C**: 0.01
- **fitted_on**: all 612 development questions

## `model_B1_word_tfidf_lr.joblib` (100 KB)

Day 11 router B1 (word TF-IDF + logistic regression), trained on the train split only. Kept for the experiments.

- steps: tfidfvectorizer -> logisticregression
- learned vocabulary: 2,161 words / character pieces
- classes: ['CLARIFY', 'GENERAL', 'SQL']
- regularisation C: 100

## `model_B2_word_char_tfidf_lr.joblib` (381 KB)

Day 11 router B2 (word + character TF-IDF + logistic regression), train split only. Kept for the experiments.

- steps: featureunion -> logisticregression
- learned vocabulary: 9,023 words / character pieces
- classes: ['CLARIFY', 'GENERAL', 'SQL']
- regularisation C: 100

## `model_C_minilm_lr.joblib` (6 KB)

Day 12 router C (MiniLM sentence embeddings + logistic regression), train split only. Kept for the experiments.

- **embedding_model**: sentence-transformers/all-MiniLM-L6-v2
- **classifier**: logistic regression, classes ['CLARIFY', 'GENERAL', 'SQL'], C = 100

