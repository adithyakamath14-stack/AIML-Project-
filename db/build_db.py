"""
build_db.py
-----------
Builds the SQLite database (db/kirana.db) that the question-routing system will
query. The data is the Online Retail II dataset, a UK online WHOLESALE gift
retailer. We treat it as a "kirana-style retail transaction dataset"; it is not
data from a real kirana store.

Tables:
  products(stock_code, description)
  sales(invoice, stock_code, quantity, unit_price, invoice_date, customer_id, country)
  returns(invoice, stock_code, quantity, unit_price, invoice_date, customer_id, country)
  view sales_revenue = sales + a revenue column (quantity * unit_price)

There is deliberately NO stock-level table: the dataset has no stock information,
so questions like "how much sugar is left?" cannot be answered from this database.

Run from the project root:   python db/build_db.py
To rebuild an existing file: python db/build_db.py --rebuild
"""

import argparse
import os
import sqlite3
import sys

import pandas as pd

SALES_PATH = "dataset/online_retail_cleaned.csv"   # valid sales   (made by src/clean_data.py)
RETURNS_PATH = "dataset/returns.csv"               # cancelled invoices (made by src/clean_data.py)
DB_PATH = "db/kirana.db"

parser = argparse.ArgumentParser()
parser.add_argument("--rebuild", action="store_true", help="replace an existing database file")
args = parser.parse_args()

# Never overwrite an existing database by accident.
if os.path.exists(DB_PATH) and not args.rebuild:
    sys.exit(f"{DB_PATH} already exists. Run with --rebuild if you want to replace it.")


# ---------------------------------------------------------------
# 1. SALES and 2. RETURNS: the two files made by src/clean_data.py
#    (all cleaning rules live there, including the "cancelled within 1 hour" pairing)
# ---------------------------------------------------------------
types = {"Invoice": str, "StockCode": str}
sales = pd.read_csv(SALES_PATH, dtype=types, parse_dates=["InvoiceDate"])
returns = pd.read_csv(RETURNS_PATH, dtype=types, parse_dates=["InvoiceDate"])   # Quantity is already positive

sales_descriptions = sales[["StockCode", "Description"]]       # used for the products table
return_descriptions = returns[["StockCode", "Description"]]

# ---------------------------------------------------------------
# 3. PRODUCTS: one description per StockCode (the most common one)
# ---------------------------------------------------------------
all_descriptions = pd.concat([sales_descriptions, return_descriptions]).dropna()
products = (all_descriptions.groupby("StockCode")["Description"]
            .agg(lambda s: s.mode().iloc[0]).str.strip()
            .rename_axis("stock_code").reset_index(name="description")
            .sort_values("stock_code").reset_index(drop=True))


def to_db_columns(df):
    """Rename columns to SQL-friendly names and make dates and Customer ID database-ready."""
    out = pd.DataFrame({
        "invoice": df["Invoice"],
        "stock_code": df["StockCode"],
        "quantity": df["Quantity"].astype("int64"),
        "unit_price": df["Price"],
        "invoice_date": df["InvoiceDate"].dt.strftime("%Y-%m-%d %H:%M:%S"),   # ISO text, sorts correctly
        "customer_id": df["Customer ID"].astype("Int64"),                     # whole number, may be empty
        "country": df["Country"],
    })
    # Empty Customer IDs must become NULL in the database
    out["customer_id"] = out["customer_id"].astype(object).where(out["customer_id"].notna(), None)
    return out


sales_db = to_db_columns(sales)
returns_db = to_db_columns(returns)

