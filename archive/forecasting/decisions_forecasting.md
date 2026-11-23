# PARKED: forecasting decisions (Days 2-3 of the old plan)

Moved here from docs/decisions.md when the project switched to PROJECT_PLAN_v2 (query routing). Kept for reference only.

## Product selection and weekly table (`src/build_weekly_table.py`)

Input: `data/processed/cleaned_data.csv`. Outputs: `data/processed/weekly_sales.csv` (5,250 rows = 50 products x 105 weeks) and `data/processed/selected_products.csv`.

| Decision | Choice | Reason |
|---|---|---|
| Time unit | Weekly (weeks start on Monday) | Daily data is too noisy and full of zeros. |
| Last week | Dropped (week of 5 Dec 2011) | The data ends on Friday 9 Dec, so that week is incomplete and would look like a sales crash. 105 weeks remain (30 Nov 2009 to 28 Nov 2011). |
| Eligibility | Product sold in at least 80% of weeks (84 of 105) | Products selling rarely are mostly zeros and cannot be forecast. 42% of all products sell in under 26 weeks. 686 of 4,873 products are eligible. |
| Selection | Top 50 eligible products by revenue | Gives products with enough history to learn from, ranked by importance. |
| Missing weeks | Filled with 0 units | A week with no sale means 0 units sold. This includes the Christmas shutdown weeks (28 Dec 2009 and 27 Dec 2010), when there were no sales at all. |

### Findings that affect how we explain the project
- **The Pareto (80/20) rule does NOT justify "top 50".** 1,053 products (22%) are needed for 80% of revenue. Our 50 products cover only 18.0% of revenue and 12.2% of units. We justify the choice by *forecastability* (they sell almost every week), not by revenue coverage.
- **Zero product-weeks: 269 of 5,250 (5.1%).** 100 are the two Christmas shutdown weeks. 169 are other weeks without a sale.
- **Some products start late.** 9 of the 50 have leading zeros before their first sale. For example, REGENCY CAKESTAND (22423) first sold on 15 Mar 2010, so its first 15 weeks are zeros that mean "not on sale yet", not "no demand". **Open: decide at feature-engineering time whether to drop the weeks before a product's first sale.**

## Features, split and baselines (`src/feature_engineering.py`, `src/baselines.py`)

| Decision | Choice | Reason |
|---|---|---|
| Task | Predict a product's units in week t using only data from before week t | A one-week-ahead forecast is what a shopkeeper needs for restocking. |
| Weeks before a product's first sale | Removed (88 rows) | Those zeros mean "not on sale yet", not "no demand". This settles the open question from the weekly-table step. |
| Features | lag_1, lag_2, lag_4, ma_4, week_of_year, month, product_code | Recent sales are the best clue; week and month capture the autumn peak. ma_4 uses shift(1), so the current week is never included. |
| Rows without history | Removed (200 rows = first 4 weeks of each product) | lag_4 and ma_4 cannot be computed yet. |
| Split | Time-based: train 28 Dec 2009 to 5 Sep 2011 (89 weeks, 4,362 rows); test 12 Sep to 28 Nov 2011 (12 weeks, 600 rows) | A random split would let the model see future weeks (leakage). |
| Metrics | MAE and RMSE as main, MAPE as extra | The test set has no zero actuals, so MAPE is valid. It is still unstable when actuals are small, so we do not rely on it. |

### Baseline results (test set, 600 rows, average actual = 300.4 units per product-week)
| Model | MAE | RMSE | MAPE % | Mean error |
|---|---:|---:|---:|---:|
| Naive (last week) | 184.0 | 353.1 | 126.6 | -12.4 |
| Moving average (4 weeks) | 144.5 | 276.5 | 98.9 | -27.3 |

- The 4-week moving average beats the naive baseline (MAE about 21% lower). Weekly sales are noisy, so averaging several weeks is a better guide than one week.
- **These are the numbers the ML models must beat on Day 4.**

### Things to be ready to explain
- **The test period is the autumn peak** (Sep-Nov 2011). Average units are 300 per product-week against 248 in training, and the training data holds only one earlier autumn. Both baselines under-predict on average (negative mean error).
- **Errors are large in relative terms.** An MAE of 144 on an average of 300 is about 48%. Weekly demand for a single product is very lumpy, probably because of occasional large wholesale orders. We have not yet checked this explanation.
