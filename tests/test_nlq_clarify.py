"""Tests for Phase 4 of "Ask Your Shop": glossary, conformal math, detectors, the question flow and offline mode. No AI service is used."""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import csv_import  # noqa: E402
from nlq import calibrate, clarify, conformal, engine, label_calibration, offline, uncertainty  # noqa: E402
from nlq import schema_catalog as sc  # noqa: E402
from nlq.llm_client import LLMRateLimited, LLMUnavailable  # noqa: E402
from nlq.schemas import AmbiguousTerm, Choice, ColumnChoice, LinkSample, Option, SQLAnswer, SurrogateCheck, TableChoice, Verdict  # noqa: E402

CSV = ("Bill,Date,Item,Qty,Rate,Customer\n"
       "B1,2025-01-05,Red Lantern,2,140,A\n"
       "B2,2025-02-09,Blue Lantern,5,90,B\n"
       "B3,2025-02-10,Tata Salt,3,28,A\n"
       "B4,2025-03-20,Green Lantern Large,1,200,C\n")
MAPPING = {"invoice": "Bill", "date": "Date", "product": "Item", "quantity": "Qty", "price": "Rate", "customer": "Customer"}
SQL = "SELECT SUM(quantity) AS units FROM sales"


class FakeLLM:
    model = "fake-model"

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def generate(self, instructions, prompt, shape, temperature=0.0):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        assert isinstance(reply, shape), f"expected {shape.__name__}, got {type(reply).__name__}"
        return reply


def run(*columns, ambiguous=False, answerable=True):
    terms = [AmbiguousTerm(term="big", meanings=["many units", "much money"])] if ambiguous else []
    return LinkSample(answerable=answerable, reason="test", tables=["sales"], columns=list(columns), ambiguous_terms=terms)


def written():
    return SQLAnswer(sql=SQL, assumptions=[], date_range="all", result_kind="number")


AGREE = [run("sales.quantity") for _ in range(3)]
SPLIT = [run("sales.quantity", ambiguous=True), run("sales.quantity", ambiguous=True), run("sales.quantity", "sales.unit_price", ambiguous=True)]
CLEAR_QUESTION = "How many units were sold in total?"


class TestConformal(unittest.TestCase):
    def test_score_is_the_worst_needed_column(self):
        agreement = {"sales.quantity": 1.0, "sales.invoice_date": 1 / 3}
        self.assertAlmostEqual(conformal.nonconformity(agreement, ["sales.quantity"]), 0)
        self.assertAlmostEqual(conformal.nonconformity(agreement, ["sales.quantity", "sales.invoice_date"]), 2 / 3)
        self.assertEqual(conformal.nonconformity(agreement, ["sales.country"]), 1)

    def test_quantile_uses_the_finite_sample_rank(self):
        scores = [i / 100 for i in range(40)]
        self.assertAlmostEqual(conformal.quantile(scores, 0.1), 0.36)              # rank ceil(41 x 0.9) = 37th smallest
        self.assertEqual(conformal.quantile([0, 0, 0], 0.1), 1.0)                  # too few questions
        self.assertEqual(conformal.quantile([0] * 9, 0.1), 0)

    def test_coverage_holds_on_exchangeable_data(self):
        import numpy as np
        rng = np.random.default_rng(0)
        covered = []
        for _ in range(400):
            scores = rng.random(41)
            covered.append(scores[40] <= conformal.quantile(scores[:40], 0.1))
        self.assertGreaterEqual(np.mean(covered), 0.86)

    def test_prediction_set(self):
        agreement = {"a": 1.0, "b": 2 / 3, "c": 1 / 3}
        self.assertEqual(conformal.prediction_set(agreement, 0), {"a"})
        self.assertEqual(conformal.prediction_set(agreement, 1 / 3), {"a", "b"})
        self.assertEqual(conformal.prediction_set(agreement, 2 / 3), {"a", "b", "c"})


