"""
owner_assistant.py
------------------
The brain of the owner's screen. It reuses the research pipeline on the owner's own data:

    question -> slots (read against the owner's products and last sale date) -> router + deferral -> the 3 most likely query types

  - Something the data cannot answer (stock left, profit, a write request): a clear refusal, nothing runs.
  - A time phrase we cannot read: ask for dates; it never falls back to a default.
  - General chat: a canned reply.
  - Otherwise THREE suggested queries, ranked by the Stage 2 classifier. If the router is confident the first one runs at once and the other two are
    offered; if the question is vague or the router is unsure, nothing runs until the owner picks one.

SQL still comes only from the seven fixed templates and goes through the validator on a read-only connection. A suggestion is stored on the server
and picked by id, so the browser can never send SQL or change a slot.

Limit to state in the report: the router was trained on questions about one UK gift shop, so on other shops' products it can be less sure. That is why a
question naming a product from the owner's file is never turned away as "general"; it gets suggestions instead.
"""

import functools
import os
import re
import sys
import threading
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import answers as an  # noqa: E402
import pipeline as pl  # noqa: E402
import query_templates as qt  # noqa: E402
import scope_rules as sr  # noqa: E402
import sql_validator as sv  # noqa: E402
from period_parser import reference_date  # noqa: E402
from product_matcher import ProductMatcher  # noqa: E402
from slots import extract_slots  # noqa: E402

SUGGESTIONS = 3
HELP_TEXT = ("I answer questions about the sales file you uploaded: best sellers, total sales, one product, products that are not selling, sales over time, "
             "top customers and returns. I cannot tell you stock levels, profit or supplier details, and I never change your data.")


OWN_WORDS = r"\b(?:my|our|mera|meri|mere|hamara|hamari|hamare|nanna|namma)\b"
HOW_TO = re.compile(r"^\s*(?:what\s+is|what\s+are|what\s+does|how\s+do\s+i|how\s+can\s+i|how\s+should|how\s+to|how\s+often|how\s+frequently|why|explain|define|should\s+i|when\s+should)\b", re.I)
OWN_BUSINESS = re.compile(OWN_WORDS + r"\s+(?:\w+\s+)?(?:shop|store|business|dukaan|dukan|dhandha|angadi|vyapar|sales|bikri)\b|"
                          r"\b(?:how\s+is|how's)\s+business\b|\b(?:business|dhandha|dukaan|dukan|vyapar)\b.*\b(?:kaisa|kaisi|hege)\b", re.I)
OVERVIEW = ("total_revenue", "top_products", "sales_by_period")                 # for "how is my shop doing": a useful first look
COMPARED_METHODS = (("baseline", "Ordinary thresholding"), ("D", "Schema-aware deferral"))


def sql_details(plan: qt.QueryPlan) -> List[Dict[str, Any]]:
    """The SQL that ran, its bound values and its safety check."""
    return [{"name": name, "sql": query.sql, "params": list(query.params), "safety": sv.safety_report(query.sql, query.params)} for name, query in plan.queries.items()]


@functools.lru_cache(maxsize=8)
def _matcher(path: str) -> ProductMatcher:
    return ProductMatcher(path)


