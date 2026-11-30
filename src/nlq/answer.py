"""
answer.py
---------
Turns result rows into one plain sentence. This runs on this computer: result rows are never sent to the LLM.
"""

from typing import List

MONEY_WORDS = ("revenue", "amount", "value", "price", "money", "spend", "spent")


def format_value(column: str, value, currency: str) -> str:
    if value is None:
        return "none"
    name = column.lower()
    if isinstance(value, (int, float)):
        if any(word in name for word in MONEY_WORDS):
            return f"{currency}{value:,.2f}"
        if name.endswith(("_id", "year")) or name in ("id", "code", "customer"):
            return str(int(value))
        return f"{value:,.2f}" if isinstance(value, float) and not value.is_integer() else f"{int(value):,}"
    return str(value)


def sentence(columns: List[str], rows: List[tuple], currency: str) -> str:
    if not rows or all(value is None for value in rows[0]):
        return "I found no matching sales data for that question."
    pairs = ", ".join(f"{column.replace('_', ' ')}: {format_value(column, value, currency)}" for column, value in zip(columns, rows[0]))
    if len(rows) == 1:
        return f"Result - {pairs}."
    return f"{len(rows)} rows found. First row - {pairs}."
