"""
pipeline.py  (New Day 21)
-------------------------
The whole system from a question to a RAW result, on the command line (no UI, no answer sentences: those are Day 22 and 23).

    question
      -> Stage 1 router (B2)                       route: SQL / GENERAL / CLARIFY, with its probabilities
      -> deferral model D                          risk that the router is wrong; if the risk is above the threshold the question is DEFERRED
      -> (SQL only) Stage 2 query-type classifier  one of the 7 query types, with the product constraint of Day 19
      -> slot rules                                period, product, top N, metric, granularity
      -> template SQL -> validator -> read-only run
      -> raw rows, plus what was assumed (defaults) and what the system could not do

Outcomes (Result.outcome)
  sql_answered   queries ran; Result.results has the rows
  general        the router chose GENERAL (a question that is not about the data). Day 22 writes the canned answer.
  clarify        the router chose CLARIFY (the data cannot answer it, or it is too vague)
  deferred       the router's choice was NOT trusted (risk above the threshold): ask the user to rephrase / clarify
  needs_product  product_sales but no product, or several equally good products: ask which one
  needs_period   the question has a time expression the rules cannot read (a festival, a season, "since March"...): ask for dates
  error          the validator or database refused (should not happen for template SQL; reported, never hidden)

Deferral modes (for the side-by-side demo, Day 24):  "D" (schema-aware), "baseline" (ordinary confidence thresholding), "none".
The thresholds below are PROVISIONAL. They were set so that each method answers 90% of the development questions out-of-fold
(from data/results/deferral_oof_risk.csv). The real threshold is chosen on Day 25 and the models are frozen then.

Two ways to run
  live         Pipeline().run("question")  uses models/router_final.joblib, models/deferral_D.joblib, models/query_type_B2.joblib
  development  Pipeline().run(question, stage1=Stage1.from_stored(...), type_probabilities=...)  takes Stage 1 and Stage 2 numbers that were
               computed OUT-OF-FOLD, so a development question is never scored by a model that was trained on it
               (src/evaluate_pipeline.py). Everything after Stage 2 is the same code in both ways.

Run from the project root:
    python src/pipeline.py "What are my top 5 selling products last month?"        (plain-language answer, src/answers.py)
    python src/pipeline.py --trace "What are my top 5 selling products last month?"  (also every step and the raw rows)
    python src/pipeline.py --deferral baseline "tell me about sales"
    python src/pipeline.py                      (asks for questions until you press Enter on an empty line)
"""

import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import query_templates as qt  # noqa: E402
import scope_rules  # noqa: E402
import sql_validator as sv  # noqa: E402
from ambiguity_cues import ambiguity_features  # noqa: E402
from schema_grounding import grounding_features  # noqa: E402
from slots import Slots, extract_slots  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
CLASSES = ["CLARIFY", "GENERAL", "SQL"]
TYPES = qt.QUERY_TYPES                                                   # the order used by src/stage2_classifier.py
PROVISIONAL_THRESHOLDS = {"D": 0.51, "baseline": 0.43}                    # defer when the risk is ABOVE this value (90% coverage on development questions; confirmed on Day 25, docs/freeze.md)
DEFERRAL_MODES = ("D", "baseline", "none")


# ------------------------------------------------------------------ the deferral features of one question
def _confidence(p, prefix):
    ordered = np.sort(p)
    entropy = -(p * np.log(np.clip(p, 1e-12, 1))).sum() / np.log(len(p))
    return {f"{prefix}_max": ordered[-1], f"{prefix}_margin": ordered[-1] - ordered[-2], f"{prefix}_entropy": entropy}


