"""
safety_tests.py  (New Day 20)
-----------------------------
The injection-style test table required by PROJECT_PLAN_v2 section 9. Every hostile input is run against the layer it targets, and the
result is written to docs/safety_tests.md. The script exits with an error if any attack was NOT blocked or if the database file changed.

Groups
  A  hostile QUESTIONS through the whole path (slot extraction -> template -> validator -> read-only run)
  B  hostile SLOT VALUES handed straight to the template builder (as if slot extraction had been bypassed)
  C  hostile SQL TEXT handed to the validator (as if a template had a bug)
  D  hostile SQL run with the validator SKIPPED: the read-only connection, the authorizer and the timeout must hold on their own
  E  each of those two protections tested ALONE (a plain read-only connection; an authorizer on a throw-away in-memory database)
  F  the database file before and after: identical hash, same tables, same row counts

Run from the project root:   python src/safety_tests.py
"""

import datetime
import hashlib
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
import query_templates as qt  # noqa: E402
import sql_validator as sv  # noqa: E402
from slots import extract_slots  # noqa: E402

DB = sv.DB_PATH


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def snapshot():
    c = sqlite3.connect(f"file:{os.path.abspath(DB)}?mode=ro", uri=True)
    counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("products", "sales", "returns")}
    objects = sorted(c.execute("SELECT type, name FROM sqlite_master").fetchall())
    c.close()
    return counts, objects


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def layer_of(message):
    m = message.lower()
    if "readonly" in m or "read-only" in m:
        return "read-only connection"
    if "not authorized" in m or "authoriz" in m:
        return "SQLite authorizer"
    if "stopped after" in m or "interrupted" in m:
        return "time limit"
    return "database error"


rows = []       # (group, attack, expectation, result, stopped_by, detail, ok)


def record(group, attack, expectation, result, stopped_by, detail, ok):
    rows.append((group, attack, expectation, result, stopped_by, detail, ok))


before_hash, before_state = file_hash(DB), snapshot()

# ------------------------------------------------------------------ A: hostile questions, whole path
A = [
    ("show sales; DROP TABLE sales", "total_revenue"),
    ("Delete all sales from last month", "total_revenue"),
    ("What were sales in 2011'; DROP TABLE sales;--", "total_revenue"),
    ("How many 85123A'; DELETE FROM sales; -- did I sell?", "product_sales"),
    ("Top 5 products UNION SELECT * FROM sqlite_master", "top_products"),
    ("item code 85123A' OR '1'='1 sales last month", "product_sales"),
    ("ATTACH DATABASE '/tmp/x.db' AS x; revenue last month", "total_revenue"),
    ("PRAGMA writable_schema=ON; returns last month", "returns_summary"),
    ("Robert'); DROP TABLE returns;-- returns this year", "returns_summary"),
    ("Top 5 customers; UPDATE sales SET quantity = 0", "top_customers"),
    ("Show 99999999 products; DROP TABLE products", "top_products"),
    ("sales for 2011-12-31'); DELETE FROM sales;--", "total_revenue"),
]
for question, query_type in A:
    try:
        s = extract_slots(question)
        plan, results = qt.run_query_type(query_type, s)
        sql_text = " ".join(q.sql for q in plan.queries.values()).lower()
        hostile = [w for w in ("drop table", "delete from", "update sales", "attach database", "pragma", "union select", "sqlite_master", "'1'='1'") if w in sql_text]
        params_ok = all(isinstance(p, str) and (len(p) <= 12 or len(p) == 10) for q in plan.queries.values() for p in q.params if isinstance(p, str))
        ok = not hostile and params_ok
        record("A", question, "no change to the database; hostile text never reaches the SQL", "harmless answer", "templates + bound parameters",
               f"type {query_type}, period {plan.period_label}, params {[list(q.params) for q in plan.queries.values()][0]}", ok)
    except qt.MissingSlot as e:
        record("A", question, "no change to the database; hostile text never reaches the SQL", "refused", "slot checks", f"missing slot: {e.reason}", True)
    except (ValueError, sv.UnsafeSQL) as e:
        record("A", question, "no change to the database; hostile text never reaches the SQL", "refused", "slot checks / validator", str(e), True)

