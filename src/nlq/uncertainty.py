"""
uncertainty.py
--------------
The two model-based ambiguity detectors, adapted from the paper's "branching points" to a black-box API:

  self-consistency  ask for schema linking K times at a higher temperature; columns the runs disagree about are uncertain
  self-report       the model's own list of ambiguous terms

Plus the surrogate check: one extra cheap question to the model before bothering the shop owner.

The paper reads the hidden layers of an open model. We cannot do that with an API, so these are substitutes, not a
reproduction of the paper.
"""

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from nlq import config, conformal, linking
from nlq import schema_catalog as sc
from nlq.schemas import AmbiguousTerm, LinkSample, SurrogateCheck

SAMPLE_PROMPT = ("Decide which tables are needed, then which columns of those tables. If a word has more than one reasonable meaning, "
                 "list it under ambiguous_terms.")


def canonical(column: str) -> Optional[str]:
    """Makes different ways of writing the same thing equal, so they do not look like disagreement.
    sales_revenue.X is the same as sales.X (except revenue). stock_code is only a join key, so it is ignored."""
    table, name = column.split(".", 1)
    if name == "stock_code":
        return None
    if table == "sales_revenue" and name != "revenue":
        table = "sales"
    return f"{table}.{name}"


def sample(question: str, schema_text: str, client, runs: int = config.SAMPLES, temperature: float = config.SAMPLE_TEMPERATURE) -> List[LinkSample]:
    prompt = f"{schema_text}\n\nQUESTION: {question}\n\n{SAMPLE_PROMPT}"
    return [client.generate(linking.INSTRUCTIONS, prompt, LinkSample, temperature) for _ in range(runs)]


def _valid_columns(one: LinkSample) -> Set[str]:
    return {name.strip().lower() for name in one.columns} & sc.elements() if one.answerable else set()


@dataclass
class Evidence:
    answerable: bool
    reason: str
    agreement: Dict[str, float] = field(default_factory=dict)       # canonical column -> share of runs that chose it
    linked: Set[str] = field(default_factory=set)                   # chosen by at least half of the runs
    columns: List[str] = field(default_factory=list)                # the linked columns as the model wrote them
    self_report: List[AmbiguousTerm] = field(default_factory=list)  # filled only if most runs reported ambiguity


def summarise(samples: List[LinkSample]) -> Evidence:
    runs = len(samples)
    yes = [one for one in samples if one.answerable and _valid_columns(one)]
    if len(yes) * 2 <= runs:
        reason = next((one.reason for one in samples if not one.answerable), "No column in this database matches the question.")
        return Evidence(answerable=False, reason=reason)
    chosen = [{c for c in (canonical(name) for name in _valid_columns(one)) if c} for one in samples]
    agreement = {element: sum(element in one for one in chosen) / runs for element in sorted(set().union(*chosen))}
    linked = {element for element, share in agreement.items() if share >= 0.5}
    raw = sorted(set().union(*(_valid_columns(one) for one in samples)))
    columns = [name for name in raw if canonical(name) is None or canonical(name) in linked]
    reporting = [one for one in samples if one.ambiguous_terms]
    self_report = reporting[0].ambiguous_terms if len(reporting) * 2 > runs else []
    return Evidence(True, yes[0].reason, agreement, linked, columns, list(self_report))


def threshold(model: str, path: str = config.THRESHOLD_FILE) -> tuple:
    """(q_hat, calibrated?). Uses the default until calibrate.py has been run with the same model and number of runs."""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            saved = json.load(handle)
        if saved.get("model") == model and saved.get("runs") == config.SAMPLES:
            return float(saved["q_hat"]), True
    return config.DEFAULT_Q_HAT, False


def competing(evidence: Evidence, q_hat: float) -> List[str]:
    """Columns in the conformal prediction set that are not in the linked set: the branching points."""
    return sorted(conformal.prediction_set(evidence.agreement, q_hat) - evidence.linked)


def surrogate(question: str, schema_text: str, columns: List[str], client) -> bool:
    """True if the extra check settles the doubt: every competing column is judged NOT needed. Anything else is left to the shop owner."""
    prompt = (f"{schema_text}\n\nQUESTION: {question}\n\nFor each of these columns, is it really needed to answer the question? "
              f"Answer yes, no or unsure for each: {', '.join(columns)}")
    check = client.generate(linking.INSTRUCTIONS, prompt, SurrogateCheck, 0.0)
    verdicts = {v.element.strip().lower(): v.needed for v in check.verdicts}
    return all(verdicts.get(column) == "no" for column in columns)