class TestEvidence(unittest.TestCase):
    def test_same_column_written_two_ways_is_agreement(self):
        evidence = uncertainty.summarise([run("sales.quantity", "sales.stock_code"), run("sales_revenue.quantity"), run("sales.quantity")])
        self.assertEqual(evidence.agreement, {"sales.quantity": 1.0})
        self.assertEqual(uncertainty.competing(evidence, 2 / 3), [])

    def test_disagreement_is_a_branching_point(self):
        evidence = uncertainty.summarise(SPLIT)
        self.assertEqual(uncertainty.competing(evidence, 2 / 3), ["sales.unit_price"])
        self.assertEqual(uncertainty.competing(evidence, 0), [])
        self.assertTrue(evidence.self_report)

    def test_majority_decides_answerable(self):
        no = run(answerable=False)
        self.assertFalse(uncertainty.summarise([no, no, AGREE[0]]).answerable)
        self.assertTrue(uncertainty.summarise([no, AGREE[0], AGREE[0]]).answerable)

    def test_threshold_default_until_calibrated_for_this_model(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "t.json")
            self.assertEqual(uncertainty.threshold("m", path), (2 / 3, False))
            with open(path, "w") as handle:
                json.dump({"q_hat": 0.0, "model": "m", "runs": 3}, handle)
            self.assertEqual(uncertainty.threshold("m", path), (0.0, True))
            self.assertEqual(uncertainty.threshold("other", path), (2 / 3, False))


class ShopCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        csv_path = os.path.join(cls.folder.name, "shop.csv")
        cls.db = os.path.join(cls.folder.name, "owner.db")
        with open(csv_path, "w", encoding="utf-8") as handle:
            handle.write(CSV)
        csv_import.build_owner_db(csv_path, MAPPING, True, cls.db, "₹")

    @classmethod
    def tearDownClass(cls):
        sc.data_facts.cache_clear()
        clarify._product_names.cache_clear()
        cls.folder.cleanup()

    def terms(self, question):
        return [hit.term for hit in clarify.glossary_hits(question, "2025-03-20", self.db)]


class TestGlossary(ShopCase):
    def test_ambiguous_words_are_found(self):
        self.assertEqual(self.terms("Who was my best customer last month?"), ["best_customer", "last_month"])
        self.assertEqual(self.terms("What are the top 5 products?"), ["best"])
        self.assertEqual(self.terms("Show my sales for 2025"), ["sales"])
        self.assertEqual(self.terms("Which items are slow-moving?"), ["slow_moving"])
        self.assertEqual(self.terms("Pichle mahine kitne units bike?"), ["last_month"])

    def test_clear_questions_are_not_interrupted(self):
        for question in ("How many units were sold in January 2025?", "Top 3 products by revenue in 2025", "Total revenue in March 2025",
                         "How many units were returned in 2025?", "Top 5 customers by money spent"):
            self.assertEqual(self.terms(question), [], question)

    def test_a_word_matching_several_products(self):
        hit = clarify.product_hit("How many lanterns did I sell in 2025?", self.db)
        self.assertEqual(hit.term, "product")
        self.assertEqual(len(hit.options), 4)                                     # three products and "all of them"
        self.assertIsNone(clarify.product_hit("How many units were sold?", self.db))
        self.assertIsNone(clarify.product_hit("sales of Tata Salt in 2025", self.db))
        self.assertIsNone(clarify.product_hit("sales of Red Lantern in 2025", self.db))

    def test_option_dates_come_from_the_data(self):
        options = clarify.glossary_hits("units last month", "2025-03-20", self.db)[0].options
        self.assertIn("1 Feb 2025 to 28 Feb 2025", options[0].label)
        self.assertIn("19 Feb 2025 to 20 Mar 2025", options[1].label)

    def test_missing_data_is_refused(self):
        for question in ("how much stock is left?", "what is my profit this year", "who is my supplier", "forecast demand", "delete all sales",
                         "total revenue in 2019"):
            self.assertIsNotNone(clarify.missing_data(question, "2025-01-05", "2025-03-20"), question)
        for question in ("units sold for stock code X1", "revenue in 2025", "which products cost more than 100"):
            self.assertIsNone(clarify.missing_data(question, "2025-01-05", "2025-03-20"), question)


