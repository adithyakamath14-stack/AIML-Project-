"""
answers.py  (New Day 22)
------------------------
Turns the raw result of src/pipeline.py into a plain-language answer. Templates and rules only: no model, no generated text, so nothing here can
make up a number. Every number in an answer is copied from the database rows (formatted), and every assumption the system made is written next to it.

    from pipeline import Pipeline
    from answers import make_answer
    answer = make_answer(Pipeline().run("What are my top 5 selling products last month?"))
    print(answer.text())

What an Answer holds (so the frontend of Day 23 can lay it out)
  kind        "answer" (a database result), "ask" (the system needs something from the user), "refuse" (the data cannot answer this),
              "general" (a canned reply to a question that is not about the data), "error"
  headline    the one sentence that answers (or asks)
  table       columns and rows, already formatted
  used        what the system used or assumed: the period, the ranking, the count, every default
  notes       things the reader should know (a cap, a partly missing period, how a product name was understood)
  suggestions example questions the system can answer (for the messages that turn a question down)
  debug       route, risk and query type, for the team (not for the shopkeeper): shown by the command line with --trace and by the UI in an expander

Rules for what an answer must always do (Day 21 review, section 7)
  1. Show the resolved period, and say when it was a default.
  2. Show the metric, the count and the granularity, and say when they were defaults; say when the count was capped.
  3. Say when part of the period is outside the data, and say "no sales were recorded" for an empty period rather than showing nothing.
  4. A question turned down because the data cannot answer it says WHY (the reason text comes from src/synonyms.json, written on Day 4).
  5. Answers are in English, whatever the language of the question. (A limitation, stated in the report.)

Which reason a CLARIFY question gets is decided by rules (the unsupported-topic dictionary of the grounding score, the period parser, the ambiguity cues),
not learned. It is checked against the development labels in src/evaluate_answers.py (docs/results_answers.md).
"""

import json
import os
import re
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(__file__))

DATA_START, DATA_END = date(2009, 12, 1), date(2011, 12, 9)                   # first and last day with sales
DATA_RANGE = "1 Dec 2009 to 9 Dec 2011"
TOP_N_LIMIT = 20

EXAMPLES = ["What are my top 5 selling products last month?", "What was the total sales amount in November 2011?",
            "How many WHITE HANGING HEART T-LIGHT HOLDER did I sell in October?", "Which items are not selling?",
            "Show monthly sales for 2011.", "Who are my top 3 customers this year?", "How many items were returned last month?"]

# reasons why the data cannot answer a question, from the unsupported-topic dictionary written on Day 4
with open(os.path.join(os.path.dirname(__file__), "synonyms.json"), encoding="utf-8") as _handle:
    REASONS = {topic: entry["reason"] for topic, entry in json.load(_handle)["unsupported_concepts"].items()}


# ------------------------------------------------------------------ the data class
@dataclass
class Answer:
    kind: str
    headline: str
    columns: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)
    used: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    reason: str = ""                                           # a short key: the unsupported topic, "vague", "no_product", ...
    debug: List[str] = field(default_factory=list)

    def text(self, max_rows: int = 12, with_debug: bool = False) -> str:
        lines = [self.headline]
        if self.rows:
            widths = [max(len(str(c)) for c in [col] + [r[i] for r in self.rows[:max_rows]]) for i, col in enumerate(self.columns)]
            lines += ["", "  " + "  ".join(str(c).ljust(w) for c, w in zip(self.columns, widths)).rstrip()]
            for row in self.rows[:max_rows]:
                lines.append("  " + "  ".join(str(c).ljust(w) for c, w in zip(row, widths)).rstrip())
            if len(self.rows) > max_rows:
                lines.append(f"  ... and {len(self.rows) - max_rows} more rows")
        if self.suggestions:
            lines += ["", "You can ask, for example:"] + [f"  - {s}" for s in self.suggestions]
        if self.used:
            lines += ["", "What I used:"] + [f"  - {u}" for u in self.used]
        if self.notes:
            lines += ["", "Please note:"] + [f"  - {n}" for n in self.notes]
        if with_debug and self.debug:
            lines += ["", "For the team:"] + [f"  - {d}" for d in self.debug]
        return "\n".join(lines)