def route_features(question: str, p_b1, p_b2, p_c, p_b2_calibrated) -> Dict[str, float]:
    """The deferral features of src/build_deferral_features.py for ONE question, from the four probability vectors
    (order CLARIFY, GENERAL, SQL). tests/test_pipeline.py checks that this gives exactly the stored Day 16 table for all 612 development questions."""
    p_b1, p_b2, p_c, p_cal = (np.asarray(p, dtype=float) for p in (p_b1, p_b2, p_c, p_b2_calibrated))
    pred = {"B1": p_b1.argmax(), "B2": p_b2.argmax(), "C": p_c.argmax()}
    f = {}
    f.update(_confidence(p_b2, "conf_B2"))
    f.update(_confidence(p_cal, "conf_B2sig"))
    f["conf_B2sig_of_pred"] = p_cal[pred["B2"]]
    f["conf_B1_max"], f["conf_C_max"] = p_b1.max(), p_c.max()
    f["dis_B2_B1"], f["dis_B2_C"], f["dis_B1_C"] = int(pred["B2"] != pred["B1"]), int(pred["B2"] != pred["C"]), int(pred["B1"] != pred["C"])
    f["n_agree_with_B2"] = 2 - f["dis_B2_B1"] - f["dis_B2_C"]
    f["l1_B2_C"] = np.abs(p_b2 - p_c).sum()
    for j, c in enumerate(CLASSES):
        f[f"pred_B2_is_{c}"] = int(pred["B2"] == j)
        f[f"proba_B2_{c}"] = p_b2[j]
    for name, value in grounding_features(question).items():
        f[f"ground_{name.replace('grounding_', '')}"] = value
    f.update(ambiguity_features(question))
    for base in ["ground_score", "ground_n_unsupported_strong", "ground_n_unknown", "ambig_n_vague", "ambig_no_entity_or_metric"]:
        for c in CLASSES:
            f[f"{base}_x_pred_{c}"] = f[base] * f[f"pred_B2_is_{c}"]
    return f


# ------------------------------------------------------------------ Stage 2
def choose_query_type(type_probabilities, product_status: str) -> str:
    """Stage 2 with the product constraint evaluated on Day 19 (S2-B2P): a found product means product_sales; with no product,
    product_sales is not allowed. Extension (not measured on Day 19): if the matcher found SEVERAL equally good products the question is about a product,
    so the type is product_sales and the pipeline asks which one."""
    if product_status in ("found", "ambiguous"):
        return "product_sales"
    masked = np.asarray(type_probabilities, dtype=float).copy()
    masked[TYPES.index("product_sales")] = -1.0
    return TYPES[int(masked.argmax())]


# ------------------------------------------------------------------ data classes
@dataclass
class Stage1:
    route: str                                    # the router's choice
    probabilities: Dict[str, float]               # B2's probabilities (CLARIFY, GENERAL, SQL)
    risk: Dict[str, float]                        # risk that the route is wrong, per deferral method: "D" and "baseline"

    @staticmethod
    def from_stored(route: str, risk_D: float, risk_baseline: float, probabilities: Optional[Dict[str, float]] = None) -> "Stage1":
        return Stage1(route, probabilities or {}, {"D": float(risk_D), "baseline": float(risk_baseline)})


@dataclass
class Result:
    question: str
    outcome: str
    route: Optional[str] = None
    risk: Optional[float] = None
    deferral: str = "D"
    threshold: Optional[float] = None
    probabilities: Dict[str, float] = field(default_factory=dict)
    query_type: Optional[str] = None
    slots: Optional[Slots] = None
    plan: Optional[qt.QueryPlan] = None
    results: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    reason: str = ""
    candidates: List[Tuple[str, str]] = field(default_factory=list)       # (stock_code, description) of the products an ambiguous question could mean
    seconds: float = 0.0


