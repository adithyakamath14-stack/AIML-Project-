"""
inspect_data.py
---------------
Looks at the raw Online Retail II data and reports on its health.
This script ONLY inspects. It never changes or cleans the data.
(The one file it may write is a fast-loading copy of the raw data.)
"""

import os
import pandas as pd

# ---------------------------------------------------------------
# 1. LOAD THE DATA
# ---------------------------------------------------------------
EXCEL_PATH = "dataset/online_retail_II.xlsx"   # original file (never modified)
CACHE_PATH = "dataset/online_retail_combined.csv"   # fast copy of both sheets combined

# Invoice and StockCode must be read as TEXT. Otherwise pandas turns codes
# like "85123A" or invoices like "C489449" into numbers/NaN and breaks them.
TEXT_COLUMNS = {"Invoice": str, "StockCode": str}

if os.path.exists(CACHE_PATH):
    # Fast path: the combined CSV already exists from a previous run.
    print(f"Loading cached file: {CACHE_PATH}")
    df = pd.read_csv(CACHE_PATH, dtype=TEXT_COLUMNS, parse_dates=["InvoiceDate"])
else:
    # Slow path: read the Excel file (takes a while), then save a CSV for next time.
    print(f"Cache not found. Reading Excel file: {EXCEL_PATH}")
    # sheet_name=None loads EVERY sheet into a dict: {sheet name: DataFrame}
    sheets = pd.read_excel(EXCEL_PATH, sheet_name=None, dtype=TEXT_COLUMNS)

    for sheet_name, sheet_df in sheets.items():
        print(f"  Sheet '{sheet_name}': shape = {sheet_df.shape}")

    # Stack both sheets on top of each other into one table
    df = pd.concat(sheets.values(), ignore_index=True)
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])   # make sure it is a real date

    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    df.to_csv(CACHE_PATH, index=False)
    print(f"Saved combined raw data to: {CACHE_PATH}")

total_rows = len(df)


def show(label, count):
    """Print a count together with its percentage of all rows."""
    print(f"  {label:<45} {count:>10,}   ({count / total_rows * 100:.2f}%)")


# ---------------------------------------------------------------
# 2. BASIC STRUCTURE
# ---------------------------------------------------------------
print("\n=== SHAPE (rows, columns) ===")
print(df.shape)

print("\n=== COLUMN NAMES ===")
print(df.columns.tolist())

print("\n=== DATA TYPE OF EACH COLUMN ===")
print(df.dtypes)

print("\n=== FIRST 5 ROWS ===")
print(df.head().to_string())

# ---------------------------------------------------------------
# 3. HEALTH CHECK  (count and % of total rows)
# ---------------------------------------------------------------
print(f"\n=== HEALTH CHECK (total rows = {total_rows:,}) ===")

print("\nMissing values per column:")
for column, n_missing in df.isnull().sum().items():
    show(column, n_missing)

print("\nOther problems:")
show("Exact duplicate rows", df.duplicated().sum())
show("Quantity <= 0", (df["Quantity"] <= 0).sum())

# Cancelled invoices have an Invoice number starting with "C"
show('Cancelled invoices (Invoice starts with "C")', df["Invoice"].str.startswith("C").sum())
show("Price <= 0", (df["Price"] <= 0).sum())

# Real products have StockCodes that start with a digit (e.g. 85123A).
# Codes like POST, M, D, DOT, BANK CHARGES are fees/adjustments, not products.
non_product = ~df["StockCode"].str.match(r"^\d", na=False)
show("Non-product StockCodes (don't start with digit)", non_product.sum())

print("\n15 most common non-product StockCodes:")
top_codes = df[non_product]["StockCode"].value_counts().head(15)
for code, count in top_codes.items():
    # Show the most frequent Description used with this code
    descriptions = df.loc[df["StockCode"] == code, "Description"].dropna()
    description = descriptions.mode().iloc[0] if len(descriptions) else "(no description)"
    print(f"  {code:<15} {count:>8,}   {description}")

# ---------------------------------------------------------------
# 4. QUICK FACTS
# ---------------------------------------------------------------
print("\n=== QUICK FACTS ===")
print(f"  Date range:        {df['InvoiceDate'].min()}  ->  {df['InvoiceDate'].max()}")
print(f"  Unique products:   {df['StockCode'].nunique():,}  (unique StockCodes)")
print(f"  Unique invoices:   {df['Invoice'].nunique():,}")
print(f"  Unique countries:  {df['Country'].nunique():,}")

print("\nSummary statistics for Quantity and Price:")
print(df[["Quantity", "Price"]].describe().to_string())
