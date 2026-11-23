"""
query_templates.py
------------------
The seven query types as parameterised SQL (New Day 20). This file is the ONLY place that produces SQL.

How user text stays out of the SQL
  - Slots are checked first (`clean_*` functions below): dates must parse as dates, the product must look like a stock code, the
    count must be a whole number (capped at 20), granularity and metric must be one of a few words.
  - Dates, product codes and every other VALUE are bound with "?" placeholders. They are never pasted into the SQL text.
  - The few things that change the SHAPE of a query (metric: units or revenue; granularity: day, week or month; the LIMIT number)
    pick one of several fixed SQL strings written in this file, or a whole number produced by int(); they never contain user text.
  - Every statement is then passed through src/sql_validator.py (allowlists, SELECT only, LIMIT) and run on a read-only
    connection with a time limit.

Defaults (docs/query_types.md section 3): period = all data (slow_or_unsold_products: the last 90 days); top_n = 5 (never more than 20);
metric = units; granularity = day if the period is 31 days or shorter, else month. Every default that was used is listed in
`plan.defaults_used` so the answer can say so.

Stock codes that differ only by letter case (85123A and 85123a) are separate rows in the database. product_sales sums both
spellings; the "top" and "slow" lists group by the upper-cased code.
"""

import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sql_validator import execute_safely

REF = date(2011, 12, 9)                                    # "today": the last day of data
ALL_DATA = ("2009-12-01", "2011-12-10")
MAX_TOP_N, DEFAULT_TOP_N, MAX_LIST_ROWS = 20, 5, 1000
QUERY_TYPES = ["top_products", "total_revenue", "product_sales", "slow_or_unsold_products", "sales_by_period", "top_customers", "returns_summary"]
DATE_FILTER = "invoice_date >= ? AND invoice_date < ?"


class MissingSlot(Exception):
    """A slot the query type cannot do without (only `product` for product_sales). The pipeline asks the user instead of guessing."""

    def __init__(self, slot, reason):
        super().__init__(f"{slot}: {reason}")
        self.slot, self.reason = slot, reason


@dataclass
class Query:
    sql: str
    params: Tuple[Any, ...]


@dataclass
class QueryPlan:
    query_type: str
    queries: Dict[str, Query]
    start: str
    end: str                                               # exclusive
    period_label: str
    defaults_used: List[str] = field(default_factory=list)
    top_n: Optional[int] = None
    metric: Optional[str] = None
    granularity: Optional[str] = None
    product_code: Optional[str] = None


# ------------------------------------------------------------------ checking slots
def clean_period(period: Optional[str], default: Tuple[str, str]) -> Tuple[str, str, bool]:
    """Returns (start, end_exclusive, used_default). Raises ValueError for anything that is not two ISO dates with start < end."""
    if period in (None, ""):
        return default[0], default[1], True
    parts = str(period).split("|")
    if len(parts) != 2:
        raise ValueError("period must look like 2011-11-01|2011-12-01")
    try:
        start, end = date.fromisoformat(parts[0]), date.fromisoformat(parts[1])
    except ValueError:
        raise ValueError("period must contain two real ISO dates") from None
    if not start < end:
        raise ValueError("the period must end after it starts")
    return start.isoformat(), end.isoformat(), False


def clean_product(product: Optional[str]) -> str:
    if product is None or not re.fullmatch(r"[A-Za-z0-9]{1,12}", str(product)):
        raise MissingSlot("product", "no valid stock code was given")
    return str(product)


def clean_top_n(top_n: Any) -> Tuple[int, bool]:
    """Returns (n, used_default). A real number is capped to 1..20; anything else raises ValueError."""
    if top_n in (None, ""):
        return DEFAULT_TOP_N, True
    if isinstance(top_n, bool) or not re.fullmatch(r"\d{1,12}", str(top_n)):
        raise ValueError("top_n must be a whole number")
    return max(1, min(int(top_n), MAX_TOP_N)), False


def clean_choice(value: Optional[str], allowed: Tuple[str, ...], default: str, name: str) -> Tuple[str, bool]:
    if value in (None, ""):
        return default, True
    if value not in allowed:
        raise ValueError(f"{name} must be one of {allowed}")
    return value, False


