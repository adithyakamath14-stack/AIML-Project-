"""
slots.py
--------
Slot filling for SQL questions: puts the period parser, the product matcher and three small extractors together.

    extract_slots("What are my top 5 selling products last month?")
    -> Slots(period="2011-11-01|2011-12-01", product=None, top_n=5, metric="units", granularity=None, ...)

Slots (docs/query_types.md section 3)
  period       "start|end" (start included, end excluded) or None (the caller applies the default)
  product      a stock_code or None
  top_n        a whole number, or None (the caller applies the default of 5; never more than 20)
  metric       "units" or "revenue" (only top_products uses it; default units)
  granularity  "day", "week" or "month" (only sales_by_period uses it). If the question does not say, the default is
               "day" when the period is 31 days or shorter and "month" otherwise (docs/query_types.md).

All rules, no learning. Words for the three languages (English, Hinglish, Kannada in Latin letters) were written from the
documented rules and the TRAIN split only.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Optional

from period_parser import NUMBER_WORDS, PeriodResult, clean, parse_period
from product_matcher import ProductMatch, ProductMatcher

MAX_TOP_N = 20

REVENUE_WORDS = [r"\brevenue\b", r"\bmoney\b", r"\bsales value\b", r"\bvalue\b", r"\bearn\w*", r"\bpaisa\b", r"\bpaise\b", r"\bhana\b",
                 r"\bhanada\b", r"\bhanavannu\b", r"\bbantu\b", r"\bpounds?\b", r"\bamount\b", r"\bbrought in\b", r"\bgrossed\b",
                 r"\bmade the most\b", r"\bhighest sales\b", r"\bkamai\b", r"\bkamaya\b", r"\bkamaaya\b"]
UNIT_WORDS = [r"\bunits?\b", r"\bquantity\b", r"\bpieces?\b", r"\bpcs\b", r"\bcount\b"]
GRANULARITY_WORDS = {
    "day": [r"\bdaily\b", r"\bday by day\b", r"\bday[- ]?wise\b", r"\bper day\b", r"\beach day\b", r"\bevery day\b", r"\bday[- ]to[- ]day\b",
            r"\broz\b", r"\brozana\b", r"\bdin ke hisaab\b", r"\bdina[- ]?dina\w*", r"\bprati dina\w*", r"\bdinada\b"],
    "week": [r"\bweekly\b", r"\bweek by week\b", r"\bweek[- ]?wise\b", r"\bper week\b", r"\beach week\b", r"\bevery week\b",
             r"\bhafte[- ]?wari\b", r"\bhar hafte\b", r"\bprati vaara\w*", r"\bvaaradha\b", r"\bvaarada\b"],
    "month": [r"\bmonthly\b", r"\bmonth by month\b", r"\bmonth[- ]?wise\b", r"\bper month\b", r"\beach month\b", r"\bevery month\b",
              r"\bhar mahine\b", r"\bmahine ke hisaab\b", r"\bmahine[- ]?wari\b", r"\bprati tingal\w*", r"\btingalina\b"],
}
TOP_N_ONE = [r"\b(?:single|one)\s+(?:best|top|biggest)\b", r"\bthe\s+(?:best|top|biggest|highest)\s+(?:seller|selling|customer|spender|product|item)\b",
             r"\b(?:biggest|top|best|highest)\s+(?:spender|customer|buyer)\b", r"\bbest[- ]?seller\b", r"\bwhich\s+(?:customer|product|item)\s+(?:spent|sold|sells|earned|made)\b",
             r"\bsabse\s+bada\s+grahak\b", r"\bsabse\s+bada\s+(?:khareedar|customer)\b"]


@dataclass
class Slots:
    period: Optional[str]
    period_status: str                    # found | none | unsupported
    product: Optional[str]
    product_status: str                   # found | none | ambiguous
    top_n: Optional[int]
    metric: str
    granularity: Optional[str]
    period_result: Optional[PeriodResult] = None
    product_match: Optional[ProductMatch] = None
    top_n_requested: Optional[int] = None       # what the question asked for, before the cap of MAX_TOP_N (None if no count was stated)
    metric_stated: bool = True                  # False: the question did not say units or money, so `metric` is the default
    granularity_stated: bool = True             # False: the question did not say day, week or month, so `granularity` is the default


def _blank(text, spans):
    """Replace the characters inside the given spans by spaces so later rules cannot read numbers from them."""
    chars = list(text)
    for start, end in spans:
        for i in range(start, min(end, len(chars))):
            chars[i] = " "
    return "".join(chars)


def extract_top_n_requested(text_without_other_slots: str) -> Optional[int]:
    """A count such as 'top 5', '3 grahak', 'mukhya 5 vastugalu', 'top five'. The caller has already blanked the period and the
    product, so years, '30 days' and numbers inside product names are gone. None if no count is stated."""
    numbers = []
    text_without_other_slots = re.sub(r"\b(?:more than|less than|fewer than|over|above|under|below|at least|at most|upto|up to)\s+\d{1,3}\b", " ",
                                      text_without_other_slots)                  # "more than 10 items" is a filter, not a count
    for m in re.finditer(r"\b(\d{1,3}|" + "|".join(NUMBER_WORDS) + r")\b", text_without_other_slots):
        token = m.group(1)
        value = int(token) if token.isdigit() else NUMBER_WORDS[token]
        if 1 <= value <= 999:                      # (Day 22: was 100; "top 500" was silently read as "no count stated")
            numbers.append(value)
    if numbers:
        return numbers[0]
    if any(re.search(pattern, text_without_other_slots) for pattern in TOP_N_ONE):
        return 1
    return None


def extract_top_n(text_without_other_slots: str) -> Optional[int]:
    """The count to use: what was asked, but never more than MAX_TOP_N. None if no count is stated."""
    requested = extract_top_n_requested(text_without_other_slots)
    return None if requested is None else min(requested, MAX_TOP_N)


def metric_stated(text: str) -> bool:
    return any(re.search(p, text) for p in UNIT_WORDS + REVENUE_WORDS)


def extract_metric(text: str) -> str:
    wants_units = any(re.search(p, text) for p in UNIT_WORDS)
    wants_money = any(re.search(p, text) for p in REVENUE_WORDS)
    return "revenue" if wants_money and not wants_units else "units"


def granularity_stated(text: str) -> bool:
    return any(re.search(p, text) for patterns in GRANULARITY_WORDS.values() for p in patterns)


def extract_granularity(text: str, period: Optional[str]) -> str:
    """The unit the question asks for; otherwise the documented default for the period length."""
    for unit, patterns in GRANULARITY_WORDS.items():
        if any(re.search(p, text) for p in patterns):
            return unit
    if period:
        start, end = (date.fromisoformat(x) for x in period.split("|"))
        return "day" if (end - start).days <= 31 else "month"
    return "month"


_MATCHER = None


def extract_slots(question: str, matcher: Optional[ProductMatcher] = None) -> Slots:
    global _MATCHER
    matcher = matcher or _MATCHER or ProductMatcher()
    _MATCHER = matcher
    text = clean(question)
    product = matcher.match(question)
    spans_of_product = [product.span] if product.span else []
    period = parse_period(_blank(question, spans_of_product))              # a product name is never read as a time phrase
    spans = list(period.spans)
    if product.span:
        spans.append(product.span)
    remaining = _blank(text, spans)
    requested = extract_top_n_requested(remaining)
    return Slots(period=period.period, period_status=period.status, product=product.stock_code, product_status=product.status,
                 top_n=None if requested is None else min(requested, MAX_TOP_N), metric=extract_metric(text), granularity=extract_granularity(text, period.period),
                 period_result=period, product_match=product, top_n_requested=requested,
                 metric_stated=metric_stated(text), granularity_stated=granularity_stated(text))
