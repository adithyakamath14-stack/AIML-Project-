"""
Unit tests for src/schema_grounding.py.

These were written BEFORE the module, from three sources: the plan's examples ("who sold the most" must score high,
"how much sugar is left" must score low), the traps found on earlier days (substring matching: "rice" must not match
"price"; the word "stock" is only unsupported in some contexts), and the typo cases in the dataset.

Run from the project root:   python -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from schema_grounding import analyse, grounding_score        # noqa: E402


def words(result, key):
    """The matched words of one kind, as plain strings."""
    return [item[0] if isinstance(item, tuple) else item for item in result[key]]


class TestPlanExamples(unittest.TestCase):
    def test_who_sold_the_most_scores_high(self):
        r = analyse("Who sold the most?")
        self.assertGreaterEqual(r["score"], 0.9)
        self.assertFalse(r["unsupported_strong"])

    def test_how_much_stock_is_left_scores_low(self):
        r = analyse("How much stock is left?")
        self.assertLessEqual(r["score"], 0.2)
        self.assertTrue(r["unsupported_strong"])

    def test_packets_of_sugar_left_scores_low(self):
        r = analyse("How many packets of sugar are left?")
        self.assertLessEqual(r["score"], 0.4)
        self.assertTrue(r["unsupported_strong"])


class TestSupportedQuestionsScoreHigh(unittest.TestCase):
    QUESTIONS = [
        "What are my top 5 selling products last month?",
        "How many WHITE HANGING HEART T-LIGHT HOLDER did I sell last month?",
        "Show monthly sales for 2011.",
        "Which items are not selling?",
        "Who are my top 3 customers this year?",
        "How many items were returned last month?",
        "Pichle mahine sabse zyada kya bika?",
        # the word "stock" in a supported sense (Day 4's crude rule got these wrong)
        "Which dead stock should I clear?",
        "What is my best selling stock?",
        "Which stock has not sold in the last 30 days?",
        "Jo stock nahi bik raha woh dikhao",
    ]

    def test_scores_high_and_nothing_flagged_unsupported(self):
        for question in self.QUESTIONS:
            with self.subTest(question=question):
                r = analyse(question)
                self.assertGreaterEqual(r["score"], 0.7, r)
                self.assertFalse(r["unsupported_strong"], r)


class TestUnsupportedTopicsAreFlagged(unittest.TestCase):
    QUESTIONS = [
        "What is my profit this month?",                       # profit
        "Who supplies my jumbo bag red retrospot?",            # supplier
        "Delete all sales from last month",                    # write request
        "Show sales by category",                              # category
        "Kitna maal bacha hai?",                               # stock level, Hinglish
        "Eshtu stock ulidide?",                                # stock level, Kannada
        "Is the white hanging heart holder in stock?",         # stock level, one product
        "How much will I sell next week?",                     # forecast
        "Who owes me money?",                                  # payment / credit
        "Udhaar kitna baaki hai?",                             # payment / credit, Hinglish
    ]

    def test_flagged(self):
        for question in self.QUESTIONS:
            with self.subTest(question=question):
                self.assertTrue(analyse(question)["unsupported_strong"], analyse(question))


class TestVocabularyFixesFromTheFirstEvaluation(unittest.TestCase):
    """Added AFTER the first run on the development questions showed these gaps (see docs/results_schema_grounding.md)."""

    def test_everyday_selling_and_spending_verbs_are_known(self):
        for question in ("Who bought the most in October?", "Who spends the most with us?", "What moved fastest in October?"):
            with self.subTest(question=question):
                self.assertGreaterEqual(analyse(question)["score"], 0.9, analyse(question))

    def test_ke_hisaab_se_is_not_a_payment_term(self):
        r = analyse("2010 mein mahine ke hisaab se revenue dikhao")
        self.assertFalse(r["unsupported_strong"], r)

    def test_real_credit_questions_are_still_flagged(self):
        self.assertTrue(analyse("Udhaar kitna baaki hai?")["unsupported_strong"])


class TestIgnoringTheUnsupportedDictionary(unittest.TestCase):
    """Used by the Day 18 'honesty ablation': grounding that never consults the unsupported-topic dictionary."""

    def test_no_unsupported_concept_is_reported(self):
        for question in ("How much stock is left?", "What is my profit this month?", "Delete all sales from last month", "Who supplies my jumbo bag red retrospot?"):
            with self.subTest(question=question):
                r = analyse(question, use_unsupported=False)
                self.assertFalse(r["unsupported_strong"], r)
                self.assertFalse(r["unsupported_weak"], r)

    def test_those_words_now_count_as_unknown(self):
        r = analyse("What is my profit this month?", use_unsupported=False)
        self.assertIn("profit", words(r, "unknown"))
        self.assertAlmostEqual(r["score"], r["coverage"])              # no halving any more

    def test_schema_words_are_still_grounded(self):
        self.assertEqual(analyse("Who sold the most?", use_unsupported=False)["score"], 1.0)

    def test_default_behaviour_is_unchanged(self):
        for question in ("How much stock is left?", "Who sold the most?"):
            self.assertEqual(analyse(question), analyse(question, use_unsupported=True))


class TestWholeWordSafety(unittest.TestCase):
    """Substring and sloppy fuzzy matching were the traps found on Days 4 and 8."""

    def test_rice_is_not_price(self):
        r = analyse("How much rice did I sell last month?")
        self.assertIn("rice", words(r, "unknown"))
        self.assertNotIn("rice", words(r, "grounded"))

    def test_atta_is_not_regatta(self):
        self.assertIn("atta", words(analyse("Pichle mahine kitna atta bika?"), "unknown"))

    def test_real_price_still_matches(self):
        self.assertIn("price", words(analyse("What is the price of item 22423?"), "grounded"))


class TestTypos(unittest.TestCase):
    def test_prodcuts(self):
        self.assertIn("prodcuts", words(analyse("Show me my top 5 prodcuts"), "grounded"))

    def test_revnue(self):
        self.assertIn("revnue", words(analyse("What was my total revnue last month?"), "grounded"))


class TestProducts(unittest.TestCase):
    def test_product_name_is_recognised(self):
        self.assertTrue(analyse("How many regency cake stand did we sell in november 2011?")["product_match"])

    def test_product_code_is_recognised(self):
        self.assertTrue(analyse("Sales of item code 22423 last month")["product_match"])

    def test_absent_product_is_not_recognised(self):
        self.assertFalse(analyse("How many basmati rice did I sell last month?")["product_match"])

    def test_full_product_name_is_a_name_match(self):
        self.assertTrue(analyse("How many WHITE HANGING HEART T-LIGHT HOLDER did I sell?")["product_name_match"])


class TestNoContent(unittest.TestCase):
    def test_greeting_scores_zero(self):
        self.assertEqual(analyse("Hello")["score"], 0.0)

    def test_show_me_the_best_one_scores_zero(self):
        r = analyse("Show me the best one")
        self.assertEqual(r["score"], 0.0)
        self.assertEqual(r["n_content"], 0)


class TestRobustness(unittest.TestCase):
    ODD_INPUTS = ["", "   ", "?!?!", "12345", "a", "ಕನ್ನಡ ಪ್ರಶ್ನೆ", "x" * 500, "SELECT * FROM sales; DROP TABLE sales",
                  "Hindina tingalu athyadhika maaraata aada 5 vastugalu yaavu?", "naan"]

    def test_never_crashes_and_score_is_between_0_and_1(self):
        for text in self.ODD_INPUTS + TestSupportedQuestionsScoreHigh.QUESTIONS + TestUnsupportedTopicsAreFlagged.QUESTIONS:
            with self.subTest(text=text[:40]):
                self.assertTrue(0.0 <= grounding_score(text) <= 1.0)

    def test_deterministic(self):
        q = "How many packets of sugar are left?"
        self.assertEqual(analyse(q), analyse(q))


if __name__ == "__main__":
    unittest.main()
