"""
baselines.py
------------
The two simplest forecasting methods. Any ML model must beat these to be useful.
  Naive          : next week = same as last week      (the lag_1 column)
  Moving average : next week = average of last 4 weeks (the ma_4 column)

Neither method needs training, so we only score them on the test set.
"""

import numpy as np
import pandas as pd

TEST_PATH = "data/processed/test_features.csv"
RESULTS_PATH = "data/processed/baseline_results.csv"

test = pd.read_csv(TEST_PATH, dtype={"StockCode": str}, parse_dates=["Week"])
actual = test["Units"]


def score(name, predicted):
    """Compare predictions with what really happened."""
    error = predicted - actual
    return {
        "Model": name,
        "MAE": error.abs().mean(),                 # average miss, in units
        "RMSE": np.sqrt((error ** 2).mean()),      # like MAE but big misses count more
        "MAPE_%": (error.abs() / actual).mean() * 100,   # average miss as % of actual
        "MeanError": error.mean(),                 # positive = guesses too high on average
    }


# MAPE divides by the actual value, so it breaks if any actual is 0.
assert (actual > 0).all(), "MAPE cannot be used: the test set contains zeros"

results = pd.DataFrame([
    score("Naive (last week)", test["lag_1"]),
    score("Moving average (4 weeks)", test["ma_4"]),
]).round(1)

print(f"Scored on {len(test)} test rows "
      f"({test['StockCode'].nunique()} products x {test['Week'].nunique()} weeks)")
print(f"Average actual units per product-week in the test set: {actual.mean():.1f}\n")
print(results.to_string(index=False))

results.to_csv(RESULTS_PATH, index=False)
print(f"\nSaved {RESULTS_PATH}")

# How the error changes from week to week (a first look at where guesses fail)
test["naive_error"] = (test["lag_1"] - actual).abs()
test["ma_error"] = (test["ma_4"] - actual).abs()
by_week = test.groupby("Week").agg(Actual=("Units", "mean"),
                                   Naive_MAE=("naive_error", "mean"),
                                   MA_MAE=("ma_error", "mean")).round(1)
print("\nAverage units and MAE per test week (all 50 products):")
print(by_week.to_string())
