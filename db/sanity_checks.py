"""
sanity_checks.py
----------------
Checks that db/kirana.db is correct and that it can answer every planned question type.
It only READS the database (opened read-only) and never changes it.

Run from the project root:   python db/sanity_checks.py
"""

import sqlite3
import time

import pandas as pd

DB_PATH = "db/kirana.db"
SALES_CSV = "dataset/online_retail_cleaned.csv"
RETURNS_CSV = "dataset/returns.csv"

problems = []          # anything that fails is collected here and reported at the end

# Open the database read-only, exactly the way the app will later.
db = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
db.execute("PRAGMA query_only = ON")


def one(sql, params=()):
    return db.execute(sql, params).fetchone()[0]


def check(name, passed, detail=""):
    print(f"  [{'PASS' if passed else 'FAIL'}] {name}  {detail}")
    if not passed:
        problems.append(name)


# ---------------------------------------------------------------
# A. STRUCTURE: which tables, views and indexes exist?
# ---------------------------------------------------------------
print("A. STRUCTURE")
objects = db.execute("SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name").fetchall()
for kind, name in objects:
    print(f"   {kind:<6} {name}")
tables = {name for kind, name in objects if kind == "table"}
check("exactly the planned tables exist (products, sales, returns)", tables == {"products", "sales", "returns"})
for table in ("products", "sales", "returns"):
    cols = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
    print(f"   {table}: {cols}")

# ---------------------------------------------------------------
# B. INTEGRITY
# ---------------------------------------------------------------
print("\nB. INTEGRITY")
check("SQLite file integrity", one("PRAGMA integrity_check") == "ok")
check("no broken product links (foreign keys)", len(db.execute("PRAGMA foreign_key_check").fetchall()) == 0)
bad_dates = one("""SELECT COUNT(*) FROM (SELECT invoice_date FROM sales UNION ALL SELECT invoice_date FROM returns)
                   WHERE invoice_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] [0-9][0-9]:[0-9][0-9]:[0-9][0-9]'""")
check("every date is stored as YYYY-MM-DD HH:MM:SS", bad_dates == 0, f"(bad: {bad_dates})")
check("no sale has quantity <= 0 or price <= 0", one("SELECT COUNT(*) FROM sales WHERE quantity <= 0 OR unit_price <= 0") == 0)
check("no return has quantity <= 0 or price <= 0", one("SELECT COUNT(*) FROM returns WHERE quantity <= 0 OR unit_price <= 0") == 0)
check("no sale invoice starts with 'C'", one("SELECT COUNT(*) FROM sales WHERE invoice LIKE 'C%'") == 0)
check("every return invoice starts with 'C'", one("SELECT COUNT(*) FROM returns WHERE invoice NOT LIKE 'C%'") == 0)

# ---------------------------------------------------------------
# C. INDEPENDENT CROSS-CHECK against the CSV files (computed with pandas, not SQL)
# ---------------------------------------------------------------
print("\nC. DATABASE vs CSV FILES (computed independently with pandas)")
types = {"Invoice": str, "StockCode": str}
sales = pd.read_csv(SALES_CSV, dtype=types)
returns = pd.read_csv(RETURNS_CSV, dtype=types)
check("sales row count", one("SELECT COUNT(*) FROM sales") == len(sales), f"({len(sales):,})")
check("returns row count", one("SELECT COUNT(*) FROM returns") == len(returns), f"({len(returns):,})")

revenue_csv = (sales["Quantity"] * sales["Price"]).sum()
revenue_db = one("SELECT SUM(revenue) FROM sales_revenue")
check("total revenue", abs(revenue_csv - revenue_db) < 1, f"(CSV {revenue_csv:,.2f} vs DB {revenue_db:,.2f})")

top_csv = sales.groupby("StockCode")["Quantity"].sum().sort_values(ascending=False).head(5)
top_db = db.execute("SELECT stock_code, SUM(quantity) u FROM sales GROUP BY stock_code ORDER BY u DESC LIMIT 5").fetchall()
check("top 5 products by units", [(c, int(u)) for c, u in top_csv.items()] == top_db)

check("distinct customers", one("SELECT COUNT(DISTINCT customer_id) FROM sales") == sales["Customer ID"].nunique(),
      f"({one('SELECT COUNT(DISTINCT customer_id) FROM sales'):,})")
check("distinct countries", one("SELECT COUNT(DISTINCT country) FROM sales") == sales["Country"].nunique())