# ------------------------------------------------------------------ formatting (numbers are copied from the rows, only formatted)
_CURRENCY = ContextVar("answer_currency", default="£")                        # the research dataset is in pounds


@contextmanager
def currency(symbol: str):
    """Inside this block money is shown with `symbol` (the owner app: the currency of that owner's file)."""
    token = _CURRENCY.set(symbol)
    try:
        yield
    finally:
        _CURRENCY.reset(token)


def money(value) -> str:
    return f"{_CURRENCY.get()}{float(value):,.2f}"


def count(value) -> str:
    return f"{int(value):,}"


def plural(n, one, many=None) -> str:
    return one if int(n) == 1 else (many or one + "s")


def when(label: str) -> str:
    """'in November 2011' but 'from 1 Oct 2011 to 15 Oct 2011'."""
    return f"from {label}" if " to " in label else f"in {label}"


def month_label(iso_month: str) -> str:
    year, month = iso_month.split("-")
    return date(int(year), int(month), 1).strftime("%b %Y")


# ------------------------------------------------------------------ what was used, and what was assumed
DEFAULT_TEXT = {
    "period: all data": f"You did not give a period, so I used all the data ({DATA_RANGE}).",
    "period: the last 90 days": "You did not give a period, so I used the last 90 days (11 Sep 2011 to 9 Dec 2011).",
    "top_n: 5": "You did not say how many, so I showed 5.",
    "metric: units": "You did not say units or money, so I ranked by units sold.",
}
RELATIVE_WORDS = re.compile(r"\b(today|yesterday|this|last|past|previous|current|ago|so far|pichle|pichla|pichli|hindina|kaleda|ee|is|aaj|ninne|indu)\b", re.I)


def _used_and_notes(r) -> Tuple[List[str], List[str]]:
    plan, slots = r.plan, r.slots
    used, notes = [f"Period: {plan.period_label}"], []
    for default in plan.defaults_used:
        if default.startswith("granularity: "):
            unit = default.split(": ")[1]
            used.append(f"You did not say day, week or month, so I showed it by {unit} (by day when the period is a month or shorter, otherwise by month).")
        else:
            used.append(DEFAULT_TEXT.get(default, default))
    evidence = (slots.period_result.evidence or "") if slots and slots.period_result else ""
    if evidence and RELATIVE_WORDS.search(evidence):
        used.append(f"\"{evidence}\" is counted back from 9 Dec 2011, the last day in the data.")
    first, last = date.fromisoformat(plan.start), date.fromisoformat(plan.end) - timedelta(days=1)             # the period's end is exclusive
    if last < DATA_START or first > DATA_END:
        notes.append(f"This period is outside the data, which covers {DATA_RANGE}.")
    elif first < DATA_START or last > DATA_END:
        notes.append(f"Part of this period is outside the data, which covers {DATA_RANGE}.")
    requested = getattr(slots, "top_n_requested", None) if slots else None
    if requested and plan.top_n is not None and requested > plan.top_n:
        notes.append(f"You asked for {requested}; I show at most {TOP_N_LIMIT}.")
    return used, notes


# ------------------------------------------------------------------ one builder per query type
def _top_products(r):
    p, rows = r.plan, r.results["top"]["rows"]
    unit = "units sold" if p.metric == "units" else "revenue"
    if not rows:
        return f"No sales were recorded {when(p.period_label)}.", [], [], []
    headline = f"Your top {len(rows)} {plural(len(rows), 'product')} by {unit} {when(p.period_label)}:"
    table = [[str(i), code, description, count(units), money(revenue)] for i, (code, description, units, revenue) in enumerate(rows, 1)]
    notes = [f"Only {len(rows)} products had sales in this period."] if len(rows) < p.top_n else []
    return headline, ["#", "Code", "Product", "Units", "Revenue"], table, notes


