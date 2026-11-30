"""
conformal.py
------------
Split conformal prediction for schema linking, written by hand (numpy only).

Score of one calibration question = the worst (1 - agreement) over the columns it truly needs.
  0   every needed column was chosen in every run
  1   some needed column was never chosen

With n calibration questions, q_hat is the ceil((n + 1)(1 - alpha))-th smallest score. The prediction set of a new
question is every column with (1 - agreement) <= q_hat. If new questions are like the calibration questions
(exchangeable), the set contains ALL needed columns at least 1 - alpha of the time. With about 40 questions, and with
only K = 3 runs (agreement can only be 0, 1/3, 2/3 or 1), treat that promise as approximate.
"""

from typing import Dict, Iterable, Set

import numpy as np

TOLERANCE = 1e-9


def nonconformity(agreement: Dict[str, float], needed: Iterable[str]) -> float:
    needed = list(needed)
    if not needed:
        raise ValueError("A calibration question needs at least one correct column.")
    return float(max(1.0 - agreement.get(element, 0.0) for element in needed))


def quantile(scores: Iterable[float], alpha: float) -> float:
    """Returns q_hat. If there are too few questions for this alpha, q_hat is 1 (the set cannot be narrowed)."""
    ordered = np.sort(np.asarray(list(scores), dtype=float))
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    rank = int(np.ceil((len(ordered) + 1) * (1 - alpha) - TOLERANCE))
    if len(ordered) == 0 or rank > len(ordered):
        return 1.0
    return float(ordered[rank - 1])


def prediction_set(agreement: Dict[str, float], q_hat: float) -> Set[str]:
    """Columns chosen at least once whose score is within q_hat. (Columns never chosen are left out even when q_hat is 1.)"""
    return {element for element, share in agreement.items() if share > 0 and 1.0 - share <= q_hat + TOLERANCE}
