"""
sql_guard.py
------------
Checks SQL written by the LLM before it runs. LLM SQL is more varied than our seven fixed templates (it may use subqueries,
WITH, or text values), so the frozen validator would refuse most of it. This guard allows more shapes but keeps the
database just as safe, with independent layers:

  1. `check()` parses the text with sqlglot: one SELECT only, known tables and columns, allowed functions, no cross joins.
  2. The database file is opened read-only.
  3. SQLite's authorizer refuses everything except reading the allowed tables and calling the allowed functions.
  4. A time limit, a row limit and a limit on the size of one value stop runaway queries.

Layers 2 to 4 do not trust layer 1.
"""

import os
import sqlite3
import time
from typing import List, Tuple

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

import sql_validator as sv
from nlq import config

ALLOWED_FUNCTIONS = {"abs", "avg", "coalesce", "count", "date", "datetime", "dense_rank", "ifnull", "instr", "julianday", "lag", "length",
                     "like", "lower", "max", "min", "nullif", "rank", "round", "row_number", "strftime", "substr", "substring", "sum",
                     "total", "trim", "upper"}
BANNED_TEXT = {"now", "localtime"}                 # relative dates must come from the data, not from today's clock
MAX_JOINS = 4
MAX_SQL_LENGTH = 4000
MAX_VALUE_BYTES = 1_000_000

UnsafeSQL, QueryTimeout = sv.UnsafeSQL, sv.QueryTimeout
FORBIDDEN_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command, exp.Pragma, exp.Attach)


def check(sql: str) -> str:
    """Layer 1. Returns the query ready to run (with a LIMIT added if it had none), or raises UnsafeSQL with the reason."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise UnsafeSQL("empty query")
    if len(text) > MAX_SQL_LENGTH:
        raise UnsafeSQL("the query is too long")
    try:
        statements = sqlglot.parse(text, read="sqlite")
    except SqlglotError as error:
        raise UnsafeSQL(f"could not parse: {str(error)[:80]}") from None
    if len(statements) != 1 or statements[0] is None:
        raise UnsafeSQL("exactly one statement is required")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise UnsafeSQL(f"only SELECT is allowed (got {type(tree).__name__.upper()})")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise UnsafeSQL(f"{type(node).__name__.upper()} is not allowed")
        if node.comments:
            raise UnsafeSQL("comments are not allowed")
    if any(with_clause.args.get("recursive") for with_clause in tree.find_all(exp.With)):
        raise UnsafeSQL("recursive queries are not allowed")

    # tables: only the shop tables, or a name this query itself defines with WITH
    own_names = {cte.alias.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if table.args.get("db") or table.args.get("catalog"):
            raise UnsafeSQL("database prefixes are not allowed")
        if table.name.lower() not in sv.ALLOWED_TABLES | own_names:
            raise UnsafeSQL(f"table '{table.name}' is not allowed")

    # columns: a shop column, or a name this query itself defines
    defined = {alias.alias.lower() for alias in tree.find_all(exp.Alias)}
    for table_alias in tree.find_all(exp.TableAlias):
        defined |= {column.name.lower() for column in table_alias.columns}
    known = set().union(*sv.ALLOWED_COLUMNS.values()) | defined
    for column in tree.find_all(exp.Column):
        if not isinstance(column.this, exp.Star) and column.name.lower() not in known:
            raise UnsafeSQL(f"column '{column.name}' is not allowed")
    if any(not isinstance(star.parent, exp.Count) for star in tree.find_all(exp.Star)):
        raise UnsafeSQL("'SELECT *' is not allowed; name the columns")

    joins = list(tree.find_all(exp.Join))
    if len(joins) > MAX_JOINS:
        raise UnsafeSQL(f"at most {MAX_JOINS} joins are allowed")
    if any(not (join.args.get("on") or join.args.get("using")) for join in joins):
        raise UnsafeSQL("every JOIN needs an ON condition")
    for literal in tree.find_all(exp.Literal):
        if literal.is_string and literal.name.strip().lower() in BANNED_TEXT:
            raise UnsafeSQL("today's clock must not be used; dates come from the data")
    if any(isinstance(node, (exp.CurrentDate, exp.CurrentTime, exp.CurrentTimestamp)) for node in tree.walk()):
        raise UnsafeSQL("today's clock must not be used; dates come from the data")

    return text if tree.args.get("limit") else f"{text}\nLIMIT {config.MAX_ROWS}"


def _authorizer(action, arg1, arg2, db_name, trigger):
    """Layer 3. Function calls use the wider list above; every other decision is the frozen, tested authorizer's."""
    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK if (arg2 or "").lower() in ALLOWED_FUNCTIONS else sqlite3.SQLITE_DENY
    return sv._authorizer(action, arg1, arg2, db_name, trigger)


def run(sql: str, db_path: str, timeout: float = config.QUERY_TIMEOUT_SECONDS, checked: bool = True) -> Tuple[str, List[str], List[tuple]]:
    """Checks and runs the query. Returns (the SQL that ran, column names, rows). `checked=False` is only for tests of layers 2 to 4."""
    ready = check(sql) if checked else sql
    connection = sqlite3.connect(f"file:{os.path.abspath(db_path)}?mode=ro", uri=True)
    try:
        connection.execute("PRAGMA query_only = ON")
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
        connection.set_authorizer(_authorizer)
        started = time.monotonic()
        connection.set_progress_handler(lambda: 1 if time.monotonic() - started > timeout else 0, 10000)
        cursor = connection.execute(ready)
        rows = cursor.fetchmany(config.MAX_ROWS)
        columns = [item[0] for item in cursor.description or []]
    except sqlite3.OperationalError as error:
        if "interrupted" in str(error).lower():
            raise QueryTimeout(f"query stopped after {timeout:.0f} s") from None
        raise UnsafeSQL(f"database refused the query: {error}") from None
    except (sqlite3.Error, sqlite3.Warning) as error:
        raise UnsafeSQL(f"database refused the query: {error}") from None
    finally:
        connection.close()
    return ready, columns, rows
