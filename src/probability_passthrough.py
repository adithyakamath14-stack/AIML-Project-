"""
probability_passthrough.py
--------------------------
A stand-in "model" whose input already IS a probability table, so a sigmoid calibrator can be fitted on stored (out-of-fold)
probabilities instead of on a model's in-sample predictions. It lives in its own module so a pickled calibrator can be loaded
by any script (a class defined inside a script is pickled as __main__.<name> and cannot be found again).

Same idea as the helper inside src/cross_validation.py (Day 14), which calibrated the out-of-fold probabilities that the
deferral model D was trained on.
"""

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin


class ProbabilityPassThrough(ClassifierMixin, BaseEstimator):
    def __init__(self, classes=None):
        self.classes = classes

    def fit(self, X=None, y=None):
        self.classes_ = np.array(self.classes)
        return self

    def predict_proba(self, X):
        return np.asarray(X)

    def predict(self, X):
        return self.classes_[np.asarray(X).argmax(axis=1)]
