"""
sql_validator.py
----------------
Safe SQL access for the kirana database (New Day 20). Three independent layers, so that no single mistake can change data.

  LAYER 1  `validate(sql, params)`  checks the query text with sqlglot BEFORE it runs:
             - exactly one statement, no ";" and no comments in the text
             - the statement is a plain SELECT (no UNION, no WITH/CTE, no INSERT/UPDATE/DELETE/DROP/CREATE/ALTER/ATTACH/PRAGMA ...)
             - only the allowlisted tables and columns (products, sales, returns, view sales_revenue)
             - only the allowlisted functions (SUM, COUNT, ROUND, UPPER, LOWER, MIN, MAX, AVG, SUBSTR, COALESCE, DATE)
             - no comma/cross joins; at most one JOIN; every JOIN has an ON condition
             - a LIMIT that is a whole number no larger than MAX_ROWS
             - every value is a "?" placeholder bound separately (the number of "?" equals the number of parameters)
  LAYER 2  `connect_readonly()`     opens the file with mode=ro and PRAGMA query_only = ON, so SQLite itself refuses any write.
  LAYER 3  an SQLite authorizer     refuses every operation except SELECT, reading allowlisted tables, and allowlisted functions,
           and a progress handler    stops any query that runs longer than TIMEOUT_SECONDS.

`execute_safely(sql, params)` runs all three. Layers 2 and 3 do not depend on layer 1: tests/test_sql_safety.py sends hostile
SQL straight to them, skipping the validator, to show each one holds on its own.

Why not just "the questions never become SQL"? Because the templates (src/query_templates.py) are the only thing that ever produces
SQL, and templates are code that can have bugs. This module assumes the template layer can be wrong.
"""

import logging
import os
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, List, Sequence, Tuple

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

logging.getLogger("sqlglot").setLevel(logging.ERROR)              # sqlglot warns when it falls back to a generic parse of non-SELECT text

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "db", "kirana.db")
MAX_ROWS = 1000
TIMEOUT_SECONDS = 10.0

ALLOWED_COLUMNS = {
    "products": {"stock_code", "description"},
    "sales": {"invoice", "stock_code", "quantity", "unit_price", "invoice_date", "customer_id", "country"},
    "returns": {"invoice", "stock_code", "quantity", "unit_price", "invoice_date", "customer_id", "country"},
    "sales_revenue": {"invoice", "stock_code", "quantity", "unit_price", "invoice_date", "customer_id", "country", "revenue"},
}
ALLOWED_TABLES = set(ALLOWED_COLUMNS)
ALLOWED_FUNCTION_CLASSES = (exp.Sum, exp.Count, exp.Round, exp.Upper, exp.Lower, exp.Min, exp.Max, exp.Avg, exp.Substring, exp.Coalesce,
                            exp.Exists, exp.And, exp.Or)                      # And / Or / Exists are operators that sqlglot files under functions
ALLOWED_DATE_MODIFIERS = {"weekday 0", "-6 days"}
ALLOWED_ANONYMOUS_FUNCTIONS = {"date"}                                        # SQLite's date(): used to find the Monday of a week


class UnsafeSQL(Exception):
    """The query was refused before or during execution. `args[0]` says why."""


class QueryTimeout(UnsafeSQL):
    """The query ran longer than the time limit and was stopped."""


@dataclass
class ValidationResult:
    ok: bool
    reason: str = ""


def _refuse(reason):
    return ValidationResult(False, reason)


def validate(sql: str, params: Sequence[Any] = ()) -> ValidationResult:
    """Layer 1. Returns ValidationResult(ok, reason); never raises for bad SQL."""
    if not isinstance(sql, str) or not sql.strip():
        return _refuse("empty query")
    if ";" in sql:
        return _refuse("';' is not allowed (one statement only, no chaining)")
    if "--" in sql or "/*" in sql or "*/" in sql:
        return _refuse("comments are not allowed")
    try:
        statements = sqlglot.parse(sql, read="sqlite")
    except SqlglotError as error:
        return _refuse(f"could not parse: {str(error)[:80]}")
    if len(statements) != 1 or statements[0] is None:
        return _refuse("exactly one statement is required")
    tree = statements[0]
    if not isinstance(tree, exp.Select):
        return _refuse(f"only a plain SELECT is allowed (got {type(tree).__name__.upper()})")
    if list(tree.find_all(exp.With)):
        return _refuse("WITH / CTE is not allowed")
    for node in tree.walk():
        if isinstance(node, (exp.Union, exp.Intersect, exp.Except)):
            return _refuse("UNION / INTERSECT / EXCEPT are not allowed")
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command, exp.Pragma, exp.Attach)):
            return _refuse(f"{type(node).__name__.upper()} is not allowed")

    # tables, aliases, joins
    aliases, tables_used = {}, set()
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name not in ALLOWED_TABLES:
            return _refuse(f"table '{table.name}' is not allowed")
        tables_used.add(name)
        aliases[(table.alias or table.name).lower()] = name
    joins = list(tree.find_all(exp.Join))
    if len(joins) > 1:
        return _refuse("at most one JOIN is allowed")
    for join in joins:
        if not (join.args.get("on") or join.args.get("using")):
            return _refuse("a JOIN needs an ON condition (no cross joins)")
    if any(isinstance(n, exp.Star) for n in tree.walk()) and not all(isinstance(n.parent, exp.Count) for n in tree.find_all(exp.Star)):
        return _refuse("'SELECT *' is not allowed; name the columns")

    # columns
    defined = {a.alias.lower() for a in tree.find_all(exp.Alias) if a.alias}
    union_of_columns = set().union(*(ALLOWED_COLUMNS[t] for t in tables_used)) if tables_used else set()
    for column in tree.find_all(exp.Column):
        name = column.name.lower()
        qualifier = column.table.lower() if column.table else ""
        if qualifier:
            table = aliases.get(qualifier)
            if table is None:
                return _refuse(f"unknown table alias '{column.table}'")
            if name not in ALLOWED_COLUMNS[table]:
                return _refuse(f"column '{column.table}.{column.name}' is not allowed")
        elif name not in union_of_columns and name not in defined:
            return _refuse(f"column '{column.name}' is not allowed")

    # functions
    for func in tree.find_all(exp.Func):
        if isinstance(func, exp.Anonymous):
            if func.name.lower() not in ALLOWED_ANONYMOUS_FUNCTIONS:
                return _refuse(f"function '{func.name}' is not allowed")
        elif not isinstance(func, ALLOWED_FUNCTION_CLASSES):
            return _refuse(f"function '{func.sql_name()}' is not allowed")

    # string literals: values must be bound with "?"; the only text allowed in the SQL is the fixed date() modifiers of the weekly template
    for literal in tree.find_all(exp.Literal):
        if literal.is_string:
            parent = literal.parent
            if not (isinstance(parent, exp.Anonymous) and parent.name.lower() == "date" and literal.name in ALLOWED_DATE_MODIFIERS):
                return _refuse("text values must be passed as bound parameters, not written in the SQL")

    # LIMIT
    limit = tree.args.get("limit")
    if limit is None:
        return _refuse("a LIMIT is required")
    value = limit.args.get("expression")
    if not (isinstance(value, exp.Literal) and not value.is_string and value.name.isdigit()):
        return _refuse("LIMIT must be a whole-number literal")
    if not 1 <= int(value.name) <= MAX_ROWS:
        return _refuse(f"LIMIT must be between 1 and {MAX_ROWS}")

    # bound values
    placeholders = len(list(tree.find_all(exp.Placeholder)))
    if placeholders != len(params):
        return _refuse(f"{placeholders} placeholder(s) but {len(params)} parameter(s)")
    for p in params:
        if not isinstance(p, (str, int, float)) or isinstance(p, bool):
            return _refuse(f"parameter of type {type(p).__name__} is not allowed")
    return ValidationResult(True)


