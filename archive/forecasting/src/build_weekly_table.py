"""
build_weekly_table.py
---------------------
Turns the cleaned transaction data into a WEEKLY sales table for the products
we will forecast. One row = one product in one week.

Product selection rule (see docs/decisions.md):
  1. Only products that sold in at least 80% of the weeks are eligible,
     because products that sell rarely are mostly zeros and cannot be forecast.
  2. Of the eligible products, take the 50 with the highest revenue.
"""

import math
import os
import pandas as pd

CLEAN_PATH = "data/processed/cleaned_data.csv"
WEEKLY_PATH = "data/processed/weekly_sales.csv"
PRODUCTS_PATH = "data/processed/selected_products.csv"

MIN_ACTIVE_SHARE = 0.80   # product must sell in at least 80% of weeks
N_PRODUCTS = 50           # how many products we keep

df = pd.read_csv(CLEAN_PATH, dtype={"Invoice": str, "StockCode": str},
                 parse_dates=["InvoiceDate"])
df["Revenue"] = df["Quantity"] * df["Price"]

# Week = the Monday that starts the week of the sale
df["Week"] = df["InvoiceDate"].dt.to_period("W-SUN").dt.start_time

# STEP 1: drop the last week, because it is incomplete.
last_date = df["InvoiceDate"].max()
last_week = df["Week"].max()
print(f"Data ends on {last_date} ({last_date.day_name()}), so the week starting "
      f"{last_week.date()} is incomplete and is dropped.")
df = df[df["Week"] < last_week]

# STEP 2: list EVERY calendar week, even weeks with no sales at all
# (the Christmas shutdown weeks are missing from the data, but they are real zeros).
all_weeks = pd.date_range(df["Week"].min(), df["Week"].max(), freq="7D")
n_weeks = len(all_weeks)
print(f"Weeks in range: {n_weeks}  ({all_weeks[0].date()} -> {all_weeks[-1].date()})")

# STEP 3: find eligible products (sold in at least 80% of the weeks)
weeks_active = df.groupby("StockCode")["Week"].nunique()
min_weeks = math.ceil(MIN_ACTIVE_SHARE * n_weeks)
eligible = weeks_active[weeks_active >= min_weeks].index
print(f"Products in the data:                    {df['StockCode'].nunique():,}")
print(f"Products selling in >= {min_weeks} of {n_weeks} weeks:    {len(eligible):,}")

# STEP 4: of those, take the top 50 by revenue
revenue = df.groupby("StockCode")["Revenue"].sum()
selected = revenue[eligible].sort_values(ascending=False).head(N_PRODUCTS).index

# One name per product (the most common Description for that code)
names = df.groupby("StockCode")["Description"].agg(lambda s: s.mode().iloc[0]).str.strip()

products = pd.DataFrame({
    "Rank": range(1, len(selected) + 1),
    "StockCode": selected,
    "Description": names[selected].values,
    "TotalRevenue": revenue[selected].round(2).values,
    "WeeksWithSales": weeks_active[selected].values,
})

# STEP 5: weekly totals for the selected products, then fill missing weeks with 0
weekly = (df[df["StockCode"].isin(selected)]
          .groupby(["StockCode", "Week"])
          .agg(Units=("Quantity", "sum"), Revenue=("Revenue", "sum")))

full_grid = pd.MultiIndex.from_product([selected, all_weeks], names=["StockCode", "Week"])
weekly = weekly.reindex(full_grid, fill_value=0).reset_index()
weekly.insert(1, "Description", weekly["StockCode"].map(names))
weekly["Revenue"] = weekly["Revenue"].round(2)

# Safety checks
assert len(weekly) == N_PRODUCTS * n_weeks, "table should have 50 products x every week"
original_units = df[df["StockCode"].isin(selected)]["Quantity"].sum()
assert weekly["Units"].sum() == original_units, "units must match the cleaned data"

os.makedirs("data/processed", exist_ok=True)
weekly.to_csv(WEEKLY_PATH, index=False)
products.to_csv(PRODUCTS_PATH, index=False)

print(f"\nSaved {WEEKLY_PATH}: {weekly.shape[0]:,} rows x {weekly.shape[1]} columns")
print(f"Saved {PRODUCTS_PATH}")

# Report
total_revenue = df["Revenue"].sum()
print(f"\nSelected {len(selected)} products = "
      f"{revenue[selected].sum() / total_revenue * 100:.1f}% of all revenue "
      f"and {original_units / df['Quantity'].sum() * 100:.1f}% of all units")
print(f"Weeks with sales per selected product: min {products['WeeksWithSales'].min()}, "
      f"median {int(products['WeeksWithSales'].median())}, max {products['WeeksWithSales'].max()}")
zero_share = (weekly["Units"] == 0).mean() * 100
print(f"Share of product-weeks with 0 units: {zero_share:.1f}%")

print("\nSelected products:")
print(products.to_string(index=False))

print("\nFirst 6 rows of the weekly table:")
print(weekly.head(6).to_string(index=False))