# ------------------------------------------------------------------ the pipeline
class Pipeline:
    def __init__(self, deferral: str = "D", threshold: Optional[float] = None, rules: bool = True):
        assert deferral in DEFERRAL_MODES, deferral
        self.deferral = deferral
        self.rules = rules                                                     # the two Day 25 rules (src/scope_rules.py); False reproduces the Day 21 system
        self.threshold = PROVISIONAL_THRESHOLDS.get(deferral) if threshold is None else threshold
        self._router = self._deferral_model = self._stage2 = self._embedder = self._matcher = None

    # models are loaded when first needed, so development runs that bring their own Stage 1 numbers do not load the embedding model
    def _load_router(self):
        if self._router is None:
            self._router = joblib.load(os.path.join(ROOT, "models", "router_final.joblib"))
            self._deferral_model = joblib.load(os.path.join(ROOT, "models", "deferral_D.joblib"))
        return self._router

    def _embed(self, question):
        if self._embedder is None:
            # use the copy of the embedding model that is already on this computer: no network call at start-up, and it loads faster.
            # (To download it on a new computer, run once with the environment variable HF_HUB_OFFLINE=0.)
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            from sentence_transformers import SentenceTransformer
            self._embedder = SentenceTransformer(self._load_router()["embedding_model"], device="cpu")
        return self._embedder.encode([question], normalize_embeddings=True)

    def stage1(self, question: str) -> Stage1:
        """Live Stage 1: the three classifiers, the calibrated B2 confidence, the deferral features and the two risk scores."""
        router = self._load_router()
        p_b1 = router["B1"].predict_proba([question])[0]
        p_b2 = router["B2"].predict_proba([question])[0]
        p_c = router["C"].predict_proba(self._embed(question))[0]
        p_cal = router["B2_sigmoid_calibrator"].predict_proba(p_b2[None, :])[0]
        features = route_features(question, p_b1, p_b2, p_c, p_cal)
        x = np.array([[features[name] for name in self._deferral_model["features"]]], dtype=float)
        risk_D = float(self._deferral_model["model"].predict_proba(x)[0, 1])
        return Stage1(CLASSES[int(p_b2.argmax())], dict(zip(CLASSES, map(float, p_b2))), {"D": risk_D, "baseline": float(1 - features["conf_B2sig_of_pred"])})

    def type_probabilities(self, question: str):
        if self._stage2 is None:
            self._stage2 = joblib.load(os.path.join(ROOT, "models", "query_type_B2.joblib"))
        model = self._stage2["model"]
        labels = list(model.classes_)
        p = model.predict_proba([question])[0]
        return np.array([p[labels.index(t)] if t in labels else 0.0 for t in TYPES])

    def _ambiguous_candidates(self, question: str, how_many: int = 4) -> List[Tuple[str, str]]:
        """The products an ambiguous question could mean: the best-scoring different descriptions (upper/lower-case twins counted once)."""
        found, seen = [], set()
        best = None
        for code, description, score in self._matcher.candidates(question, top=12):
            best = score if best is None else best
            if description in seen or score < best - 3:
                continue
            seen.add(description)
            found.append((code, description))
        return found[:how_many]

    def run(self, question: str, stage1: Optional[Stage1] = None, type_probabilities=None) -> Result:
        started = time.perf_counter()
        result = Result(question=question, outcome="error", deferral=self.deferral, threshold=self.threshold if self.deferral != "none" else None)
        try:
            s1 = stage1 or self.stage1(question)
            result.route, result.probabilities = s1.route, s1.probabilities
            if self.deferral != "none":
                result.risk = s1.risk[self.deferral]
                if result.risk > self.threshold:
                    result.outcome = "deferred"
                    result.reason = f"risk {result.risk:.2f} is above the threshold {self.threshold:.2f}: the router's choice ({s1.route}) is not trusted"
                    return result
            if s1.route == "GENERAL":
                result.outcome = "general"
                return result
            if s1.route == "CLARIFY":
                result.outcome = "clarify"
                return result

            # ---- Stage 2 and slots (only for SQL questions)
            if self._matcher is None:
                from product_matcher import ProductMatcher
                self._matcher = ProductMatcher()
            slots = extract_slots(question, self._matcher)
            result.slots = slots
            if self.rules:
                blocked = scope_rules.unsupported_request(question, slots.product_status)
                if blocked:
                    result.outcome, result.reason = "clarify", f"scope rule, {blocked[0]}: {blocked[1]}"
                    return result
            probabilities = type_probabilities if type_probabilities is not None else self.type_probabilities(question)
            result.query_type = choose_query_type(probabilities, slots.product_status)
            if self.rules:
                result.query_type = scope_rules.apply_direction(question, result.query_type)
            if slots.period_status == "unsupported":
                result.outcome, result.reason = "needs_period", "the question has a time expression the rules cannot turn into dates"
                return result
            try:
                result.plan, result.results = qt.run_query_type(result.query_type, slots)
                result.outcome = "sql_answered"
            except qt.MissingSlot as e:
                result.outcome, result.reason = "needs_product", e.reason
                if slots.product_status == "ambiguous":
                    result.candidates = self._ambiguous_candidates(question)
        except (sv.UnsafeSQL, sv.QueryTimeout, ValueError, KeyError) as e:
            result.outcome, result.reason = "error", f"{type(e).__name__}: {e}"
        finally:
            result.seconds = time.perf_counter() - started
        return result