def safety_report(sql: str, params: Sequence[Any] = ()) -> dict:
    """The safety check of one query in plain words, for the demo screen (New Day 24). It calls the real validator and does not run the query."""
    result = validate(sql, params)
    if not result.ok:
        return {"passed": False, "reason": result.reason, "checks": []}
    tree = sqlglot.parse_one(sql, read="sqlite")
    tables = sorted({table.name.lower() for table in tree.find_all(exp.Table)})
    limit = tree.args["limit"].args["expression"].name
    return {"passed": True, "reason": "", "checks": [
        "One plain SELECT, with no chained statements or comments",
        f"Only allowed tables: {', '.join(tables)}",
        f"Row limit: {limit} (maximum {MAX_ROWS})",
        f"{len(params)} value(s) sent separately from the SQL",
        "Runs on a read-only database connection",
        f"Stopped if it runs longer than {TIMEOUT_SECONDS:.0f} seconds",
    ]}


# ------------------------------------------------------------------ layers 2 and 3
def connect_readonly(db_path: str = DB_PATH) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{os.path.abspath(db_path)}?mode=ro", uri=True)
    connection.execute("PRAGMA query_only = ON")
    connection.set_authorizer(_authorizer)                                      # set after the PRAGMA above, which it would refuse
    return connection


def _authorizer(action, arg1, arg2, db_name, trigger):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:                                           # arg1 = table, arg2 = column
        table = (arg1 or "").lower()
        if table in ALLOWED_COLUMNS and ((arg2 or "").lower() in ALLOWED_COLUMNS[table] or arg2 == ""):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION:                                       # arg2 = function name
        name = (arg2 or "").lower()
        return sqlite3.SQLITE_OK if name in {"sum", "count", "round", "upper", "lower", "min", "max", "avg", "substr", "substring",
                                              "coalesce", "date", "ifnull", "abs", "total"} else sqlite3.SQLITE_DENY
    if action == getattr(sqlite3, "SQLITE_RECURSIVE", 33):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_DENY                                                  # every write, ATTACH, PRAGMA, CREATE ... is refused


def execute_safely(sql: str, params: Sequence[Any] = (), db_path: str = DB_PATH, timeout: float = TIMEOUT_SECONDS,
                   check: bool = True) -> Tuple[List[str], List[tuple]]:
    """Validate (unless check=False, used only by the safety tests), then run on a read-only, authorised, time-limited connection.
    Returns (column names, rows). Raises UnsafeSQL (refused) or QueryTimeout."""
    if check:
        result = validate(sql, params)
        if not result.ok:
            raise UnsafeSQL(result.reason)
    connection = connect_readonly(db_path)
    started = time.monotonic()

    def stop_if_too_slow():
        return 1 if time.monotonic() - started > timeout else 0                # a non-zero return interrupts the query

    connection.set_progress_handler(stop_if_too_slow, 10000)
    try:
        cursor = connection.execute(sql, tuple(params))
        rows = cursor.fetchmany(MAX_ROWS + 1)
        columns = [d[0] for d in cursor.description or []]
    except sqlite3.OperationalError as error:
        if "interrupted" in str(error).lower():
            raise QueryTimeout(f"query stopped after {timeout:.0f} s") from None
        raise UnsafeSQL(f"database refused the query: {error}") from None
    except sqlite3.DatabaseError as error:
        raise UnsafeSQL(f"database refused the query: {error}") from None
    finally:
        connection.close()
    return columns, rows[:MAX_ROWS]