class TestFlow(ShopCase):
    def ask(self, question, llm, **extra):
        return engine.ask(question, self.db, "₹", llm, **extra)

    def test_clear_question_is_answered_directly(self):
        llm = FakeLLM(*AGREE, written())
        result = self.ask(CLEAR_QUESTION, llm)
        self.assertEqual((result.kind, result.rows, result.detectors), ("answer", [[11]], []))

    def test_missing_data_needs_no_ai_call(self):
        llm = FakeLLM()
        self.assertEqual(self.ask("how much stock is left?", llm).kind, "abstain")
        self.assertEqual(llm.prompts, [])

    def test_unanswerable_by_majority(self):
        no = run(answerable=False)
        self.assertEqual(self.ask("who is the tallest cashier", FakeLLM(no, no, no)).kind, "abstain")

    def test_glossary_asks_two_questions_at_most_then_answers(self):
        first = self.ask("Who was my best customer last month?", FakeLLM(*AGREE))
        self.assertEqual((first.kind, first.clarification.term), ("clarify", "best_customer"))
        choices = [Choice(term="best_customer", option=first.clarification.options[0])]
        second = self.ask("Who was my best customer last month?", FakeLLM(), choices=choices)
        self.assertEqual((second.kind, second.clarification.term), ("clarify", "last_month"))
        choices.append(Choice(term="last_month", option=second.clarification.options[0]))
        llm = FakeLLM(TableChoice(answerable=True, reason="r", tables=["sales"]), ColumnChoice(columns=["sales.quantity"], ambiguous_terms=[]), written())
        third = self.ask("Who was my best customer last month?", llm, choices=choices)
        self.assertEqual(third.kind, "answer")
        self.assertIn("highest total revenue", llm.prompts[-1])
        self.assertIn("You chose:", third.assumptions[0])

    def test_after_two_questions_the_rest_is_stated(self):
        question = "Who was my best customer for lanterns sales of lantern recently, last month?"
        choices = [Choice(term=t, option=Option(id="x", label="x", constraint="x")) for t in ("product", "best_customer")]
        llm = FakeLLM(TableChoice(answerable=True, reason="r", tables=["sales"]), ColumnChoice(columns=["sales.quantity"], ambiguous_terms=[]), written())
        result = self.ask(question, llm, choices=choices)
        self.assertEqual(result.kind, "answer")
        self.assertTrue(any("Not asked" in line for line in result.assumptions))

    def test_surrogate_saves_a_question(self):
        no = SurrogateCheck(verdicts=[Verdict(element="sales.unit_price", needed="no")])
        result = self.ask(CLEAR_QUESTION, FakeLLM(*SPLIT, no, written()))
        self.assertEqual((result.kind, result.saved_by_surrogate), ("answer", True))
        unsure = SurrogateCheck(verdicts=[Verdict(element="sales.unit_price", needed="unsure")])
        asked = self.ask(CLEAR_QUESTION, FakeLLM(*SPLIT, unsure))
        self.assertEqual((asked.kind, asked.clarification.source), ("clarify", "model"))
        self.assertEqual([o.id for o in asked.clarification.options], ["understood", "sales.unit_price"])

    def test_voting(self):
        only_report = [run("sales.quantity", ambiguous=True) for _ in range(3)]
        self.assertEqual(self.ask(CLEAR_QUESTION, FakeLLM(*only_report, written())).kind, "answer")                      # 1 of 3 is not enough
        asked = self.ask(CLEAR_QUESTION, FakeLLM(*only_report), settings=engine.Settings(surrogate=False, vote="any1"))
        self.assertEqual((asked.kind, asked.detectors), ("clarify", ["self_report"]))

    def test_benchmark_modes(self):
        plain_llm = FakeLLM(TableChoice(answerable=True, reason="r", tables=["sales"]), ColumnChoice(columns=["sales.quantity"], ambiguous_terms=[]), written())
        self.assertEqual(self.ask("Who was my best customer?", plain_llm, settings=engine.MODES["plain"]).kind, "answer")
        self.assertEqual(self.ask(CLEAR_QUESTION, FakeLLM(*SPLIT), settings=engine.MODES["clarify"]).kind, "clarify")
        self.assertEqual(self.ask(CLEAR_QUESTION, FakeLLM(*SPLIT), settings=engine.MODES["conformal"]).kind, "clarify")


class FakeAssistant:
    def __init__(self, kind="answer"):
        self.kind, self.asked = kind, []

    def ask(self, question, dataset):
        self.asked.append(question)
        return {"kind": self.kind, "message": "pick one", "specs": [{"query_type": "total_revenue"}]}

    def describe(self, spec):
        return {"title": "Total sales"}

    def run(self, spec, dataset):
        return {"headline": "offline result", "sql": [{"sql": "SELECT 1"}], "columns": ["n"], "rows": [(1,)], "used": ["Period: all"], "notes": []}


