# archive/

Work parked when the project switched to PROJECT_PLAN_v2 (schema-aware query routing).
Nothing here is deleted; none of it is used by the new plan.

## forecasting/
Demand-forecasting work from the old plan (weekly sales table, lag features, naive and moving-average baselines).
- `src/`  : build_weekly_table.py, feature_engineering.py, baselines.py
- `data/` : weekly_sales.csv, selected_products.csv, train_features.csv, test_features.csv, baseline_results.csv
- `decisions_forecasting.md` : the decisions and results for that work

The scripts use paths like `data/processed/...`, so to re-run them, copy the files they need back first.

## duplicates/
`combined_raw.csv`: a byte-for-byte copy of `dataset/online_retail_combined.csv` (checked with `cmp`). Moved here on New Day 2. Safe to delete if disk space is needed, but only the project owner should decide.

## superseded/
Replaced on New Day 2 by `src/clean_data.py` and `dataset/online_retail_cleaned.csv`:
- `preprocess.py`: the first cleaning script (dropped cancelled invoices). Its input file has also moved, so it will not run as it is.
- `cleaned_data.csv`: its output. Identical to the new `online_retail_cleaned.csv` (checked row by row).