# ------------------------------------------------------------------ plain text trace for the command line
def format_trace(r: Result, max_rows: int = 8) -> str:
    L = [f"Question : {r.question}"]
    if r.route:
        probs = "  ".join(f"{k} {v:.2f}" for k, v in r.probabilities.items())
        L.append(f"Router   : {r.route}" + (f"   (B2 probabilities: {probs})" if probs else ""))
    if r.risk is not None:
        L.append(f"Deferral : {r.deferral}, risk {r.risk:.2f}, threshold {r.threshold:.2f} -> " + ("DEFER" if r.outcome == "deferred" else "answer"))
    elif r.deferral == "none":
        L.append("Deferral : none")
    if r.query_type:
        s = r.slots
        L.append(f"Stage 2  : {r.query_type}")
        L.append(f"Slots    : period={s.period} ({s.period_status}), product={s.product} ({s.product_status}), top_n={s.top_n}, metric={s.metric}, granularity={s.granularity}")
    if r.plan:
        L.append(f"Used     : {r.plan.period_label}; defaults applied: {', '.join(r.plan.defaults_used) or 'none'}")
        for name, query in r.plan.queries.items():
            L.append(f"SQL [{name}]: {query.sql}   params={query.params}")
            res = r.results[name]
            L.append("  columns: " + ", ".join(res["columns"]))
            for row in res["rows"][:max_rows]:
                L.append("  " + str(row))
            if len(res["rows"]) > max_rows:
                L.append(f"  ... {len(res['rows']) - max_rows} more rows")
    L.append(f"Outcome  : {r.outcome}" + (f" - {r.reason}" if r.reason else "") + f"   ({r.seconds:.2f} s)")
    return "\n".join(L)


if __name__ == "__main__":
    from answers import make_answer

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")                                   # the pound sign
    parser = argparse.ArgumentParser(description="Question -> router -> deferral -> Stage 2 -> slots -> safe SQL -> answer")
    parser.add_argument("questions", nargs="*")
    parser.add_argument("--deferral", choices=DEFERRAL_MODES, default="D")
    parser.add_argument("--threshold", type=float, default=None, help="defer when the risk is above this value (default: the provisional one)")
    parser.add_argument("--trace", action="store_true", help="also print every step: route, risk, slots, the SQL that ran and the raw rows")
    args = parser.parse_args()
    pipeline = Pipeline(args.deferral, args.threshold)

    def show(question):
        result = pipeline.run(question)
        if args.trace:
            print(format_trace(result))
            print()
        print(make_answer(result).text(with_debug=args.trace))
        print()

    if args.questions:
        for question in args.questions:
            print(f"> {question}")
            show(question)
    else:
        while True:
            question = input("Question (empty line to stop): ").strip()
            if not question:
                break
            show(question)