class TestOffline(ShopCase):
    def test_no_service_still_asks_the_glossary_question_then_answers(self):
        down = LLMUnavailable("no internet")
        first = engine.ask("Show my sales", self.db, "₹", FakeLLM(down), offline_assistant=FakeAssistant())
        self.assertEqual((first.kind, first.offline, first.clarification.term), ("clarify", True, "sales"))
        assistant = FakeAssistant()
        choice = [Choice(term="sales", option=first.clarification.options[0])]
        second = engine.ask("Show my sales", self.db, "₹", FakeLLM(LLMRateLimited("429")), choices=choice, offline_assistant=assistant)
        self.assertEqual((second.kind, second.offline, second.message), ("answer", True, "offline result"))
        self.assertEqual(assistant.asked, ["Show my sales by revenue"])
        self.assertIn("free AI limit", second.assumptions[-1])

    def test_unsupported_choice_is_explained(self):
        option = Option(id="orders", label="Number of orders", constraint="c")
        result = engine.ask("top products", self.db, "₹", FakeLLM(LLMUnavailable("x")), choices=[Choice(term="best", option=option)], offline_assistant=FakeAssistant())
        self.assertEqual((result.kind, result.message), ("abstain", offline.UNSUPPORTED))

    def test_unsure_offline_offers_safe_queries(self):
        assistant = FakeAssistant("choose")
        first = engine.ask(CLEAR_QUESTION, self.db, "₹", FakeLLM(LLMUnavailable("x")), offline_assistant=assistant)
        self.assertEqual((first.kind, first.clarification.source), ("clarify", "offline"))
        pick = [Choice(term="offline_choice", option=first.clarification.options[0])]
        self.assertEqual(engine.ask(CLEAR_QUESTION, self.db, "₹", FakeLLM(LLMUnavailable("x")), choices=pick, offline_assistant=assistant).kind, "answer")

    def test_offline_crash_does_not_crash_the_app(self):
        class Broken:
            def ask(self, *args):
                raise RuntimeError("boom")
        result = engine.ask(CLEAR_QUESTION, self.db, "₹", FakeLLM(LLMUnavailable("x")), offline_assistant=Broken())
        self.assertEqual((result.kind, result.offline), ("abstain", True))

    def test_real_offline_system_answers(self):
        result = engine.ask("Total revenue in February 2025", self.db, "₹", FakeLLM(LLMUnavailable("x")))
        self.assertTrue(result.offline)
        self.assertIn(result.kind, ("answer", "clarify"))
        self.assertNotIn("could not answer that in offline mode", result.message)


class TestCalibrationTools(unittest.TestCase):
    def test_file_has_forty_distinct_questions(self):
        items = label_calibration.load()
        self.assertEqual(len(items), 40)
        self.assertEqual(len({item["question"] for item in items}), 40)

    def test_typed_numbers(self):
        self.assertEqual(label_calibration.parse("3, 5"), ["sales.invoice_date", "sales.quantity"])
        self.assertEqual(label_calibration.parse("99"), [])
        self.assertEqual(label_calibration.parse("abc"), [])

    def test_redo_ids(self):
        items = [{"id": "cal01"}, {"id": "cal02"}]
        self.assertEqual(label_calibration.redo_ids([], items), set())
        self.assertEqual(label_calibration.redo_ids(["--redo", "cal02"], items), {"cal02"})
        for bad in (["--redo"], ["--redo", "cal09"], ["cal01"]):
            with self.assertRaises(SystemExit):
                label_calibration.redo_ids(bad, items)

    def test_busy_service_is_retried_but_a_bad_key_is_not(self):
        waits = []
        original, calibrate.time.sleep = calibrate.time.sleep, waits.append
        try:
            llm = FakeLLM(LLMUnavailable("ServerError: 503 UNAVAILABLE"), *AGREE)
            self.assertEqual(len(calibrate.sample_with_waits("q", "schema", llm)), 3)
            self.assertEqual(waits, [calibrate.WAIT_SECONDS])
            with self.assertRaises(SystemExit):
                calibrate.sample_with_waits("q", "schema", FakeLLM(LLMUnavailable("ClientError: 400 API key not valid")))
        finally:
            calibrate.time.sleep = original

    def test_scoring_uses_saved_replies(self):
        items = [{"question": "q", "gold_columns": ["sales.quantity"]}]
        llm = FakeLLM(*AGREE)
        cache = {}
        first = calibrate.score_all(items, "schema", llm, cache, lambda data: None)
        again = calibrate.score_all(items, "schema", llm, cache, lambda data: None)
        self.assertEqual((first[0]["score"], again[0]["score"], len(llm.prompts)), (0.0, 0.0, 3))


if __name__ == "__main__":
    unittest.main()
