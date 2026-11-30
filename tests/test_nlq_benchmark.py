"""Tests for Phase 5 of "Ask Your Shop": the benchmark file, the scoring, the cache and a full run with a fake AI."""

import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import pandas as pd  # noqa: E402

import sql_validator as sv  # noqa: E402
from nlq import benchmark as bm  # noqa: E402
from nlq import audit_benchmark, clarify, config, evaluate, make_benchmark, review_benchmark  # noqa: E402
from nlq.cache import BenchmarkStopped, CachedClient  # noqa: E402
from nlq.llm_client import LLMBadReply, LLMRateLimited  # noqa: E402
from nlq.schemas import Clarification, ColumnChoice, LinkSample, Option, SQLAnswer, SurrogateCheck, TableChoice  # noqa: E402

MONTHS = "January February March April May June July August September October November December".split()


class TestBenchmarkFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = bm.load()

    def test_size_and_mix(self):
        self.assertTrue(60 <= len(self.items) <= 80)
        self.assertEqual({i["category"] for i in self.items}, set(bm.CATEGORIES))
        self.assertGreaterEqual(sum(i["language"] == "hinglish" for i in self.items), 10)
        self.assertEqual(len({i["question"] for i in self.items}), len(self.items))

    def test_structure(self):
        for item in self.items:
            count = len(item["interpretations"])
            self.assertTrue({"clear": count == 1, "ambiguous": count >= 2, "unanswerable": count == 0}[item["category"]], item["id"])
            if count:
                self.assertIsNotNone(bm.intended(item), item["id"])

    def test_file_matches_the_generator(self):
        built = make_benchmark.build()
        strip = lambda item: {k: v for k, v in item.items() if k not in ("verified_by", "review_note", "careful_check_by")}
        self.assertEqual([strip(i) for i in self.items], [strip(i) for i in built])

    def test_months_in_the_meaning_match_the_sql(self):
        for item in self.items:
            for one in item["interpretations"]:
                text = item["question"] if item["category"] == "clear" else one["meaning"]
                found = re.findall(rf"\b({'|'.join(MONTHS)}) (\d{{4}})\b", text)
                if len(found) == 1 and not re.search(r"\b(?:to|from|between|quarter)\b", text):      # skip ranges
                    month, year = found[0]
                    self.assertIn(f"{year}-{MONTHS.index(month) + 1:02d}-", one["sql"], f"{item['id']} {one['key']}")

    def test_separate_from_calibration_and_the_old_question_set(self):
        mine = {i["question"].lower() for i in self.items}
        with open(config.CALIBRATION_FILE, encoding="utf-8") as handle:
            self.assertFalse(mine & {json.loads(line)["question"].lower() for line in handle})
        old = pd.read_csv(os.path.join(ROOT, "data", "questions.csv"))
        column = next(c for c in old.columns if c.lower() in ("question", "text"))
        self.assertFalse(mine & set(old[column].str.lower()))

    def test_correct_queries_run_and_meanings_differ(self):
        golds = evaluate.check(self.items, sv.DB_PATH)
        for item in self.items:
            results = list(golds[item["id"]].values())
            for position, first in enumerate(results):
                for second in results[position + 1:]:
                    self.assertFalse(bm.same_result(first, second), item["id"])


class TestAudit(unittest.TestCase):
    def test_the_real_file_has_no_findings(self):
        result = audit_benchmark.audit(bm.load())
        self.assertEqual((result["problems"], result["dates_not_checked"]), ([], []))

    def test_planted_mistakes_are_caught(self):
        good = next(i for i in bm.load() if i["id"] == "b05")                          # "Which 3 products sold the most units in August 2011?"
        for old, new in (("2011-08-01", "2011-07-01"), ("SUM(s.quantity)", "SUM(s.revenue)"), ("LIMIT 3", "LIMIT 5")):
            broken = json.loads(json.dumps(good))
            broken["interpretations"][0]["sql"] = broken["interpretations"][0]["sql"].replace(old, new)
            self.assertTrue(audit_benchmark.audit([broken])["problems"], f"{old} -> {new}")

    def test_sample_is_repeatable_and_mixed(self):
        items = bm.load()
        picked = review_benchmark.sample_ids(items, 10)
        self.assertEqual(picked, review_benchmark.sample_ids(items, 10))
        self.assertTrue(8 <= len(picked) <= 12)
        self.assertEqual({i["category"] for i in items if i["id"] in picked}, set(bm.CATEGORIES))

    def test_report_never_claims_a_check_that_did_not_happen(self):
        items = [{**item, "careful_check_by": ""} for item in bm.load()]
        notes = " ".join(evaluate.checking_notes(items, note_file="no-such-file"))
        self.assertIn("No question has had a recorded careful check", notes)


