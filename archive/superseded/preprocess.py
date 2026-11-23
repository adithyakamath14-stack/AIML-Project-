"""
preprocess.py
-------------
Cleans the raw Online Retail II data and saves it to data/processed/.
Every rule is explained in docs/decisions.md.

The ORIGINAL files are never modified. We read the raw CSV and write a new one.
Rules are applied one after another, so each count below is "rows removed by
this rule that earlier rules had not already removed".
"""

import os
import pandas as pd

RAW_PATH = "data/raw/combined_raw.csv"
OUT_PATH = "data/processed/cleaned_data.csv"

# Read Invoice and StockCode as TEXT so codes like "85123A" stay intact.
df = pd.read_csv(RAW_PATH, dtype={"Invoice": str, "StockCode": str},
                 parse_dates=["InvoiceDate"])

rows_start = len(df)
print(f"Rows at start: {rows_start:,}\n")
print(f"{'Rule':<55}{'Removed':>10}{'Left':>12}")


def log(rule, before):
    """Print how many rows a rule removed and how many are left."""
    print(f"{rule:<55}{before - len(df):>10,}{len(df):>12,}")


# RULE 1: drop exact duplicate rows (keep the first copy).
# Most come from the two Excel sheets overlapping in Dec 2010, which would
# otherwise double-count those sales.
before = len(df)
df = df.drop_duplicates()
log("1. Exact duplicate rows", before)

# RULE 2: drop sales that were cancelled within 1 hour.
# Example: invoice 581483 sold 80,995 units of one product, and invoice C581484
# cancelled exactly 80,995 units of it 12 minutes later. That sale was never
# real demand. We find a "reversed sale" like this:
#   same StockCode + same Customer ID + cancelled Quantity equals sold Quantity
#   + the cancellation comes 0 to 1 hour AFTER the sale.
# Later returns (days or weeks after) are NOT removed: the customer really did
# buy the item, so that demand was real.
# This must run BEFORE rule 3, because rule 3 deletes the cancellation rows.
before = len(df)
df["Customer ID"] = df["Customer ID"].astype("float64")   # keep the type stable for matching
cust = df["Customer ID"].fillna(-1)                       # so two missing IDs can match each other
is_cancel = df["Invoice"].str.startswith("C") & (df["Quantity"] < 0)
is_sale = (~df["Invoice"].str.startswith("C") & (df["Quantity"] > 0)
           & (df["Price"] > 0) & df["StockCode"].str.match(r"^\d{5}", na=False))

cancels = pd.DataFrame({"StockCode": df.loc[is_cancel, "StockCode"],
                        "Customer ID": cust[is_cancel],
                        "Quantity": -df.loc[is_cancel, "Quantity"],    # flip sign to compare
                        "CancelTime": df.loc[is_cancel, "InvoiceDate"]})
sales = pd.DataFrame({"StockCode": df.loc[is_sale, "StockCode"],
                      "Customer ID": cust[is_sale],
                      "Quantity": df.loc[is_sale, "Quantity"],
                      "SaleTime": df.loc[is_sale, "InvoiceDate"]}).reset_index()  # keeps the row id in "index"

pairs = sales.merge(cancels, on=["StockCode", "Customer ID", "Quantity"])
hours_between = (pairs["CancelTime"] - pairs["SaleTime"]).dt.total_seconds() / 3600
reversed_rows = pairs.loc[(hours_between >= 0) & (hours_between <= 1), "index"].unique()
df = df.drop(index=reversed_rows)
log("2. Sales cancelled within 1 hour", before)

# RULE 3: drop cancelled invoices (Invoice starts with "C").
# A cancellation is not a sale, so it is not demand.
before = len(df)
df = df[~df["Invoice"].str.startswith("C")]
log('3. Cancelled invoices (Invoice starts with "C")', before)

# RULE 4: drop rows with Quantity <= 0 (returns, write-offs, adjustments).
before = len(df)
df = df[df["Quantity"] > 0]
log("4. Quantity <= 0", before)

# RULE 5: drop rows with Price <= 0 (free items, adjustments, "damaged", etc.).
# This also removes every row with a missing Description.
before = len(df)
df = df[df["Price"] > 0]
log("5. Price <= 0", before)

# RULE 6: keep only real products. Real StockCodes start with 5 digits
# (e.g. 85123A, 22041). Everything else (POST, DOT, M, D, BANK CHARGES,
# TEST001, gift_0001_20, DCGS0058 ...) is a fee, adjustment or non-stock item.
before = len(df)
df = df[df["StockCode"].str.match(r"^\d{5}", na=False)]
log("6. Non-product StockCodes (not 5 digits first)", before)

# NOT a rule: rows with missing Customer ID are KEPT. Demand forecasting
# counts units sold, so who bought them does not matter.

# Safety checks: the cleaned data must satisfy every rule.
assert df.duplicated().sum() == 0
assert (df["Quantity"] > 0).all() and (df["Price"] > 0).all()
assert not df["Invoice"].str.startswith("C").any()
assert df["Description"].notna().all()

df = df.reset_index(drop=True)

os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
df.to_csv(OUT_PATH, index=False)

print(f"\nRows at start: {rows_start:,}")
print(f"Rows at end:   {len(df):,}  ({len(df) / rows_start * 100:.1f}% kept)")
print(f"Saved to:      {OUT_PATH}")

print("\nSanity check on the cleaned data:")
print(f"  Date range:       {df['InvoiceDate'].min()} -> {df['InvoiceDate'].max()}")
print(f"  Unique products:  {df['StockCode'].nunique():,}")
print(f"  Missing values:\n{df.isnull().sum().to_string()}")
print("\nLargest 5 quantities still in the data:")
print(df.nlargest(5, "Quantity")[["Invoice", "StockCode", "Description",
                                  "Quantity", "InvoiceDate"]].to_string())
