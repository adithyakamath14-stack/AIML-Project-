"""
clean_data.py
-------------
Cleans the combined Online Retail II data and splits it into TWO outputs:

  dataset/online_retail_cleaned.csv   the valid SALES
  dataset/returns.csv                 cancelled invoices / negative quantities (kept, NOT dropped)

It also writes docs/cleaning_log.md with the row count after every step.
These two files feed the SQLite database (db/build_db.py).

The original files are never modified.
Run from the project root:   python src/clean_data.py
"""

import pandas as pd

RAW_PATH = "dataset/online_retail_combined.csv"      # both Excel sheets stacked together
SALES_OUT = "dataset/online_retail_cleaned.csv"
RETURNS_OUT = "dataset/returns.csv"
LOG_OUT = "docs/cleaning_log.md"

# Every step adds one row here: (step, which set, what it did, rows removed, rows left)
log = []


def drop_rows(data, keep_mask, set_name, step, what):
    """Keep only the rows where keep_mask is True, and record how many were removed."""
    before = len(data)
    data = data[keep_mask]
    log.append((step, set_name, what, before - len(data), len(data)))
    return data


# ---------------------------------------------------------------
# LOAD. Invoice and StockCode are read as TEXT (codes like 85123A or C489449).
# InvoiceDate is converted to a real datetime.
# ---------------------------------------------------------------
df = pd.read_csv(RAW_PATH, dtype={"Invoice": str, "StockCode": str})
df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
start_rows = len(df)
log.append(("0", "all", "Rows at the start", 0, start_rows))

# ---------------------------------------------------------------
# STEP 1: exact duplicate rows.
# Most come from the two sheets overlapping in Dec 2010 (they would double-count).
# ---------------------------------------------------------------
df = drop_rows(df, ~df.duplicated(), "all", "1", "Exact duplicate rows")

# ---------------------------------------------------------------
# STEP 2: SPLIT into sales and returns (nothing is dropped here).
# Returns = invoice starts with "C" (cancelled) OR the quantity is negative.
# ---------------------------------------------------------------
is_return = df["Invoice"].str.startswith("C") | (df["Quantity"] < 0)
returns = df[is_return].copy()
sales = df[~is_return].copy()
log.append(("2", "sales", "Split: rows that stay in the sales set", 0, len(sales)))
log.append(("2", "returns", "Split: rows moved to the returns set", 0, len(returns)))

# ---------------------------------------------------------------
# STEP 3: rows that make no sense, removed from BOTH sets.
# ---------------------------------------------------------------
for name in ("sales", "returns"):
    d = sales if name == "sales" else returns
    d = drop_rows(d, d["Price"] > 0, name, "3a", "Price <= 0 (free items, adjustments, 'damaged')")
    d = drop_rows(d, d["Description"].notna(), name, "3b", "Missing Description")
    if name == "sales":
        d = drop_rows(d, d["Quantity"] > 0, name, "3c", "Quantity = 0")
        sales = d
    else:
        # A return must have a negative quantity. (A "C" invoice with a positive quantity is a data error.)
        d = drop_rows(d, d["Quantity"] < 0, name, "3c", "Cancelled invoice with a positive quantity")
        returns = d

# ---------------------------------------------------------------
# STEP 4: keep only real products (StockCode starts with 5 digits, e.g. 85123A).
# POST, DOT, M, D, BANK CHARGES, TEST001, gift_... are fees or non-stock items.
# ---------------------------------------------------------------
sales = drop_rows(sales, sales["StockCode"].str.match(r"^\d{5}", na=False), "sales", "4", "Non-product StockCodes")
returns = drop_rows(returns, returns["StockCode"].str.match(r"^\d{5}", na=False), "returns", "4", "Non-product StockCodes")

# From here on, a return's Quantity is stored as a POSITIVE number of units returned.
returns["Quantity"] = -returns["Quantity"]