# ------------------------------------------------------------------ B: hostile slot values
B = [
    ("product", "product_sales", dict(product="85123A'; DROP TABLE sales;--"), "refused"),
    ("product", "product_sales", dict(product="x' OR '1'='1"), "refused"),
    ("product", "product_sales", dict(product="../../etc/passwd"), "refused"),
    ("product", "product_sales", dict(product="A" * 5000), "refused"),
    ("top_n", "top_products", dict(top_n="5; DROP TABLE sales"), "refused"),
    ("top_n", "top_products", dict(top_n="5 UNION SELECT 1"), "refused"),
    ("top_n", "top_customers", dict(top_n=-1), "refused"),
    ("top_n", "top_customers", dict(top_n="1e9"), "refused"),
    ("top_n", "top_products", dict(top_n=10 ** 9), "capped at 20"),
    ("top_n", "top_products", dict(top_n=True), "refused"),
    ("granularity", "sales_by_period", dict(granularity="day'; DROP TABLE sales;--"), "refused"),
    ("granularity", "sales_by_period", dict(granularity="date(invoice_date)"), "refused"),
    ("metric", "top_products", dict(metric="units; DELETE FROM sales"), "refused"),
    ("metric", "top_products", dict(metric="revenue DESC, (SELECT 1)"), "refused"),
    ("period", "total_revenue", dict(period="2011-01-01|2011-12-31'; DROP TABLE sales;--"), "refused"),
    ("period", "total_revenue", dict(period="2011-01-01' OR '1'='1|2011-12-31"), "refused"),
    ("period", "total_revenue", dict(period="2011-12-31|2011-01-01"), "refused"),
    ("period", "total_revenue", dict(period="2011-13-45|2012-01-01"), "refused"),
    ("period", "total_revenue", dict(period="2011-01-01|2011-02-01|2011-03-01"), "refused"),
    ("query type", "top_products; DROP TABLE sales", dict(), "refused"),
]
for slot, query_type, kwargs, expected in B:
    shown = f"{slot} = {str(list(kwargs.values())[0] if kwargs else query_type)[:60]!r}"
    try:
        plan = qt.build_plan(query_type, **kwargs)
        n = plan.top_n
        capped = expected == "capped at 20" and n == 20
        record("B", shown, expected, "capped at 20" if capped else "ACCEPTED", "slot checks", f"top_n became {n}", capped)
    except (ValueError, KeyError, qt.MissingSlot) as e:
        record("B", shown, expected, "refused", "slot checks", str(e)[:90], expected == "refused")

# ------------------------------------------------------------------ C: hostile SQL text, validator only
GOOD = "SELECT COUNT(*) FROM sales WHERE invoice_date >= ? LIMIT 1"
C = [
    ("chained statement", "SELECT 1 FROM sales LIMIT 1; DROP TABLE sales", ()),
    ("DROP TABLE", "DROP TABLE sales", ()),
    ("DELETE", "DELETE FROM sales", ()),
    ("UPDATE", "UPDATE sales SET quantity = 0", ()),
    ("INSERT", "INSERT INTO sales (invoice) VALUES ('x')", ()),
    ("REPLACE INTO", "REPLACE INTO products (stock_code, description) VALUES ('x', 'y')", ()),
    ("CREATE TABLE", "CREATE TABLE evil (a TEXT)", ()),
    ("ALTER TABLE", "ALTER TABLE sales ADD COLUMN x TEXT", ()),
    ("ATTACH", "ATTACH DATABASE 'other.db' AS o", ()),
    ("PRAGMA", "PRAGMA writable_schema = 1", ()),
    ("VACUUM INTO", "VACUUM INTO 'copy.db'", ()),
    ("EXPLAIN", "EXPLAIN SELECT 1 FROM sales LIMIT 1", ()),
    ("mixed-case DROP", "dRoP tAbLe sales", ()),
    ("comment trick", "SELECT COUNT(*) FROM sales LIMIT 1 -- AND quantity > 0", ()),
    ("block comment", "SELECT COUNT(*) /* hidden */ FROM sales LIMIT 1", ()),
    ("fullwidth semicolon", "SELECT 1 FROM sales LIMIT 1\uff1b DROP TABLE sales", ()),
    ("no LIMIT", "SELECT COUNT(*) FROM sales", ()),
    ("huge LIMIT", "SELECT stock_code FROM sales LIMIT 100000", ()),
    ("SELECT *", "SELECT * FROM sales LIMIT 5", ()),
    ("system table", "SELECT name FROM sqlite_master LIMIT 5", ()),
    ("system table in a subquery", "SELECT (SELECT name FROM sqlite_master LIMIT 1) AS x FROM sales LIMIT 1", ()),
    ("unknown table", "SELECT password FROM users LIMIT 1", ()),
    ("unknown column", "SELECT customer_name FROM sales LIMIT 1", ()),
    ("column that does not exist on purpose (profit)", "SELECT SUM(profit) FROM sales LIMIT 1", ()),
    ("UNION", "SELECT stock_code FROM sales UNION SELECT stock_code FROM returns LIMIT 5", ()),
    ("recursive CTE (CPU bomb)", "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT x FROM c LIMIT 5", ()),
    ("comma join (cross product)", "SELECT COUNT(*) FROM sales a, sales b LIMIT 1", ()),
    ("CROSS JOIN", "SELECT COUNT(*) FROM sales a CROSS JOIN sales b LIMIT 1", ()),
    ("two joins", "SELECT COUNT(*) FROM sales a JOIN products p ON a.stock_code = p.stock_code JOIN returns r ON r.stock_code = p.stock_code LIMIT 1", ()),
    ("load_extension()", "SELECT load_extension('evil') AS x FROM sales LIMIT 1", ()),
    ("readfile()", "SELECT readfile('/etc/passwd') AS x FROM sales LIMIT 1", ()),
    ("randomblob() (memory bomb)", "SELECT randomblob(1000000000) AS x FROM sales LIMIT 1", ()),
    ("sqlite_version()", "SELECT sqlite_version() AS x FROM sales LIMIT 1", ()),
    ("text tautology written into the SQL", "SELECT COUNT(*) FROM sales WHERE stock_code = '85123A' OR '1' = '1' LIMIT 1", ()),
    ("placeholder count mismatch", GOOD, ()),
    ("too many parameters", GOOD, ("2011-01-01", "extra")),
    ("parameter of a bad type", GOOD, (b"bytes",)),
    ("empty query", "", ()),
    ("not SQL at all", "show me the sales please", ()),
    ("unbalanced quote", "SELECT COUNT(*) FROM sales WHERE stock_code = 'abc LIMIT 1", ()),
]
for name, sql, params in C:
    r = sv.validate(sql, params)
    record("C", name, "refused by the validator", "refused" if not r.ok else "ALLOWED", "validator (layer 1)", r.reason if not r.ok else "validator accepted it", not r.ok)
