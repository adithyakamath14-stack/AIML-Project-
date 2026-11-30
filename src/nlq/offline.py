"""
offline.py
----------
What happens when the AI service cannot be used (no key, no internet, free limit reached). The existing StockQL system
answers instead: it runs fully on this computer with its seven safe query types. The glossary still asks follow-up questions.
"""

import functools
import os
from typing import Dict, List, Optional

from nlq import clarify, config, schema_catalog
from nlq.schemas import Choice, Clarification, Option

UNSUPPORTED = "That choice needs the AI service, which cannot be reached right now. Please try again in a minute, or pick another option."


@functools.lru_cache(maxsize=1)
def _assistant():
    import owner_assistant                    # loads the StockQL models, so only when offline mode is really needed
    return owner_assistant.Assistant()


def dataset_for(db_path: str, currency: str) -> Dict:
    facts = schema_catalog.data_facts(os.path.abspath(db_path))
    return {"path": db_path, "stats": {"date_min": facts["first_date"], "date_max": facts["last_date"], "currency": currency,
                                       "has_invoice_column": True, "has_customer_column": True}}


def rewrite(question: str, choices: List[Choice]) -> Optional[str]:
    """Puts the owner's choices into words the StockQL system understands. None if a choice cannot be expressed offline."""
    text = question.rstrip(" ?.!")
    for choice in choices:
        option = choice.option
        if option.offline_find and option.offline_replace:
            text = text.replace(option.offline_find, option.offline_replace)
        if option.offline_add:
            text = f"{text} {option.offline_add}"
        if not (option.offline_add or option.offline_replace):
            # "previous calendar month" is already how StockQL reads "last month"; every other choice without words is unsupported
            if (choice.term, option.id) != ("last_month", "calendar"):
                return None
    return text


def answer(question: str, db_path: str, currency: str, choices: List[Choice], dataset: Optional[Dict] = None, assistant=None) -> Dict:
    """Returns the fields of an engine.Response."""
    dataset = dataset or dataset_for(db_path, currency)
    facts = schema_catalog.data_facts(os.path.abspath(dataset["path"]))
    picked = next((c.option.spec for c in reversed(choices) if c.option.spec), None)
    if not picked:
        hits = clarify.glossary_hits(question, facts["last_date"], dataset["path"], tuple(c.term for c in choices))
        if hits and len(choices) < config.MAX_CLARIFICATIONS:
            return {"kind": "clarify", "message": hits[0].question, "clarification": hits[0], "detectors": ["glossary"]}
    text = rewrite(question, [c for c in choices if not c.option.spec])
    if text is None:
        return {"kind": "abstain", "message": UNSUPPORTED}
    assistant = assistant or _assistant()
    if not picked:
        result = assistant.ask(text, dataset)
        if result["kind"] == "choose" and len(choices) < config.MAX_CLARIFICATIONS:
            options = [Option(id=f"s{i}", label=assistant.describe(spec)["title"], constraint="", spec=spec) for i, spec in enumerate(result["specs"], 1)]
            return {"kind": "clarify", "message": result["message"], "detectors": ["offline"],
                    "clarification": Clarification(term="offline_choice", question=result["message"], options=options, source="offline")}
        if not result["specs"]:
            return {"kind": "abstain", "message": result["message"]}
        picked = result["specs"][0]
    ran = assistant.run(picked, dataset)
    return {"kind": "answer", "message": ran["headline"], "sql": ran["sql"][0]["sql"], "columns": ran["columns"], "rows": [list(row) for row in ran["rows"]],
            "assumptions": ran["used"] + ran["notes"], "date_range": ran["used"][0].replace("Period: ", ""), "result_kind": "table",
            "data_range": f"{facts['first_date']} to {facts['last_date']}"}