# ---------------------------------------------------------------
# D. WHAT IS IN THE DATA
# ---------------------------------------------------------------
print("\nD. DATA OVERVIEW")
print("   Sales dates:   ", db.execute("SELECT MIN(invoice_date), MAX(invoice_date) FROM sales").fetchone())
print("   Returns dates: ", db.execute("SELECT MIN(invoice_date), MAX(invoice_date) FROM returns").fetchone())
print("   Months with sales:", one("SELECT COUNT(DISTINCT substr(invoice_date, 1, 7)) FROM sales"))
print("   Products:", f"{one('SELECT COUNT(*) FROM products'):,}",
      "| sold at least once:", f"{one('SELECT COUNT(DISTINCT stock_code) FROM sales'):,}")
print("   Quantity per row: min", one("SELECT MIN(quantity) FROM sales"), "| max", f"{one('SELECT MAX(quantity) FROM sales'):,}")
print("   Unit price:       min", one("SELECT MIN(unit_price) FROM sales"), "| max", f"{one('SELECT MAX(unit_price) FROM sales'):,.2f}")
null_customers = one("SELECT COUNT(*) FROM sales WHERE customer_id IS NULL")
print(f"   Sales rows with no customer_id: {null_customers:,} ({null_customers / len(sales) * 100:.1f}%)")

# ---------------------------------------------------------------
# E. CAN THE DATABASE ANSWER EACH PLANNED QUESTION TYPE?
#    (quick example queries with bound parameters, NOT the final templates from Day 20)
# ---------------------------------------------------------------
print("\nE. ONE EXAMPLE QUERY PER PLANNED QUESTION TYPE   (period = November 2011)")
START, END = "2011-11-01", "2011-12-01"
examples = {
    "1 top_products": ("""SELECT p.description, SUM(s.quantity) units FROM sales s JOIN products p USING(stock_code)
                          WHERE s.invoice_date >= ? AND s.invoice_date < ? GROUP BY p.stock_code ORDER BY units DESC LIMIT 3""",
                       (START, END)),
    "2 total_revenue": ("SELECT ROUND(SUM(revenue), 2) FROM sales_revenue WHERE invoice_date >= ? AND invoice_date < ?",
                        (START, END)),
    "3 product_sales": ("""SELECT p.description, SUM(s.quantity), ROUND(SUM(s.quantity * s.unit_price), 2)
                           FROM sales s JOIN products p USING(stock_code)
                           WHERE s.stock_code = ? AND s.invoice_date >= ? AND s.invoice_date < ?""",
                        ("85123A", START, END)),
    "4 slow_or_unsold": ("""SELECT COUNT(*) FROM products p WHERE NOT EXISTS
                            (SELECT 1 FROM sales s WHERE s.stock_code = p.stock_code
                             AND s.invoice_date >= ? AND s.invoice_date < ?)""", (START, END)),
    "5 sales_by_period": ("""SELECT substr(invoice_date, 1, 7) month, ROUND(SUM(revenue)) FROM sales_revenue
                             WHERE invoice_date >= '2011-09-01' AND invoice_date < ? GROUP BY month""", (END,)),
    "6 top_customers": ("""SELECT customer_id, ROUND(SUM(revenue)) r FROM sales_revenue
                           WHERE customer_id IS NOT NULL AND invoice_date >= ? AND invoice_date < ?
                           GROUP BY customer_id ORDER BY r DESC LIMIT 3""", (START, END)),
    "7 returns_summary": ("""SELECT COUNT(*), SUM(quantity), ROUND(SUM(quantity * unit_price), 2) FROM returns
                            WHERE invoice_date >= ? AND invoice_date < ?""", (START, END)),
}
slowest = 0.0
for name, (sql, params) in examples.items():
    t0 = time.perf_counter()
    rows = db.execute(sql, params).fetchall()
    ms = (time.perf_counter() - t0) * 1000
    slowest = max(slowest, ms)
    check(f"{name} returns a result", len(rows) > 0 and rows[0][0] is not None, f"({ms:.0f} ms)")
    print(f"        {rows}")
check("every example query finishes in under 1 second", slowest < 1000, f"(slowest {slowest:.0f} ms)")

# ---------------------------------------------------------------
# F. WHAT THE DATABASE CANNOT ANSWER (these must become CLARIFY)
# ---------------------------------------------------------------
print("\nF. COLUMNS THAT ARE MISSING ON PURPOSE")
all_columns = {row[1] for t in ("products", "sales", "returns") for row in db.execute(f"PRAGMA table_info({t})")}
for wanted in ("stock_level", "quantity_in_stock", "cost_price", "profit", "supplier", "category"):
    check(f"no '{wanted}' column", wanted not in all_columns)
print("   NOTE: columns containing the word 'stock':", sorted(c for c in all_columns if "stock" in c))

print("\n" + ("ALL CHECKS PASSED" if not problems else f"{len(problems)} CHECK(S) FAILED: {problems}"))
db.close()