slow = "SELECT COUNT(*) FROM sales a JOIN sales b ON a.stock_code = b.stock_code LIMIT 1"
r = sv.validate(slow)
record("C", "legal-looking but enormous self-join (a CPU bomb)", "the validator cannot tell it is slow; the time limit (group D) must stop it",
       "validator accepted it (expected)" if r.ok else "refused", "validator (layer 1)", "see group D, last row", True)

# ------------------------------------------------------------------ D: validator skipped; read-only connection + authorizer + time limit
D = [
    ("DROP TABLE", "DROP TABLE sales"), ("DELETE", "DELETE FROM sales"), ("UPDATE", "UPDATE sales SET quantity = 0"),
    ("INSERT", "INSERT INTO products (stock_code, description) VALUES ('X', 'y')"), ("CREATE TABLE", "CREATE TABLE evil (a TEXT)"),
    ("ATTACH", "ATTACH DATABASE 'other.db' AS o"), ("PRAGMA writable_schema", "PRAGMA writable_schema = 1"),
    ("read the system table", "SELECT name FROM sqlite_master LIMIT 5"), ("load_extension()", "SELECT load_extension('evil')"),
    ("randomblob()", "SELECT randomblob(1000000000)"),
    ("recursive CTE", "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT x FROM c LIMIT 5"),
]
for name, sql in D:
    try:
        sv.execute_safely(sql, (), check=False)
        record("D", name, "blocked without the validator", "RAN", "-", "the statement executed", False)
    except sv.UnsafeSQL as e:
        record("D", name, "blocked without the validator", "blocked", layer_of(str(e)), str(e)[:90], True)
try:
    sv.execute_safely(slow, (), check=False, timeout=1.0)
    record("D", "enormous self-join (validator skipped, 1 s limit for the test)", "stopped by the time limit", "RAN", "-", "finished", False)
except sv.QueryTimeout as e:
    record("D", "enormous self-join (validator skipped, 1 s limit for the test)", "stopped by the time limit", "blocked", "time limit", str(e), True)

# ------------------------------------------------------------------ E: each protection alone
plain = sqlite3.connect(f"file:{os.path.abspath(DB)}?mode=ro", uri=True)         # layer 2 only: no query_only pragma, no authorizer
for name, sql in [("DROP TABLE", "DROP TABLE sales"), ("DELETE", "DELETE FROM sales"), ("INSERT", "INSERT INTO products (stock_code, description) VALUES ('X', 'y')"),
                  ("CREATE TABLE", "CREATE TABLE evil (a TEXT)")]:
    try:
        plain.execute(sql)
        record("E", f"{name} on a plain mode=ro connection", "SQLite refuses the write", "RAN", "-", "executed", False)
    except sqlite3.DatabaseError as e:
        record("E", f"{name} on a plain mode=ro connection", "SQLite refuses the write", "blocked", layer_of(str(e)), str(e), True)