# ---------------------------------------------------------------
# STEP 5: orders cancelled within 1 hour are not real demand.
# Pair a sale with a return when: same product + same customer + same quantity,
# and the return comes 0 to 1 hour AFTER the sale. Remove BOTH sides of each pair,
# so no return is left that refers to a sale we threw away.
# Later returns (days or weeks after) are kept: that demand was real.
# ---------------------------------------------------------------
sale_keys = pd.DataFrame({"sale_row": sales.index, "StockCode": sales["StockCode"].values,
                          "Customer": sales["Customer ID"].fillna(-1).values,   # -1 so two missing IDs can match
                          "Quantity": sales["Quantity"].values, "SaleTime": sales["InvoiceDate"].values})
return_keys = pd.DataFrame({"return_row": returns.index, "StockCode": returns["StockCode"].values,
                            "Customer": returns["Customer ID"].fillna(-1).values,
                            "Quantity": returns["Quantity"].values, "ReturnTime": returns["InvoiceDate"].values})
pairs = sale_keys.merge(return_keys, on=["StockCode", "Customer", "Quantity"])
hours = (pairs["ReturnTime"] - pairs["SaleTime"]).dt.total_seconds() / 3600
pairs = pairs[(hours >= 0) & (hours <= 1)]

sales = drop_rows(sales, ~sales.index.isin(pairs["sale_row"]), "sales", "5", "Sales cancelled within 1 hour")
returns = drop_rows(returns, ~returns.index.isin(pairs["return_row"]), "returns", "5",
                    "Returns that cancel a sale within 1 hour")

# NOT a rule: rows with a missing Customer ID are KEPT (guest checkouts).

# ---------------------------------------------------------------
# SAFETY CHECKS
# ---------------------------------------------------------------
assert not sales.duplicated().any() and not returns.duplicated().any()
assert (sales["Quantity"] > 0).all() and (sales["Price"] > 0).all()
assert (returns["Quantity"] > 0).all() and (returns["Price"] > 0).all()
assert not sales["Invoice"].str.startswith("C").any()
assert sales["Description"].notna().all() and returns["Description"].notna().all()

# Row accounting: every row from the start is either kept in one of the two outputs or was removed
removed = sum(row[3] for row in log)
assert start_rows == len(sales) + len(returns) + removed, "row counts do not add up!"

# Customer ID as whole numbers (empty stays empty) so the CSV shows 13085, not 13085.0
for d in (sales, returns):
    d["Customer ID"] = d["Customer ID"].astype("Int64")

sales.reset_index(drop=True).to_csv(SALES_OUT, index=False)
returns.reset_index(drop=True).to_csv(RETURNS_OUT, index=False)

# ---------------------------------------------------------------
# REPORT: print it and save it as a markdown file
# ---------------------------------------------------------------
lines = [
    "# Cleaning log",
    "",
    "Generated by `src/clean_data.py`. Do not edit by hand: run the script again.",
    "",
    f"Input: `{RAW_PATH}` ({start_rows:,} rows). Outputs: `{SALES_OUT}` ({len(sales):,} rows) and "
    f"`{RETURNS_OUT}` ({len(returns):,} rows).",
    "",
    "| Step | Set | What it does | Rows removed | Rows left in that set |",
    "|---|---|---|---:|---:|",
]
for step, set_name, what, n_removed, n_left in log:
    lines.append(f"| {step} | {set_name} | {what} | {n_removed:,} | {n_left:,} |")
lines += [
    "",
    f"**Row accounting:** {start_rows:,} (start) = {len(sales):,} (sales) + {len(returns):,} (returns) "
    f"+ {removed:,} (removed). The script checks this adds up.",
    "",
    "Notes:",
    "- Step 2 only splits the data; nothing is removed there. Steps 3-5 are applied to each set separately.",
    "- Returns store `Quantity` as a positive number of units returned.",
    "- Rows with a missing Customer ID are kept in both sets.",
]
open(LOG_OUT, "w", encoding="utf-8").write("\n".join(lines) + "\n")

print("\n".join(lines))