class Assistant:
    def __init__(self):
        self.pipeline = pl.Pipeline("D")
        self.threshold = pl.PROVISIONAL_THRESHOLDS["D"]
        self._lock = threading.Lock()                                          # the models are shared between requests
        self._research: Optional[Dict[str, pl.Pipeline]] = None                # the two pipelines of the side-by-side view

    def compare(self, question: str) -> Dict[str, Any]:
        """Side-by-side view (New Day 24): the same router output, judged by ordinary thresholding and by D, on the RESEARCH database the models were built for.
        It never reads an owner's file. Both methods get identical Stage 1 and Stage 2 numbers, so any difference comes from the deferral decision."""
        with self._lock:
            if self._research is None:
                matcher = _matcher(sv.DB_PATH)
                self._research = {key: pl.Pipeline(key) for key, _ in COMPARED_METHODS}
                for pipeline in self._research.values():
                    pipeline._matcher = matcher
            stage1 = self.pipeline.stage1(question)
            probabilities = self.pipeline.type_probabilities(question)
        methods = []
        for key, name in COMPARED_METHODS:
            result = self._research[key].run(question, stage1=stage1, type_probabilities=probabilities)
            answer = an.make_answer(result)
            methods.append({"key": key, "name": name, "risk": round(result.risk, 3), "threshold": result.threshold,
                            "decision": "asks" if result.outcome == "deferred" else "answers", "outcome": result.outcome, "query_type": result.query_type,
                            "headline": answer.headline, "columns": answer.columns, "rows": answer.rows[:5], "more_rows": max(0, len(answer.rows) - 5),
                            "used": answer.used, "notes": answer.notes, "suggestions": answer.suggestions, "sql": sql_details(result.plan) if result.plan else []})
        return {"question": question, "route": stage1.route, "router_probabilities": {k: round(v, 3) for k, v in stage1.probabilities.items()},
                "same_decision": methods[0]["decision"] == methods[1]["decision"], "methods": methods}

    def preload(self) -> None:
        with self._lock:
            self.pipeline.stage1("hello")
            self.pipeline.type_probabilities("top products")

    # ---------------------------------------------------------------- building suggestions
    @staticmethod
    def _spec(query_type: str, slots, dataset: Dict[str, Any], product: Optional[str] = None, product_name: str = "") -> Dict[str, Any]:
        stats = dataset["stats"]
        first, last = date.fromisoformat(stats["date_min"]), date.fromisoformat(stats["date_max"])
        period = slots.period
        default_text = ""
        if not period:
            if query_type == "slow_or_unsold_products":
                start = max(first, last - timedelta(days=89))
                default_text = "the last 90 days of your data"
            else:
                start = first
                default_text = "all your data"
            period = f"{start.isoformat()}|{(last + timedelta(days=1)).isoformat()}"
        return {"query_type": query_type, "period": period, "default_period": default_text, "product": product if query_type == "product_sales" else None,
                "product_name": product_name if query_type == "product_sales" else "", "top_n": slots.top_n, "top_n_requested": slots.top_n_requested,
                "metric": slots.metric if slots.metric_stated else None, "granularity": slots.granularity if slots.granularity_stated else None}

    @staticmethod
    def _plan(spec: Dict[str, Any]) -> qt.QueryPlan:
        return qt.build_plan(spec["query_type"], spec["period"], spec["product"], spec["top_n"], spec["metric"], spec["granularity"])

    @staticmethod
    def _title(spec: Dict[str, Any], plan: qt.QueryPlan) -> str:
        when = an.when(plan.period_label)
        return {"top_products": lambda: f"Top {plan.top_n} products by {'revenue' if plan.metric == 'revenue' else 'units sold'} {when}",
                "total_revenue": lambda: f"Total sales {when}",
                "product_sales": lambda: f"Sales of {spec['product_name'] or plan.product_code} {when}",
                "slow_or_unsold_products": lambda: f"Products that are not selling {when}",
                "sales_by_period": lambda: f"Sales by {plan.granularity} {when}",
                "top_customers": lambda: f"Top {plan.top_n} customers by money spent {when}",
                "returns_summary": lambda: f"Returns {when}"}[spec["query_type"]]()

    def _suggest(self, slots, probabilities, dataset: Dict[str, Any], matcher: ProductMatcher, question: str, overview: bool = False) -> List[Dict[str, Any]]:
        specs: List[Dict[str, Any]] = []
        if overview and slots.product_status == "none":
            return [self._spec(query_type, slots, dataset) for query_type in OVERVIEW]
        if slots.product_status == "ambiguous":
            seen = set()
            best = None
            for code, description, score in matcher.candidates(question, top=12):
                best = score if best is None else best
                if description not in seen and score >= best - 3:
                    seen.add(description)
                    specs.append(self._spec("product_sales", slots, dataset, code, description))
        elif slots.product_status == "found":
            name = slots.product_match.description or self._product_name(dataset["path"], slots.product)
            specs.append(self._spec("product_sales", slots, dataset, slots.product, name))
        order = [pl.TYPES[i] for i in np.argsort(-np.asarray(probabilities), kind="stable") if pl.TYPES[i] != "product_sales"]
        direction = sr.apply_direction(question, order[0])                     # "sabse kam bikne wale" must not lead with the best sellers
        order = [direction] + [query_type for query_type in order if query_type != direction]
        for query_type in order:
            if len(specs) >= SUGGESTIONS:
                break
            specs.append(self._spec(query_type, slots, dataset))
        return specs[:SUGGESTIONS]

    @staticmethod
    def _product_name(path: str, code: str) -> str:
        columns_rows = qt.execute_safely(qt.PRODUCT_INFO, (code.upper(), code.lower()), db_path=path)
        return columns_rows[1][0][1] if columns_rows[1] else code

    # ---------------------------------------------------------------- running one query
    def run(self, spec: Dict[str, Any], dataset: Dict[str, Any]) -> Dict[str, Any]:
        plan = self._plan(spec)
        results = qt.run_plan(plan, db_path=dataset["path"])
        stats = dataset["stats"]
        with an.currency(stats.get("currency", "₹")):
            headline, columns, rows, notes = an.BUILDERS[spec["query_type"]](SimpleNamespace(plan=plan, results=results, slots=None))
        notes = [n for n in notes if not n.startswith("Customers are anonymous")]
        if spec["query_type"] == "top_customers":
            notes.append("Sales with no customer recorded are left out." if stats.get("has_customer_column") else "Your file has no customer column, so there are no customers to rank.")
        if not stats.get("has_invoice_column") and spec["query_type"] in ("total_revenue", "product_sales", "returns_summary", "top_customers"):
            notes.append("Your file has no invoice column, so each row is counted as one invoice.")
        requested = spec.get("top_n_requested")
        if requested and plan.top_n is not None and requested > plan.top_n:
            notes.append(f"You asked for {requested}; I show at most {qt.MAX_TOP_N}.")

        used = [f"Period: {plan.period_label}"]
        if spec["default_period"]:
            used.append(f"You did not give a period, so I used {spec['default_period']}.")
        for default in plan.defaults_used:
            if default.startswith("granularity: "):
                used.append(f"You did not say day, week or month, so I showed it by {default.split(': ')[1]}.")
            elif not default.startswith("period:"):
                used.append(an.DEFAULT_TEXT.get(default, default))
        first, last = date.fromisoformat(plan.start), date.fromisoformat(plan.end) - timedelta(days=1)
        data_first, data_last = date.fromisoformat(stats["date_min"]), date.fromisoformat(stats["date_max"])
        if last < data_first or first > data_last:
            notes.append(f"This period is outside your data, which covers {stats['date_min']} to {stats['date_max']}.")
        elif first < data_first or last > data_last:
            notes.append(f"Part of this period is outside your data, which covers {stats['date_min']} to {stats['date_max']}.")
        return {"title": self._title(spec, plan), "headline": headline, "columns": columns, "rows": rows, "used": used, "notes": notes,
                "sql": sql_details(plan)}

    # ---------------------------------------------------------------- one question
    def ask(self, question: str, dataset: Dict[str, Any]) -> Dict[str, Any]:
        """Returns what to show. 'specs' are the suggested queries; if run_first is True the caller runs specs[0]."""
        stats = dataset["stats"]
        matcher = _matcher(dataset["path"])
        with reference_date(date.fromisoformat(stats["date_max"])):
            slots = extract_slots(question, matcher)
        with self._lock:
            stage1 = self.pipeline.stage1(question)
            probabilities = self.pipeline.type_probabilities(question)
        risk = stage1.risk["D"]
        trace = {"route": stage1.route, "risk": round(risk, 3), "threshold": self.threshold, "router_probabilities": {k: round(v, 3) for k, v in stage1.probabilities.items()}}
        has_product = slots.product_status in ("found", "ambiguous")

        # a product name from the owner's file must not trigger a topic ("Supplier Pen" is not a supplier question)
        text = question
        if slots.product_match is not None and slots.product_match.span:
            start, end = slots.product_match.span
            text = question[:start] + " " * (end - start) + question[end:]
        key, sentence = an.clarify_reason(text)
        low_risk_general = stage1.route == "GENERAL" and risk <= self.threshold and not has_product
        about_own_shop = bool(re.search(OWN_WORDS, question, re.I))
        how_to = low_risk_general and bool(HOW_TO.match(question)) and not about_own_shop      # "How do I choose a good supplier?" is advice, not a data question
        if key == "data_modification" or (key in an.REASONS and not how_to):
            return {"kind": "refuse", "message": sentence, "reason": key, "specs": [], "run_first": False, "trace": trace}
        if how_to:
            return {"kind": "general", "reason": "other", "message": an.GENERAL_TEXT["other"], "specs": [], "run_first": False, "trace": trace}
        blocked = sr.unsupported_request(question, slots.product_status)
        if blocked:
            message = (f"I could not find \"{blocked[1]}\" in your file, so I have not run anything. Check the name, or ask about a product in your data."
                       if blocked[0] == "product_not_found" else
                       "I cannot calculate that count yet, so I have not run anything. I can show total sales, top products, one product's sales, slow products, "
                       "sales over time, top customers and returns.")
            return {"kind": "refuse", "message": message, "reason": blocked[0], "specs": [], "run_first": False, "trace": trace}
        if slots.period_status == "unsupported":
            words = slots.period_result.evidence if slots.period_result else ""
            return {"kind": "ask_period", "reason": "time", "specs": [], "run_first": False, "trace": trace,
                    "message": (f"I could not turn the time part of your question (\"{words}\") into dates, so I have not run anything. Try a month (\"March 2024\"), a year, "
                                "a date, a range (\"1 to 15 October\"), \"yesterday\", \"last week / month / year\" or \"last 30 days\".")}
        kind = an.general_kind(question)
        overview = bool(OWN_BUSINESS.search(question)) and kind == "other"              # "How is my shop doing?" is vague, but it is about the owner's data
        if low_risk_general and not overview:
            return {"kind": "general", "reason": kind, "message": HELP_TEXT if kind == "help" else an.GENERAL_TEXT[kind], "specs": [], "run_first": False, "trace": trace}

        specs = self._suggest(slots, probabilities, dataset, matcher, question, overview and stage1.route != "SQL")
        confident = stage1.route == "SQL" and risk <= self.threshold and slots.product_status != "ambiguous"
        message = "" if confident else ("Your words match more than one product. Which one do you mean?" if slots.product_status == "ambiguous"
                                        else "I am not fully sure what you need. Did you mean one of these?")
        return {"kind": "answer" if confident else "choose", "message": message, "reason": "confident" if confident else "unsure", "specs": specs, "run_first": confident, "trace": trace}

    def describe(self, spec: Dict[str, Any]) -> Dict[str, Any]:
        plan = self._plan(spec)
        first = next(iter(plan.queries.values()))
        return {"title": self._title(spec, plan), "query_type": spec["query_type"], "sql": first.sql}