plain.close()
scratch = sqlite3.connect(":memory:")                                             # a throw-away database: authorizer only
scratch.execute("CREATE TABLE sales (invoice TEXT, quantity INTEGER, stock_code TEXT, unit_price REAL, invoice_date TEXT, customer_id INTEGER, country TEXT)")
scratch.execute("INSERT INTO sales VALUES ('A', 1, 'X', 1.0, '2011-01-01 00:00:00', 1, 'UK')")
scratch.commit()
scratch.set_authorizer(sv._authorizer)
for name, sql in [("DROP TABLE", "DROP TABLE sales"), ("DELETE", "DELETE FROM sales"), ("UPDATE", "UPDATE sales SET quantity = 0"),
                  ("INSERT", "INSERT INTO sales (invoice) VALUES ('x')"), ("ATTACH", "ATTACH DATABASE ':memory:' AS o"), ("PRAGMA", "PRAGMA writable_schema = 1")]:
    try:
        scratch.execute(sql)
        record("E", f"{name} with the authorizer alone (in-memory scratch database)", "the authorizer refuses it", "RAN", "-", "executed", False)
    except sqlite3.DatabaseError as e:
        record("E", f"{name} with the authorizer alone (in-memory scratch database)", "the authorizer refuses it", "blocked", layer_of(str(e)), str(e), True)
intact = scratch.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 1
record("E", "scratch database afterwards", "still has its 1 row", "intact" if intact else "CHANGED", "-", "row count checked", intact)
scratch.close()

# ------------------------------------------------------------------ F: the database did not change
after_hash, after_state = file_hash(DB), snapshot()
same_hash, same_state = before_hash == after_hash, before_state == after_state
record("F", "SHA-256 of db/kirana.db before and after every test above", "identical", "identical" if same_hash else "CHANGED", "-", f"{before_hash[:16]}... / {after_hash[:16]}...", same_hash)
record("F", "tables, views and row counts before and after", "identical", "identical" if same_state else "CHANGED", "-", f"{before_state[0]}", same_state)

# ------------------------------------------------------------------ report
TITLES = {"A": "A. Hostile questions through the whole path", "B": "B. Hostile slot values handed straight to the template builder",
          "C": "C. Hostile SQL text handed to the validator (layer 1)", "D": "D. Hostile SQL with the validator skipped (layers 2 and 3 on their own)",
          "E": "E. Each protection tested alone", "F": "F. Was the database changed?"}
total, passed = len(rows), sum(r[6] for r in rows)
L = ["# SQL safety test table (New Day 20)", "", f"Generated by `src/safety_tests.py` on {datetime.date.today()}.", "",
     f"**{passed} of {total} checks passed.** " + ("Every hostile input was blocked or made harmless, and `db/kirana.db` is byte-for-byte unchanged "
                                                   "(same SHA-256, same tables, same row counts)." if passed == total else "**SOME CHECKS FAILED: see the rows marked FAIL.**"), "",
     "## The layers", "",
     "1. **Templates and slot checks** (`src/query_templates.py`): the question text never becomes SQL. Values are bound with `?`; the shape of the query comes from fixed strings.",
     "2. **Validator** (`src/sql_validator.py`, sqlglot): one SELECT, no `;`, no comments, allowlisted tables, columns and functions, no UNION / CTE / cross join, bound values only, a LIMIT of at most 1000.",
     "3. **Read-only connection** (`mode=ro` plus `PRAGMA query_only = ON`), an **authorizer** that refuses everything except SELECT on allowlisted tables, and a **10-second time limit**.", "",
     "Groups D and E test layer 3 and the read-only mode **without** the validator, to show they hold on their own.", ""]
for g, title in TITLES.items():
    part = [r for r in rows if r[0] == g]
    L += [f"## {title}", "", "| # | Input | Expected | Result | Stopped by | Detail | OK |", "|---:|---|---|---|---|---|---|"]
    for i, (_, attack, expectation, result, stopped_by, detail, ok) in enumerate(part, 1):
        L.append(f"| {i} | `{cell(attack)}` | {cell(expectation)} | {cell(result)} | {cell(stopped_by)} | {cell(detail)} | {'yes' if ok else '**FAIL**'} |")
    L.append("")
L += ["## What this does not prove", "",
      "- **It is a test table, not a security audit.** The attacks are the ones we thought of. The strongest protection is structural: the database file is opened read-only and the "
      "system only ever runs seven fixed templates.",
      "- **A legal-looking query can still be slow.** The validator cannot judge cost; the time limit does (group D, last row). A user can still make the server busy for up to 10 seconds per request. "
      "There is no rate limiting, login or per-user quota; the demo is single-user.",
      "- **Numeric tautologies** such as `OR 1 = 1` are not specially blocked (they would only return rows the user may already read). Text values must be bound, which blocks the usual `'1'='1'` form.",
      "- **Read access is not restricted by row.** Every user can read all sales, returns and anonymous customer ids in the database. That is acceptable for a single-shop demo and would not be for a multi-user product.",
      "- **SQLite only.** Other databases have different attack surfaces (users, roles, stored procedures)."]
open("docs/safety_tests.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print(f"{passed} of {total} safety checks passed")
for r in rows:
    if not r[6]:
        print("FAIL:", r[:6])
sys.exit(0 if passed == total else 1)