def _total_revenue(r):
    p = r.plan
    revenue, units, invoices = r.results["total"]["rows"][0]
    if int(invoices) == 0:
        return f"No sales were recorded {when(p.period_label)}.", [], [], []
    return (f"Total sales {when(p.period_label)}: {money(revenue)}, from {count(units)} {plural(units, 'unit')} on {count(invoices)} {plural(invoices, 'invoice')}.", [], [], [])


def _product_sales(r):
    p, s = r.plan, r.slots
    info = r.results["info"]["rows"]
    units, revenue, invoices = r.results["sales"]["rows"][0]
    name = info[0][1] if info else p.product_code
    label = f"{name} ({p.product_code})"
    notes = []
    if len(info) == 2:
        notes.append(f"The code exists in two spellings ({info[0][0]} and {info[1][0]}); both are included.")
    match = s.product_match if s else None
    if match and match.via == "fuzzy":
        notes.append(f"I understood the product as {name}, from your words \"{match.window}\". If that is not the one you meant, give the stock code.")
        if match.n_same_description > 1:
            notes.append(f"Several stock codes share this name; I used the one with the most sales ({p.product_code}).")
    if int(units) == 0:
        return f"No sales of {label} were recorded {when(p.period_label)}.", [], [], notes
    return f"{label} sold {count(units)} {plural(units, 'unit')} for {money(revenue)} on {count(invoices)} {plural(invoices, 'invoice')} {when(p.period_label)}.", [], [], notes


def _slow_or_unsold(r):
    p = r.plan
    n = int(r.results["unsold_count"]["rows"][0][0])
    rows = r.results["slowest"]["rows"]
    headline = (f"{count(n)} {plural(n, 'product')} had no sales {when(p.period_label)}." if n else f"Every product in the catalogue sold at least once {when(p.period_label)}.")
    notes = ["Products with no sales are counted, not listed: there are too many to be useful."] if n > 5 else []
    if not rows:
        return headline, [], [], notes
    headline += f" The {len(rows)} slowest {plural(len(rows), 'seller')} among the products that did sell:"
    table = [[str(i), code, description, count(units)] for i, (code, description, units) in enumerate(rows, 1)]
    return headline, ["#", "Code", "Product", "Units"], table, notes


def _sales_by_period(r):
    p, rows = r.plan, r.results["series"]["rows"]
    if not rows:
        return f"No sales were recorded {when(p.period_label)}.", [], [], []
    label = {"month": month_label, "day": lambda x: x, "week": lambda x: f"week of {x}"}[p.granularity]
    total, units = sum(float(x[1]) for x in rows), sum(int(x[2]) for x in rows)
    by = {"day": "day", "week": "week", "month": "month"}[p.granularity]
    headline = f"Sales by {by} {when(p.period_label)}: {money(total)} in total ({count(units)} {plural(units, 'unit')}) over {len(rows)} {plural(len(rows), by)} with sales."
    notes = ["Days or months with no sales are not listed."]
    if len(rows) > 1:
        high, low = max(rows, key=lambda x: float(x[1])), min(rows, key=lambda x: float(x[1]))
        notes.append(f"Highest: {label(high[0])} ({money(high[1])}). Lowest: {label(low[0])} ({money(low[1])}).")
    if len(rows) >= 1000:
        notes.append("Only the first 1000 rows are shown.")
    return headline, [by.capitalize(), "Revenue", "Units"], [[label(a), money(b), count(c)] for a, b, c in rows], notes


