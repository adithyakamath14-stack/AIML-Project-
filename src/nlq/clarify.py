"""
clarify.py
----------
The rule-based half of the clarification engine. It uses no LLM, so it also works offline.

  missing_data()   is the question about something this data does not have? Then refuse and say why.
  glossary_hits()  which words in the question have more than one meaning? Each becomes a follow-up question with 2-4 options.

The words and options live in ambiguity_glossary.json, so the team can edit them without touching code.
"""

import functools
import json
import os
import re
from datetime import date, timedelta
from typing import Dict, List, Optional

from rapidfuzz import fuzz, process, utils

import sql_validator as sv
from nlq.schemas import Clarification, Option

GLOSSARY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ambiguity_glossary.json")
MAX_PRODUCT_OPTIONS = 3

# a product name is looked for only in these sentence shapes, so ordinary words are never mistaken for products
PRODUCT_SHAPES = (
    r"\b(?:sales?|revenue|returns?|units)\s+(?:of|for|from)\s+(?:the\s+)?(.+?)(?=\s+(?:in|last|this|during|between|from|on|since|for)\b|[?.!]|$)",
    r"\bhow\s+many\s+(.+?)(?=\s+(?:did|were|was|have|has|sold|in|last|this)\b|[?.!]|$)",
    r"^(.+?)\s+(?:ki|ke|ka)\s+(?:sale|sales|bikri)\b",
)
NOT_PRODUCT_WORDS = set("a an and all the my our of for in on units unit items item products product orders order invoices invoice bills customers customer "
                        "sales sale returns return total times days weeks months pieces piece did were was we i sold month week year last this "
                        "kitna kitne mera mere meri".split())


@functools.lru_cache(maxsize=1)
def glossary() -> Dict:
    with open(GLOSSARY_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def _found(patterns: List[str], text: str) -> bool:
    return any(re.search(pattern, text, re.I) for pattern in patterns)


def date_words(last_date: str) -> Dict[str, str]:
    """Real date ranges for the options, counted from the last date in the data."""
    last = date.fromisoformat(last_date)
    previous_end = last.replace(day=1) - timedelta(days=1)
    show = lambda day: f"{day.day} {day:%b %Y}"
    return {"prev_month": f"{show(previous_end.replace(day=1))} to {show(previous_end)}",
            "last30": f"{show(last - timedelta(days=29))} to {show(last)}",
            "last90": f"{show(last - timedelta(days=89))} to {show(last)}"}


def missing_data(question: str, first_date: str, last_date: str) -> Optional[str]:
    for rule in glossary()["missing"]:
        if _found(rule["patterns"], question):
            return rule["message"]
    years = [int(year) for year in re.findall(r"\b(20\d\d)\b", question)]
    if years and all(year < int(first_date[:4]) or year > int(last_date[:4]) for year in years):
        return f"That date is outside this data, which covers {first_date} to {last_date}."
    return None


@functools.lru_cache(maxsize=8)
def _product_names(db_path: str) -> tuple:
    """Product names, best sellers first."""
    connection = sv.connect_readonly(db_path)
    try:
        rows = connection.execute("SELECT p.description FROM products AS p JOIN sales AS s ON s.stock_code = p.stock_code "
                                  "GROUP BY p.description ORDER BY COUNT(1) DESC, p.description").fetchall()
    finally:
        connection.close()
    return tuple(row[0] for row in rows)


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def product_hit(question: str, db_path: str) -> Optional[Clarification]:
    """Asks which product is meant when the words in the question fit several product names."""
    for shape in PRODUCT_SHAPES:
        found = re.search(shape, question.strip(), re.I)
        if not found:
            continue
        phrase = found.group(1).strip()
        words = [_stem(w) for w in re.findall(r"[a-z]+", phrase.lower()) if w not in NOT_PRODUCT_WORDS]
        if not words or max(len(w) for w in words) < 3:
            continue
        names = _product_names(os.path.abspath(db_path))
        if any(name.lower() == phrase.lower() for name in names):          # the full product name was typed
            return None
        matches = [name for name in names if all(re.search(rf"\b{re.escape(w)}", name.lower()) for w in words)]
        if not matches:                                                    # a spelling mistake: fall back to fuzzy matching
            close = process.extract(" ".join(words), names, scorer=fuzz.token_set_ratio, processor=utils.default_process, score_cutoff=85, limit=8)
            matches = [name for name, _, _ in close]
        if len(matches) < 2:
            return None
        options = [Option(id=f"p{i}", label=name, constraint=f"The product meant is exactly '{name}'.", offline_find=phrase, offline_replace=name)
                   for i, name in enumerate(matches[:MAX_PRODUCT_OPTIONS], 1)]
        options.append(Option(id="all", label=f"All {len(matches)} matching products together",
                              constraint=f"Include every product whose name matches the words '{phrase}', added together."))
        return Clarification(term="product", question=f"'{phrase}' matches {len(matches)} products. Which one do you mean?", options=options, source="glossary")
    return None


def glossary_hits(question: str, last_date: str, db_path: str, answered: tuple = ()) -> List[Clarification]:
    """Every follow-up question the rules want to ask, most important first, without the ones already answered."""
    hits: List[Clarification] = []
    product = product_hit(question, db_path)
    if product and "product" not in answered:
        hits.append(product)
    words = date_words(last_date)
    for term in glossary()["terms"]:
        if term["id"] in answered:
            continue
        match = next((m for m in (re.search(p, question, re.I) for p in term["patterns"]) if m), None)
        if not match or _found(term.get("resolved_by", []), question) or _found(term.get("not_if", []), question):
            continue
        options = []
        for option in term["options"]:
            fields = {**option, "label": option["label"].format(**words), "constraint": option["constraint"].format(**words)}
            if "offline_replace" in fields:
                fields["offline_find"] = match.group(0)
            options.append(Option(**fields))
        hits.append(Clarification(term=term["id"], question=term["question"], options=options, source="glossary"))
    return hits