def describe_period(start: str, end: str) -> str:
    """A readable label: 'November 2011', '2011', or '1 Nov 2011 to 30 Nov 2011'."""
    s, e = date.fromisoformat(start), date.fromisoformat(end) - timedelta(days=1)
    if s.day == 1 and e == date(s.year, s.month, monthrange(s.year, s.month)[1]):
        return f"{s.strftime('%B')} {s.year}"
    if (s.month, s.day, e.month, e.day) == (1, 1, 12, 31) and s.year == e.year:
        return str(s.year)
    if s == e:
        return f"{s.day} {s.strftime('%b')} {s.year}"
    return f"{s.day} {s.strftime('%b')} {s.year} to {e.day} {e.strftime('%b')} {e.year}"


# ------------------------------------------------------------------ the SQL (fixed strings)
TOP_PRODUCTS = ("SELECT UPPER(s.stock_code) AS stock_code, MIN(p.description) AS description, SUM(s.quantity) AS units, "
                "ROUND(SUM(s.quantity * s.unit_price), 2) AS revenue "
                "FROM sales s JOIN products p ON p.stock_code = s.stock_code "
                "WHERE s.invoice_date >= ? AND s.invoice_date < ? GROUP BY UPPER(s.stock_code) ORDER BY {order} DESC, stock_code LIMIT {n}")
TOTAL_REVENUE = ("SELECT COALESCE(ROUND(SUM(revenue), 2), 0) AS revenue, COALESCE(SUM(quantity), 0) AS units, COUNT(DISTINCT invoice) AS invoices "
                 f"FROM sales_revenue WHERE {DATE_FILTER} LIMIT 1")
PRODUCT_INFO = "SELECT stock_code, description FROM products WHERE stock_code IN (?, ?) ORDER BY stock_code LIMIT 2"
PRODUCT_SALES = ("SELECT COALESCE(SUM(quantity), 0) AS units, COALESCE(ROUND(SUM(quantity * unit_price), 2), 0) AS revenue, "
                 f"COUNT(DISTINCT invoice) AS invoices FROM sales WHERE stock_code IN (?, ?) AND {DATE_FILTER} LIMIT 1")
UNSOLD_COUNT = ("SELECT COUNT(*) AS unsold_products FROM products p "
                "WHERE NOT EXISTS (SELECT 1 FROM products t WHERE t.stock_code = UPPER(p.stock_code) AND t.stock_code <> p.stock_code) "
                "AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.stock_code IN (p.stock_code, UPPER(p.stock_code), LOWER(p.stock_code)) "
                "AND s.invoice_date >= ? AND s.invoice_date < ?) LIMIT 1")
SLOWEST = ("SELECT UPPER(s.stock_code) AS stock_code, MIN(p.description) AS description, SUM(s.quantity) AS units "
           "FROM sales s JOIN products p ON p.stock_code = s.stock_code WHERE s.invoice_date >= ? AND s.invoice_date < ? "
           "GROUP BY UPPER(s.stock_code) ORDER BY units ASC, stock_code LIMIT {n}")
BY_PERIOD_UNIT = {"day": "substr(invoice_date, 1, 10)", "month": "substr(invoice_date, 1, 7)",
                  "week": "date(invoice_date, 'weekday 0', '-6 days')"}            # week = starting Monday
BY_PERIOD = ("SELECT {unit} AS period_start, ROUND(SUM(revenue), 2) AS revenue, SUM(quantity) AS units FROM sales_revenue "
             f"WHERE {DATE_FILTER} GROUP BY period_start ORDER BY period_start LIMIT {MAX_LIST_ROWS}")
TOP_CUSTOMERS = ("SELECT customer_id, ROUND(SUM(revenue), 2) AS revenue, SUM(quantity) AS units, COUNT(DISTINCT invoice) AS invoices "
                 f"FROM sales_revenue WHERE customer_id IS NOT NULL AND {DATE_FILTER} GROUP BY customer_id ORDER BY revenue DESC, customer_id LIMIT {{n}}")
RETURNS = ("SELECT COUNT(*) AS return_lines, COALESCE(SUM(quantity), 0) AS units, COALESCE(ROUND(SUM(quantity * unit_price), 2), 0) AS value, "
           f"COUNT(DISTINCT invoice) AS invoices FROM returns WHERE {DATE_FILTER} LIMIT 1")


