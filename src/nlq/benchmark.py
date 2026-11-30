"""
benchmark.py
------------
The pieces of the evaluation: loading the questions, deciding whether an answer is correct, playing the shop owner, and
turning per-question results into the measures in the report.

Correct answer (execution accuracy): the answer has the same number of rows as the correct query, and every column of the
correct result appears among the answer's columns with the same values (rows matched, order ignored, numbers to 2
decimals). Extra columns are allowed, because "name and units" also answers "which products".
"""

import itertools
import json
from collections import Counter
from typing import Dict, List, Optional

from nlq import config, sql_guard, uncertainty
from nlq.schemas import Choice, Clarification, Option

CATEGORIES = ("clear", "ambiguous", "unanswerable")


def load(path: str = config.BENCHMARK_FILE) -> list:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def intended(item: dict) -> Optional[dict]:
    return next((one for one in item["interpretations"] if one["key"] == item["intended"]), None)


def gold_rows(item: dict, db_path: str) -> Dict[str, list]:
    return {one["key"]: sql_guard.run(one["sql"], db_path)[2] for one in item["interpretations"]}


def _normal(value):
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    return value.strip().upper() if isinstance(value, str) else value


def same_result(answer: List, gold: List) -> bool:
    if len(answer) != len(gold) or not gold:
        return len(answer) == len(gold)
    width, have = len(gold[0]), len(answer[0])
    wanted = Counter(tuple(_normal(v) for v in row) for row in gold)
    return any(Counter(tuple(_normal(row[i]) for i in picked) for row in answer) == wanted
               for picked in itertools.permutations(range(have), width))


def same_columns(linked: List[str], gold: List[str]) -> bool:
    clean = lambda names: {c for c in (uncertainty.canonical(name) for name in names) if c}
    return clean(linked) == clean(gold)


def simulated_user(clarification: Clarification, item: dict) -> Choice:
    """Answers a follow-up question the way an owner with the intended meaning would."""
    target = intended(item)
    if clarification.source == "glossary":
        wanted = target["choices"].get(clarification.term)
        for option in clarification.options:
            if wanted and (option.id == wanted or (clarification.term == "product" and option.label == wanted)):
                return Choice(term=clarification.term, option=option)
    # no listed option fits: the owner explains in their own words
    words = target["meaning"]
    return Choice(term=clarification.term, option=Option(id="own_words", label=words, constraint=f"The owner means: {words}"))


def share(flags) -> Optional[float]:
    flags = list(flags)
    return sum(flags) / len(flags) if flags else None


def measures(rows: List[dict]) -> dict:
    """`rows` are the per-question results of ONE mode."""
    clear = [r for r in rows if r["category"] == "clear"]
    vague = [r for r in rows if r["category"] == "ambiguous"]
    impossible = [r for r in rows if r["category"] == "unanswerable"]
    answerable = clear + vague
    asked = [r for r in rows if r["asked"]]
    return {"accuracy_answerable": share(r["correct"] for r in answerable), "accuracy_clear": share(r["correct"] for r in clear),
            "accuracy_ambiguous": share(r["correct"] for r in vague), "any_meaning_ambiguous": share(r["any_correct"] for r in vague),
            "linking_exact_match": share(r["linking_exact"] for r in answerable if r["linking_exact"] is not None),
            "clarification_rate": share(r["asked"] for r in rows), "asked_on_clear": share(r["asked"] for r in clear),
            "asked_on_ambiguous": share(r["asked"] for r in vague), "useful_clarification_rate": share(r["category"] == "ambiguous" for r in asked),
            "true_abstention_rate": share(r["abstained"] for r in impossible), "false_abstention_rate": share(r["abstained"] for r in answerable),
            "average_calls": sum(r["calls"] for r in rows) / len(rows), "average_seconds": sum(r["seconds"] for r in rows) / len(rows),
            "saved_by_surrogate": sum(r["saved_by_surrogate"] for r in rows)}