def _top_customers(r):
    p, rows = r.plan, r.results["top"]["rows"]
    if not rows:
        return f"No sales to identified customers were recorded {when(p.period_label)}.", [], [], []
    headline = f"Your top {len(rows)} {plural(len(rows), 'customer')} by money spent {when(p.period_label)}:"
    notes = ["Customers are anonymous ID numbers; sales without a customer ID (about 23% of sales lines) are left out."]
    if len(rows) < p.top_n:
        notes.append(f"Only {len(rows)} customers had sales in this period.")
    return headline, ["#", "Customer ID", "Spent", "Units", "Invoices"], [[str(i), str(c), money(m), count(u), count(v)] for i, (c, m, u, v) in enumerate(rows, 1)], notes


def _returns(r):
    p = r.plan
    lines, units, value, invoices = r.results["returns"]["rows"][0]
    if int(lines) == 0:
        return f"No returns were recorded {when(p.period_label)}.", [], [], []
    return (f"Returns {when(p.period_label)}: {count(lines)} return {plural(lines, 'line')}, {count(units)} {plural(units, 'unit')} worth {money(value)}, on {count(invoices)} {plural(invoices, 'invoice')}.",
            [], [], [])


BUILDERS = {"top_products": _top_products, "total_revenue": _total_revenue, "product_sales": _product_sales, "slow_or_unsold_products": _slow_or_unsold,
            "sales_by_period": _sales_by_period, "top_customers": _top_customers, "returns_summary": _returns}


# ------------------------------------------------------------------ questions that are turned down or sent back
CUSTOMER_WORD = re.compile(r"\b(customers?|grahak\w*|buyers?|clients?|gaahaka\w*)\b", re.I)


def clarify_reason(question: str) -> Tuple[str, str]:
    """Why the router said CLARIFY, by rules: (key, sentence). Keys: a topic of the unsupported dictionary (stock_level, profit, data_modification ...),
    'time' (a time expression we cannot read), 'vague', or 'unknown' (nothing specific found: an item that is not in the catalogue, or something no template computes)."""
    from ambiguity_cues import ambiguity_features
    from period_parser import parse_period
    from schema_grounding import analyse

    concepts = []
    has_customer_word = bool(CUSTOMER_WORD.search(question))
    for _, concept in analyse(question)["unsupported_strong"]:
        if concept == "customer_details" and not has_customer_word:
            continue                       # "mobile phones" / "iPhone case" are products, not customer contact details (post hoc, Day 22; see docs/results_answers.md)
        if concept not in concepts:
            concepts.append(concept)
    if "data_modification" in concepts:
        return "data_modification", "I can only read your sales data. I cannot change, add or delete anything."
    topics = [c for c in concepts if c in REASONS]
    if topics:
        return topics[0], f"I cannot answer that from this data. {REASONS[topics[0]]}"
    period = parse_period(question)
    if "unparsed_time" in concepts or period.status == "unsupported":
        what = f" (\"{period.evidence}\")" if period.evidence else ""
        return "time", (f"I could not turn the time part of your question{what} into dates. I can read a month (\"November 2011\"), a year, a single date, "
                        "a range (\"1 to 15 October 2011\"), \"yesterday\", \"last week / month / year\" and \"last 30 days\".")
    a = ambiguity_features(question)
    if a["ambig_n_vague"] or a["ambig_tell_me_about"] or a["ambig_very_short"] or a["ambig_n_unresolved_ref"] or a["ambig_vague_time"]:
        return "vague", "I am not sure what you want to know. Which numbers do you want, and for which period?"
    return "unknown", ("I could not match that to something I can look up. Either the item is not in the catalogue (it holds gift and homeware items, not groceries), "
                       "or it asks for something I cannot calculate yet, such as the number of orders or an average order value.")