def build_plan(query_type: str, period: Optional[str] = None, product: Optional[str] = None, top_n: Any = None,
               metric: Optional[str] = None, granularity: Optional[str] = None) -> QueryPlan:
    """Check the slots, apply defaults, and return the SQL for this query type. Raises ValueError (bad slot), MissingSlot or KeyError (unknown type)."""
    if query_type not in QUERY_TYPES:
        raise KeyError(f"unknown query type: {query_type!r}")
    default_period = ("2011-09-11", "2011-12-10") if query_type == "slow_or_unsold_products" else ALL_DATA
    start, end, period_default = clean_period(period, default_period)
    when = (start, end)
    plan = QueryPlan(query_type, {}, start, end, describe_period(start, end))
    if period_default:
        plan.defaults_used.append("period: the last 90 days" if query_type == "slow_or_unsold_products" else "period: all data")

    if query_type == "top_products":
        plan.top_n, n_default = clean_top_n(top_n)
        plan.metric, m_default = clean_choice(metric, ("units", "revenue"), "units", "metric")
        plan.queries["top"] = Query(TOP_PRODUCTS.format(order=plan.metric, n=plan.top_n), when)
        plan.defaults_used += (["top_n: 5"] if n_default else []) + (["metric: units"] if m_default else [])
    elif query_type == "total_revenue":
        plan.queries["total"] = Query(TOTAL_REVENUE, when)
    elif query_type == "product_sales":
        code = clean_product(product)
        plan.product_code = code.upper()
        both = (code.upper(), code.lower())
        plan.queries["info"] = Query(PRODUCT_INFO, both)
        plan.queries["sales"] = Query(PRODUCT_SALES, both + when)
    elif query_type == "slow_or_unsold_products":
        plan.top_n, n_default = clean_top_n(top_n)
        plan.queries["unsold_count"] = Query(UNSOLD_COUNT, when)
        plan.queries["slowest"] = Query(SLOWEST.format(n=plan.top_n), when)
        plan.defaults_used += ["top_n: 5"] if n_default else []
    elif query_type == "sales_by_period":
        length = (date.fromisoformat(end) - date.fromisoformat(start)).days
        plan.granularity, g_default = clean_choice(granularity, ("day", "week", "month"), "day" if length <= 31 else "month", "granularity")
        plan.queries["series"] = Query(BY_PERIOD.format(unit=BY_PERIOD_UNIT[plan.granularity]), when)
        plan.defaults_used += [f"granularity: {plan.granularity}"] if g_default else []
    elif query_type == "top_customers":
        plan.top_n, n_default = clean_top_n(top_n)
        plan.queries["top"] = Query(TOP_CUSTOMERS.format(n=plan.top_n), when)
        plan.defaults_used += ["top_n: 5"] if n_default else []
    else:                                                                       # returns_summary
        plan.queries["returns"] = Query(RETURNS, when)
    return plan


def run_plan(plan: QueryPlan, **kwargs) -> Dict[str, Dict[str, Any]]:
    """Run every statement of the plan through the validator and the read-only connection."""
    results = {}
    for name, query in plan.queries.items():
        columns, rows = execute_safely(query.sql, query.params, **kwargs)
        results[name] = {"columns": columns, "rows": rows}
    return results


def run_query_type(query_type: str, slots: Any = None, **kwargs) -> Tuple[QueryPlan, Dict[str, Dict[str, Any]]]:
    """Convenience for the pipeline: `slots` is a src/slots.py Slots object, or a dict with the same names."""
    get = (lambda k: slots.get(k)) if isinstance(slots, dict) else (lambda k: getattr(slots, k, None))
    if query_type == "product_sales" and not get("product"):
        status = get("product_status")
        raise MissingSlot("product", "several products match" if status == "ambiguous" else "no product was found in the question")
    # a metric or granularity the question did not state is passed as None, so the plan applies (and reports) the default; the values are the same
    metric = get("metric") if get("metric_stated") is not False else None
    granularity = get("granularity") if get("granularity_stated") is not False else None
    plan = build_plan(query_type, get("period"), get("product"), get("top_n"), metric, granularity)
    return plan, run_plan(plan, **kwargs)
