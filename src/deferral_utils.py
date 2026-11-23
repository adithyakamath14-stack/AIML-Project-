"""
deferral_utils.py
-----------------
The logistic-regression machinery shared by src/deferral.py (Day 17) and src/risk_coverage.py (Day 18), so that every variant
and every ablation is trained and scored by exactly the same procedure.

  fit_lr(X, target, family)     standardise, then logistic regression; the regularisation strength C is chosen by 3-fold
                                family-grouped cross-validation on THIS training data only (log loss)
  oof_lr_risk(X, y, fold, groups)   out-of-fold risk: for each of the folds saved on Day 14, train on the other folds and
                                score the held-out fold. Returns the risk scores and the C chosen in each fold.
"""

import warnings

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
SEED = 0
C_GRID = [0.001, 0.01, 0.1, 1, 10]       # widened on Day 17 after C = 0.01 (the old lower edge) was chosen in several folds


def fit_lr(X, target, family):
    pipeline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000, random_state=SEED))
    try:
        search = GridSearchCV(pipeline, {"logisticregression__C": C_GRID}, cv=StratifiedGroupKFold(3, shuffle=True, random_state=SEED),
                              scoring="neg_log_loss", refit=True).fit(X, target, groups=family)
        return search.best_estimator_, search.best_params_["logisticregression__C"]
    except ValueError:                                                     # too few errors of one kind to tune: fall back to a fixed C
        return pipeline.set_params(logisticregression__C=1).fit(X, target), 1


def oof_lr_risk(X, y, fold, groups):
    risk, chosen = np.zeros(len(y)), []
    X = np.asarray(X, dtype=float)
    for k in range(int(fold.max()) + 1):
        train, test = fold != k, fold == k
        model, c = fit_lr(X[train], y[train], groups[train])
        risk[test] = model.predict_proba(X[test])[:, 1]
        chosen.append(c)
    return risk, chosen
