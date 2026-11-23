"""
feature_engineering.py
----------------------
Turns the weekly sales table into a table of "clues" (features) plus the answer
(target), then splits it BY TIME into a train set and a test set.

Task we are setting up: predict a product's units sold in week t, using only
information known BEFORE week t (a one-week-ahead forecast).
"""

import pandas as pd

WEEKLY_PATH = "data/processed/weekly_sales.csv"
PRODUCTS_PATH = "data/processed/selected_products.csv"
TRAIN_PATH = "data/processed/train_features.csv"
TEST_PATH = "data/processed/test_features.csv"

N_TEST_WEEKS = 12   # the last 12 weeks are the test set

w = pd.read_csv(WEEKLY_PATH, dtype={"StockCode": str}, parse_dates=["Week"])
products = pd.read_csv(PRODUCTS_PATH, dtype={"StockCode": str})
w = w.sort_values(["StockCode", "Week"]).reset_index(drop=True)   # order matters for lags
rows_start = len(w)

# STEP 1: remove weeks BEFORE a product's first sale.
# Those zeros mean "not on sale yet", not "nobody wanted it". Keeping them would
# teach the model that this product sells nothing.
first_sale_week = w[w["Units"] > 0].groupby("StockCode")["Week"].min()
w = w[w["Week"] >= w["StockCode"].map(first_sale_week)].copy()
print(f"Rows removed because the product was not on sale yet: {rows_start - len(w)}")

# STEP 2: build the clues. shift(k) moves a product's sales k weeks down, so a
# row sees what happened k weeks earlier. groupby keeps products separate.
units = w.groupby("StockCode")["Units"]
w["lag_1"] = units.shift(1)     # sales last week
w["lag_2"] = units.shift(2)     # sales 2 weeks ago
w["lag_4"] = units.shift(4)     # sales 4 weeks ago
# Average of the previous 4 weeks. shift(1) first, so THIS week is never included.
w["ma_4"] = units.transform(lambda s: s.shift(1).rolling(4).mean())
w["week_of_year"] = w["Week"].dt.isocalendar().week.astype(int)   # 1..53
w["month"] = w["Week"].dt.month
w["product_code"] = w["StockCode"].map(dict(zip(products["StockCode"], products["Rank"])))

# The first 4 weeks of each product have no lag_4 yet, so we cannot use them.
rows_before = len(w)
w = w.dropna(subset=["lag_1", "lag_2", "lag_4", "ma_4"]).copy()
print(f"Rows removed because they lack 4 weeks of history: {rows_before - len(w)}")

# STEP 3: split BY TIME. Train on earlier weeks, test on the last 12 weeks.
all_weeks = sorted(w["Week"].unique())
test_start = all_weeks[-N_TEST_WEEKS]
train = w[w["Week"] < test_start]
test = w[w["Week"] >= test_start]

# Safety check: every training week must come before every test week.
assert train["Week"].max() < test["Week"].min(), "train and test overlap in time!"

columns = ["StockCode", "Description", "product_code", "Week", "Units",
           "lag_1", "lag_2", "lag_4", "ma_4", "week_of_year", "month"]
train[columns].to_csv(TRAIN_PATH, index=False)
test[columns].to_csv(TEST_PATH, index=False)

print(f"\nTrain: {len(train):,} rows, weeks {train['Week'].min().date()} -> {train['Week'].max().date()}"
      f"  ({train['Week'].nunique()} weeks)")
print(f"Test:  {len(test):,} rows, weeks {test['Week'].min().date()} -> {test['Week'].max().date()}"
      f"  ({test['Week'].nunique()} weeks)")
print(f"Products in train: {train['StockCode'].nunique()}, in test: {test['StockCode'].nunique()}")
print(f"\nSaved {TRAIN_PATH} and {TEST_PATH}")
print("\nFirst 5 rows of the test set:")
print(test[columns].head().to_string(index=False))
print("\nAverage units per product-week: train", round(train["Units"].mean(), 1),
      "| test", round(test["Units"].mean(), 1))
print("Zero-unit rows in test:", int((test["Units"] == 0).sum()))
