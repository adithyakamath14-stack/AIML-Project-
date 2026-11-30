"""
audit_benchmark.py
------------------
Automatic consistency checks of the benchmark: does each correct query match the meaning written beside it?

  dates    the date range in the words equals the dates in the SQL (read by the earlier project's date parser)
  measure  units, money, invoices, customers and returns words match what the SQL adds up or counts
  count    "the five", "top 3", "the product" match the LIMIT
  names    countries and product names in the words appear in the SQL
  columns  the listed schema-linking columns equal the columns the SQL really reads

These checks are rules, written by the same AI that drafted the questions. They catch slips; they do not replace a person.

    python src/nlq/audit_benchmark.py
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sqlglot  # noqa: E402
from sqlglot import exp  # noqa: E402
from sqlglot.optimizer.scope import traverse_scope  # noqa: E402

import sql_validator as sv  # noqa: E402
from nlq import benchmark as bm  # noqa: E402
from nlq import uncertainty  # noqa: E402
from period_parser import parse_period  # noqa: E402

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
COUNTRIES = ("United Kingdom", "Netherlands", "France", "Germany", "EIRE", "Spain")
NUMBERS = {"one": 1, "three": 3, "five": 5, "ten": 10}


def sql_columns(sql: str) -> set:
    """The columns a query reads, written like the benchmark writes them."""
    found = set()
    for scope in traverse_scope(sqlglot.parse_one(sql, read="sqlite")):
        tables = {name.lower(): source.name.lower() for name, source in scope.sources.items() if isinstance(source, exp.Table)}
        own = [c for c in scope.expression.find_all(exp.Column) if c.find_ancestor(exp.Select) is scope.expression]    # includes HAVING
        for column in own:
            name = column.name.lower()
            table = tables.get(column.table.lower()) if column.table else next((t for t in tables.values() if name in sv.ALLOWED_COLUMNS[t]), None)
            if table and name in sv.ALLOWED_COLUMNS[table]:
                found.add(f"{table}.{name}")
    return {c for c in (uncertainty.canonical(name) for name in found) if c}


def check_dates(words: str, sql: str):
    period = parse_period(words)
    used = sorted(set(re.findall(r"'(\d{4}-\d{2}-\d{2})'", sql)))
    if period.status != "found":
        return None
    return used == sorted(set(period.period.split("|")))


def check_measure(words: str, sql: str) -> list:
    text, query = words.lower(), sql.lower()
    problems = []
    rules = ((r"\brevenue\b|\bmoney\b|\bspent\b|\bvalue\b|rupaye|paise", ("revenue", "unit_price"), "money"),
             (r"\bunits\b|\bquantity\b|\bpiece", ("quantity",), "units"),
             (r"\binvoices?\b|\borders?\b|\bbill", ("distinct invoice", "distinct s.invoice", "distinct r.invoice"), "invoices"),
             (r"different customers|alag grahak", ("distinct customer_id",), "different customers"),
             (r"\bunit price\b", ("max(unit_price)",), "unit price"),
             (r"\bdifferent days\b", ("distinct date(",), "different days"))
    for pattern, needles, label in rules:
        if re.search(pattern, text) and not any(needle in query for needle in needles):
            problems.append(f"the words mention {label}, the SQL does not use it")
    about_returns = bool(re.search(r"\breturn|came back|wapas", text))
    if about_returns != bool(re.search(r"\b(?:from|join)\s+returns\b", query)):
        problems.append("returns in the words and in the SQL do not match")
    return problems


def check_count(words: str, sql: str):
    text = words.lower()
    limit = re.search(r"limit\s+(\d+)\s*$", sql.strip(), re.I)
    stated = re.search(r"\b(?:the|top|which)\s+(\d{1,2}|one|three|five|ten)\b(?!\s+(?:january|february|march|april|may|june|july|august|september|october|november|december))", text)
    if stated:
        wanted = NUMBERS.get(stated.group(1)) or int(stated.group(1))
        return bool(limit) and int(limit.group(1)) == wanted
    if re.match(r"(?:the|which) (?:only )?(?:product|customer|country|day|month)\b", text) and not text.startswith("the number"):
        return bool(limit) and int(limit.group(1)) == 1
    return None


def check_names(words: str, sql: str) -> list:
    problems = []
    for country in COUNTRIES:
        if re.search(rf"\b{country}\b", words, re.I) and f"'{country}'" not in sql:
            problems.append(f"{country} is in the words but not in the SQL")
    outside = bool(re.search(r"outside|other than|excluding", words, re.I))
    if outside != ("<>" in sql):
        problems.append("'outside / other than' does not match the SQL")
    for product in re.findall(r"\b[A-Z][A-Z0-9'\-]{2,}(?:\s+[A-Z0-9][A-Z0-9'\-]*)+\b", words):
        if product.replace("'", "''") not in sql:
            problems.append(f"product {product} is not in the SQL")
    return problems


def audit(items: list) -> dict:
    problems, unchecked_dates, checked = [], [], 0
    for item in items:
        for one in item["interpretations"]:
            checked += 1
            words = item["question"] if item["category"] == "clear" else one["meaning"]
            label = f"{item['id']} ({one['key']})"
            dates = check_dates(words, one["sql"])
            if dates is None:                                    # some meanings leave the date to the question
                dates = check_dates(item["question"], one["sql"])
            if dates is None:
                unchecked_dates.append(label)
            elif not dates:
                problems.append(f"{label}: the dates in the words and in the SQL differ")
            if check_count(words, one["sql"]) is False:
                problems.append(f"{label}: the number of rows asked for differs from the LIMIT")
            problems += [f"{label}: {text}" for text in check_measure(words, one["sql"]) + check_names(words, one["sql"])]
            read, listed = sql_columns(one["sql"]), {c for c in (uncertainty.canonical(n) for n in one["columns"]) if c}
            if read != listed:
                problems.append(f"{label}: listed columns {sorted(listed)} but the SQL reads {sorted(read)}")
    return {"queries": checked, "problems": problems, "dates_not_checked": unchecked_dates}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    result = audit(bm.load())
    print(f"Checked {result['queries']} correct queries.")
    print(f"Dates the parser could not read (not checked): {result['dates_not_checked'] or 'none'}")
    print(f"Possible problems: {len(result['problems'])}")
    for line in result["problems"]:
        print("  -", line)


if __name__ == "__main__":
    main()