GREETING = re.compile(r"^\s*(hi+|hello|helo|hey|hola|namaste|namaskara|namaskar|shubhodaya|suprabhata?|good\s+(morning|afternoon|evening|night))\b|\b(goodbye|bye|see you)\b|\bhow are you\b|\bhow is your day\b", re.I)
THANKS = re.compile(r"\b(thanks?|thank you|thx|dhanyavaad\w*|dhanyavada\w*|shukriya|appreciated)\b", re.I)
HELP = re.compile(r"\b(what can you do|what do you do|who are you|how do i use|how does this work|how to use|your limits|can you help|what kind of questions|how can you help|"
                  r"what can'?t you|what can you not|madad kar sakte|kya kar sakte|kya kya pooch|enu maadabahudu|enu kelabahudu|neenu enu)\b|^\s*help\s*$", re.I)


def general_kind(question: str) -> str:
    """greeting, thanks, help or other (a definition, advice, trivia). By rules."""
    if THANKS.search(question):
        return "thanks"
    if HELP.search(question):
        return "help"
    if GREETING.search(question):
        return "greeting"
    return "other"


GENERAL_TEXT = {
    "greeting": "Hello! I am your shop's sales assistant. I answer questions about your sales and returns.",
    "thanks": "You are welcome! Ask me anything else about your sales.",
    "help": ("I answer questions about your shop's sales and returns data (1 Dec 2009 to 9 Dec 2011): best sellers, total sales, one product, products that are not selling, "
             "sales over time, top customers and returns. I cannot tell you stock levels, profit, supplier or cost details, and I cannot change any data."),
    "other": ("That is a general question, and I am not a general-knowledge assistant. I answer questions about your shop's sales and returns data, so I have not looked anything up."),
}


def make_answer(r) -> Answer:
    """r is a pipeline Result."""
    debug = [f"outcome: {r.outcome}"] + ([f"router: {r.route}"] if r.route else []) + ([f"risk {r.risk:.2f}, threshold {r.threshold:.2f} ({r.deferral})"] if r.risk is not None else []) \
            + ([f"query type: {r.query_type}"] if r.query_type else []) + ([r.reason] if r.reason else [])

    if r.outcome == "sql_answered":
        headline, columns, rows, notes = BUILDERS[r.plan.query_type](r)
        used, plan_notes = _used_and_notes(r)
        return Answer("answer", headline, columns, rows, used, notes + [n for n in plan_notes if n not in notes], debug=debug)

    if r.outcome == "general":
        kind = general_kind(r.question)
        return Answer("general", GENERAL_TEXT[kind], suggestions=EXAMPLES[:4] if kind != "thanks" else [], reason=kind, debug=debug)

    if r.outcome == "clarify":
        key, sentence = clarify_reason(r.question)
        kind = "refuse" if key in REASONS else "ask"
        return Answer(kind, sentence, suggestions=EXAMPLES[:4], reason=key, debug=debug)

    if r.outcome == "deferred":
        return Answer("ask", "I am not sure I understood that, so I have not looked anything up. Could you say it another way?", suggestions=EXAMPLES[:4], reason="deferred", debug=debug)

    if r.outcome == "needs_product":
        if r.candidates:
            return Answer("ask", "Your words match more than one product. Which one do you mean?", notes=[f"{code}: {description}" for code, description in r.candidates] +
                          ["Tell me the stock code, or more of the name."], reason="ambiguous_product", debug=debug)
        return Answer("ask", "Which product do you mean? I could not find a product name or code in your question.",
                      notes=["You can give the name (for example WHITE HANGING HEART T-LIGHT HOLDER) or the stock code (for example 85123A)."], reason="no_product", debug=debug)

    if r.outcome == "needs_period":
        evidence = (r.slots.period_result.evidence or "") if r.slots and r.slots.period_result else ""
        what = f" (\"{evidence}\")" if evidence else ""
        return Answer("ask", f"I could not turn the time part of your question{what} into dates, so I have not run anything.",
                      notes=["I can read a month (\"November 2011\"), a year, a single date, a range (\"1 to 15 October 2011\"), \"yesterday\", \"last week / month / year\" and \"last 30 days\"."],
                      reason="time", debug=debug)

    return Answer("error", "Sorry, I could not get that answer. Nothing was changed.", reason="error", debug=debug)