# ---------------------------------------------------------------
# 4. CREATE THE DATABASE
# ---------------------------------------------------------------
SCHEMA = """
CREATE TABLE products (
    stock_code  TEXT PRIMARY KEY,
    description TEXT NOT NULL
);

CREATE TABLE sales (
    invoice      TEXT    NOT NULL,
    stock_code   TEXT    NOT NULL REFERENCES products(stock_code),
    quantity     INTEGER NOT NULL CHECK (quantity > 0),
    unit_price   REAL    NOT NULL CHECK (unit_price > 0),
    invoice_date TEXT    NOT NULL,
    customer_id  INTEGER,
    country      TEXT    NOT NULL
);

CREATE TABLE returns (
    invoice      TEXT    NOT NULL,
    stock_code   TEXT    NOT NULL REFERENCES products(stock_code),
    quantity     INTEGER NOT NULL CHECK (quantity > 0),
    unit_price   REAL    NOT NULL CHECK (unit_price > 0),
    invoice_date TEXT    NOT NULL,
    customer_id  INTEGER,
    country      TEXT    NOT NULL
);

-- product + date together: makes "was this product sold in this period?" fast
-- (without it, the "slow or unsold products" question took 6-11 seconds)
CREATE INDEX idx_sales_product_date ON sales(stock_code, invoice_date);
CREATE INDEX idx_sales_date    ON sales(invoice_date);
CREATE INDEX idx_sales_cust    ON sales(customer_id);
CREATE INDEX idx_returns_product ON returns(stock_code);
CREATE INDEX idx_returns_date    ON returns(invoice_date);

CREATE VIEW sales_revenue AS
SELECT *, quantity * unit_price AS revenue FROM sales;
"""

os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
tmp_path = DB_PATH + ".building"           # build in a temporary file, then move it into place
if os.path.exists(tmp_path):
    os.remove(tmp_path)

conn = sqlite3.connect(tmp_path)
conn.executescript(SCHEMA)
products.to_sql("products", conn, if_exists="append", index=False)
sales_db.to_sql("sales", conn, if_exists="append", index=False, chunksize=100_000)
returns_db.to_sql("returns", conn, if_exists="append", index=False, chunksize=100_000)
conn.commit()
conn.close()
os.replace(tmp_path, DB_PATH)
print(f"Built {DB_PATH}  ({os.path.getsize(DB_PATH) / 1e6:.0f} MB)")

# ---------------------------------------------------------------
# 5. VERIFY: reopen the finished file READ-ONLY, the way the app will
# ---------------------------------------------------------------
ro = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
ro.execute("PRAGMA query_only = ON")


def one(sql):
    return ro.execute(sql).fetchone()[0]


print("\nRow counts (database vs source data):")
for table, expected in [("products", len(products)), ("sales", len(sales_db)), ("returns", len(returns_db))]:
    actual = one(f"SELECT COUNT(*) FROM {table}")
    assert actual == expected, f"{table}: database has {actual}, expected {expected}"
    print(f"  {table:<9}{actual:>10,}   OK")

print("\nIntegrity checks:")
orphans = one("SELECT COUNT(*) FROM sales s LEFT JOIN products p USING(stock_code) WHERE p.stock_code IS NULL")
orphans_r = one("SELECT COUNT(*) FROM returns r LEFT JOIN products p USING(stock_code) WHERE p.stock_code IS NULL")
print(f"  sales rows with an unknown product:   {orphans}")
print(f"  returns rows with an unknown product: {orphans_r}")
assert orphans == 0 and orphans_r == 0
print(f"  sales rows with empty customer_id:    {one('SELECT COUNT(*) FROM sales WHERE customer_id IS NULL'):,}  (kept as NULL)")

print("\nRead-only check (the database must refuse writes):")
try:
    ro.execute("INSERT INTO products VALUES ('TEST', 'should be refused')")
    print("  PROBLEM: the write was accepted!")
except sqlite3.OperationalError as e:
    print(f"  INSERT refused: {e}")

print("\nSample queries:")
print("  Sales date range:   ", ro.execute("SELECT MIN(invoice_date), MAX(invoice_date) FROM sales").fetchone())
print("  Returns date range: ", ro.execute("SELECT MIN(invoice_date), MAX(invoice_date) FROM returns").fetchone())
print(f"  Total sales revenue: {one('SELECT SUM(revenue) FROM sales_revenue'):,.0f}")
print(f"  Units returned:      {one('SELECT SUM(quantity) FROM returns'):,}")
print("  Top 5 products by units sold:")
for code, desc, units in ro.execute("""SELECT p.stock_code, p.description, SUM(s.quantity) AS units
                                       FROM sales s JOIN products p USING(stock_code)
                                       GROUP BY p.stock_code ORDER BY units DESC LIMIT 5"""):
    print(f"    {code:<8}{desc:<38}{units:>9,}")
ro.close()
