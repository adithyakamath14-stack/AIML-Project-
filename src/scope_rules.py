"""
scope_rules.py  (New Day 25)
----------------------------
Two small rules added after the router, written down in docs/decisions.md BEFORE they were measured.

  1. Least-sold direction: "sabse kam bikne wale items" must not get the BEST sellers.
  2. "We do not have that": a SQL question about a count no template computes, or about an item that is not in the catalogue, asks the user instead of
     showing a number for a different question.

They were designed after reading mistakes on DEVELOPMENT questions, so their development results are optimistic. The router and the deferral models do not use them.
"""

import re
from typing import Optional, Tuple

from schema_grounding import NEUTRAL, _lexicon

LEAST = re.compile(r"\b(?:least|lowest|slowest|worst|fewest)\b(?!\s+(?:price|priced|expensive|cost))|\bsabse\s+kam\b|\bkam\s+bik\w*|\bnahi\s+bik\w*|\bkadime\b", re.I)

_COUNT = r"\b(?:how\s+many|number\s+of|count\s+of|kitne|kitni|eshtu)"
COUNT_NOT_COMPUTED = re.compile(_COUNT + r"\s+(?:\w+\s+){0,2}?(?:orders?|invoices?|bills?|transactions?|customers?|buyers?|grahak\w*)\b|"
                                + _COUNT + r"\s+(?:different|distinct|unique|alag)\s+(?:products?|items?|vastu\w*)\b", re.I)

ITEM_PATTERNS = [re.compile(p, re.I) for p in (
    r"\b(?:units?|packets?|packs?|bars?|kgs?|kilos?|bottles?|boxes?|pieces?|litres?|liters?|tins?)\s+of\s+([a-z]+)",
    r"\bhow\s+(?:much|many)\s+([a-z]+)\s+(?:did|do|does|have|has|were|was)\b[^?]*\b(?:sell|sold)\b",
    r"\bsales?\s+of\s+([a-z]+)",
    r"\b(?:kitna|kitni|kitne)\s+([a-z]+)\s+(?:bik|bech)\w*",
    r"\b([a-z]+)\s+(?:kitna|kitni|kitne)\s+(?:bik|bech)\w*",
    r"\beshtu\s+(?:kg\s+)?([a-z]+)\s+maaraata",
)]
GENERAL_WORDS = set("""product products item items goods stuff unit units piece pieces stock maal saman samaan saaman sale sales money revenue value amount business
order orders customer customers return returns mahine mahina din dino hafte hafta saal varsha tingalu tingala vaara dina kg""".split())


def _schema_words() -> set:
    return {key[0] for key, (kind, _) in _lexicon().items() if len(key) == 1 and kind in ("schema", "supported_stock")}


def asks_for_least(question: str) -> bool:
    return bool(LEAST.search(question))


def apply_direction(question: str, query_type: str) -> str:
    """Rule 1. Only `top_products` can change."""
    return "slow_or_unsold_products" if query_type == "top_products" and asks_for_least(question) else query_type


def named_item(question: str) -> Optional[str]:
    """A specific item named in a selling question, unless it is a general word such as 'products' or 'month'."""
    known = _schema_words()
    for pattern in ITEM_PATTERNS:
        for match in pattern.finditer(question):
            word = match.group(1).lower()
            if len(word) >= 3 and word not in NEUTRAL and word not in GENERAL_WORDS and word not in known and not word.startswith("vastu"):
                return word
    return None


def unsupported_request(question: str, product_status: str) -> Optional[Tuple[str, str]]:
    """Rule 2. Returns (reason, detail), or None if the question may run. A matched product is never blocked."""
    if product_status != "none":
        return None
    count = COUNT_NOT_COMPUTED.search(question)
    if count:
        return "no_template", count.group(0)
    item = named_item(question)
    return ("product_not_found", item) if item else None