class TestScoring(unittest.TestCase):
    def test_extra_columns_and_order_are_allowed(self):
        gold = [("MUG",), ("BAG",)]
        self.assertTrue(bm.same_result([["85", "bag", 3], ["86", "mug", 9]], gold))
        self.assertFalse(bm.same_result([["85", "bag"]], gold))
        self.assertFalse(bm.same_result([["MUG"], ["CUP"]], gold))
        self.assertTrue(bm.same_result([[10.004]], [(10.0,)]))
        self.assertTrue(bm.same_result([[5, "a"]], [("A", 5.0)]))
        self.assertFalse(bm.same_result([[5]], [("A", 5)]))

    def test_columns(self):
        self.assertTrue(bm.same_columns(["sales_revenue.invoice_date", "sales_revenue.revenue", "sales.stock_code"], ["sales.invoice_date", "sales_revenue.revenue"]))
        self.assertFalse(bm.same_columns(["sales.quantity"], ["sales.invoice_date", "sales.quantity"]))

    def test_simulated_user(self):
        item = {"intended": "revenue", "interpretations": [{"key": "revenue", "meaning": "money meant", "choices": {"best": "revenue"}}]}
        listed = Clarification(term="best", question="?", source="glossary", options=[Option(id="units", label="u", constraint="u"), Option(id="revenue", label="r", constraint="r")])
        self.assertEqual(bm.simulated_user(listed, item).option.id, "revenue")
        other = Clarification(term="column", question="?", source="model", options=[Option(id="x", label="x", constraint="x")])
        self.assertIn("money meant", bm.simulated_user(other, item).option.constraint)

    def test_glossary_choices_in_the_file_exist(self):
        ids = {term["id"]: {o["id"] for o in term["options"]} for term in clarify.glossary()["terms"]}
        for item in bm.load():
            for one in item["interpretations"]:
                for term, option in one["choices"].items():
                    if term != "product":
                        self.assertIn(option, ids[term], item["id"])

    def test_measures(self):
        row = lambda category, **extra: {"category": category, "correct": False, "any_correct": False, "linking_exact": None, "asked": False,
                                          "abstained": False, "calls": 1, "seconds": 1.0, "saved_by_surrogate": False, **extra}
        result = bm.measures([row("clear", correct=True), row("clear", asked=True), row("ambiguous", asked=True, correct=True), row("unanswerable", abstained=True)])
        self.assertEqual((result["accuracy_clear"], result["asked_on_clear"], result["useful_clarification_rate"]), (0.5, 0.5, 0.5))
        self.assertEqual((result["true_abstention_rate"], result["false_abstention_rate"]), (1.0, 0.0))


class Counting:
    model = "fake"

    def __init__(self, *replies):
        self.replies, self.count = list(replies), 0

    def generate(self, instructions, prompt, shape, temperature=0.0):
        self.count += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class TestCache(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.folder.name, "cache.json")
        self.addCleanup(self.folder.cleanup)

    def client(self, inner):
        return CachedClient(inner, self.path, pause=0, sleep=lambda seconds: None)

    def test_repeated_samples_stay_different_and_are_replayed(self):
        replies = [ColumnChoice(columns=[name], ambiguous_terms=[]) for name in ("a", "b")]
        first = self.client(Counting(*replies))
        got = [first.generate("i", "p", ColumnChoice, 0.7).columns for _ in range(2)]
        inner = Counting()
        again = self.client(inner)
        self.assertEqual([again.generate("i", "p", ColumnChoice, 0.7).columns for _ in range(2)], got)
        self.assertEqual((got, inner.count, again.calls), ([["a"], ["b"]], 0, 2))

    def test_bad_replies_are_remembered(self):
        with self.assertRaises(LLMBadReply):
            self.client(Counting(LLMBadReply("bad"))).generate("i", "p", ColumnChoice)
        with self.assertRaises(LLMBadReply):
            self.client(Counting()).generate("i", "p", ColumnChoice)

    def test_waits_for_the_limit_and_stops_on_the_daily_limit(self):
        good = ColumnChoice(columns=[], ambiguous_terms=[])
        self.assertEqual(self.client(Counting(LLMRateLimited("429"), good)).generate("i", "p", ColumnChoice), good)
        with self.assertRaises(BenchmarkStopped):
            self.client(Counting(LLMRateLimited("429 GenerateRequestsPerDay"))).generate("i", "q", ColumnChoice)


class Oracle:
    """A fake AI that always links one column and writes one fixed query."""
    model = "fake"

    def generate(self, instructions, prompt, shape, temperature=0.0):
        if shape is LinkSample:
            return LinkSample(answerable=True, reason="r", tables=["sales"], columns=["sales.quantity"], ambiguous_terms=[])
        if shape is TableChoice:
            return TableChoice(answerable=True, reason="r", tables=["sales"])
        if shape is ColumnChoice:
            return ColumnChoice(columns=["sales.quantity"], ambiguous_terms=[])
        if shape is SurrogateCheck:
            return SurrogateCheck(verdicts=[])
        return SQLAnswer(sql="SELECT SUM(quantity) FROM sales WHERE invoice_date >= '2010-07-01' AND invoice_date < '2010-08-01'", assumptions=[],
                         date_range="July 2010", result_kind="number")


class TestFullRun(unittest.TestCase):
    def test_report_is_written_and_marked_provisional(self):
        items = [i for i in bm.load() if i["id"] in ("b01", "b02")]
        items += [next(i for i in bm.load() if i["question"] == "How many units did we sell last month?"),
                  next(i for i in bm.load() if i["question"] == "What profit did we make in 2011?")]
        with tempfile.TemporaryDirectory() as folder:
            client = CachedClient(Oracle(), os.path.join(folder, "c.json"), pause=0)
            summary = evaluate.evaluate(items, client, sv.DB_PATH, folder, ["Not verified."], include_stockql=False)
            with open(os.path.join(folder, "nlq_benchmark.md"), encoding="utf-8") as handle:
                text = handle.read()
            rows = pd.read_csv(os.path.join(folder, "nlq_benchmark.csv"))
            self.assertTrue(os.path.getsize(os.path.join(folder, "nlq_accuracy_by_mode.png")) > 1000)
        self.assertIn("PROVISIONAL", text)
        self.assertIn("did not improve", text)
        self.assertEqual(len(rows), len(items) * len(evaluate.MODES))
        final = summary[evaluate.MODES["surrogate"][0]]
        self.assertEqual((final["accuracy_clear"], final["asked_on_ambiguous"], final["true_abstention_rate"]), (0.5, 1.0, 1.0))

    def test_not_ready_until_verified_and_calibrated(self):
        self.assertEqual(len(evaluate.readiness([{"verified_by": ""}], "no-such-model")), 2)


if __name__ == "__main__":
    unittest.main()
