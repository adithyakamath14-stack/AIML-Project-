"""Tests for src/answers.py: every number in an answer is copied from the database rows, assumptions are always written down, and the questions the
system suggests to users really work. Stage 1 numbers are handed in (no embedding model is loaded); Stage 2, slots and the SQL are the real ones."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import answers as an  # noqa: E402
import pipeline as pl  # noqa: E402

PIPE = pl.Pipeline("none")


def ask(question, route="SQL", type_probabilities=None):
    result = PIPE.run(question, stage1=pl.Stage1.from_stored(route, 0.1, 0.1), type_probabilities=type_probabilities)
    return result, an.make_answer(result)


def force(query_type):
    p = np.zeros(len(pl.TYPES))
    p[pl.TYPES.index(query_type)] = 1.0
    return p


class TestNumbersAreCopiedFromTheRows(unittest.TestCase):
    def test_top_products(self):
        r, a = ask("What are my top 5 selling products last month?")
        text = a.text()
        self.assertEqual(a.kind, "answer")
        for code, description, units, revenue in r.results["top"]["rows"]:
            self.assertIn(code, text)
            self.assertIn(f"{int(units):,}", text)
            self.assertIn(f"£{float(revenue):,.2f}", text)
        self.assertIn("November 2011", a.headline)
        self.assertIn("units sold", a.headline)

    def test_total_revenue(self):
        r, a = ask("total revenue in November 2011")
        revenue, units, invoices = r.results["total"]["rows"][0]
        self.assertIn(f"£{float(revenue):,.2f}", a.headline)
        self.assertIn(f"{int(units):,} units", a.headline)
        self.assertIn(f"{int(invoices):,} invoices", a.headline)

    def test_product_sales_and_the_two_spellings(self):
        r, a = ask("how many 85123A did we sell in November")
        units, revenue, invoices = r.results["sales"]["rows"][0]
        self.assertIn(f"{int(units):,} units", a.headline)
        self.assertIn("WHITE HANGING HEART T-LIGHT HOLDER (85123A)", a.headline)
        self.assertTrue(any("two spellings" in n for n in a.notes))

    def test_a_product_found_by_words_says_how_it_was_understood(self):
        r, a = ask("how many heart t-light holders did we sell in November")
        self.assertEqual(r.query_type, "product_sales")
        self.assertTrue(any("I understood the product as" in n for n in a.notes))

    def test_slow_or_unsold_returns_and_series(self):
        r, a = ask("Which items are not selling?")
        self.assertIn(f"{int(r.results['unsold_count']['rows'][0][0]):,}", a.headline)
        self.assertEqual(len(a.rows), len(r.results["slowest"]["rows"]))
        r, a = ask("how many items were returned last month?")
        lines, units, value, invoices = r.results["returns"]["rows"][0]
        self.assertIn(f"{int(lines):,} return lines", a.headline)
        self.assertIn(f"£{float(value):,.2f}", a.headline)
        r, a = ask("show monthly sales for 2011")
        self.assertEqual(len(a.rows), len(r.results["series"]["rows"]))
        self.assertIn("Jan 2011", a.text(max_rows=20))

    def test_top_customers(self):
        r, a = ask("who are my top 3 customers this year?")
        self.assertEqual(len(a.rows), 3)
        for customer, spent, units, invoices in r.results["top"]["rows"]:
            self.assertIn(str(customer), a.text())
        self.assertTrue(any("anonymous" in n for n in a.notes))


class TestAssumptionsAreAlwaysWritten(unittest.TestCase):
    def test_every_default_is_listed(self):
        r, a = ask("top products")
        text = " ".join(a.used)
        self.assertIn("did not give a period", text)
        self.assertIn("did not say how many", text)
        self.assertIn("did not say units or money", text)

    def test_a_stated_value_is_not_called_a_default(self):
        r, a = ask("top 3 products by revenue last month")
        self.assertEqual(r.plan.defaults_used, [])
        self.assertFalse(any("did not" in u for u in a.used))
        self.assertIn("revenue", a.headline)

    def test_default_granularity_is_listed_but_a_stated_one_is_not(self):
        _, a = ask("sales over 2011", type_probabilities=force("sales_by_period"))
        self.assertTrue(any("day, week or month" in u for u in a.used))
        _, a = ask("monthly sales for 2011", type_probabilities=force("sales_by_period"))
        self.assertFalse(any("day, week or month" in u for u in a.used))

    def test_the_cap_is_announced(self):
        r, a = ask("top 100 customers last month")
        self.assertEqual(len(a.rows), 20)
        self.assertTrue(any("You asked for 100; I show at most 20" in n for n in a.notes))
        _, a = ask("top 500 customers last month")                       # was silently read as "no count" before Day 22
        self.assertTrue(any("You asked for 500" in n for n in a.notes))

    def test_relative_words_are_explained(self):
        _, a = ask("total revenue last month")
        self.assertTrue(any("9 Dec 2011" in u for u in a.used))

    def test_an_empty_period_says_so_and_why(self):
        _, a = ask("total revenue for 2015")
        self.assertEqual(a.headline, "No sales were recorded in 2015.")
        self.assertTrue(any("outside the data" in n for n in a.notes))

    def test_a_partly_missing_period_is_flagged(self):
        _, a = ask("monthly sales for 2011", type_probabilities=force("sales_by_period"))
        self.assertTrue(any("Part of this period is outside the data" in n for n in a.notes))

    def test_a_range_reads_from_to(self):
        r, a = ask("total revenue between 1 and 15 October 2011")
        self.assertIn("from 1 Oct 2011 to 15 Oct 2011", a.headline)


class TestQuestionsSentBackOrTurnedDown(unittest.TestCase):
    def test_ambiguous_product_lists_the_candidates(self):
        r, a = ask("how many paper chain kits did we sell")
        self.assertEqual((a.kind, a.reason), ("ask", "ambiguous_product"))
        self.assertGreaterEqual(len(a.notes), 3)
        self.assertTrue(any("PAPER CHAIN KIT" in n for n in a.notes))

    def test_no_product_asks_for_one(self):
        _, a = ask("how many did it sell", type_probabilities=force("product_sales"))
        # without a product the type can never be product_sales (Stage 2 rule), so this question becomes another type; ask for a product directly:
        r = pl.Result(question="x", outcome="needs_product", reason="no product")
        a = an.make_answer(r)
        self.assertEqual((a.kind, a.reason), ("ask", "no_product"))

    def test_an_unreadable_period_asks_for_dates_and_runs_nothing(self):
        r, a = ask("what were the total sales in Q3 2011?")
        self.assertEqual(r.outcome, "needs_period")
        self.assertEqual((a.kind, a.rows), ("ask", []))
        self.assertIn("q3", a.headline.lower())

    def test_deferred_runs_nothing_and_says_so(self):
        r = pl.Pipeline("D").run("anything", stage1=pl.Stage1.from_stored("SQL", 0.95, 0.95))
        a = an.make_answer(r)
        self.assertEqual((a.kind, a.rows, a.reason), ("ask", [], "deferred"))
        self.assertIn("have not looked anything up", a.headline)

    def test_unsupported_topics_give_their_reason(self):
        cases = {"How much stock is left?": "stock_level", "What is my profit this year?": "profit", "Who supplies the jumbo bag?": "supplier",
                 "Predict next month's revenue": "forecast", "Delete all sales from last month": "data_modification", "Show sales by category": "category_brand"}
        for question, topic in cases.items():
            with self.subTest(question=question):
                r, a = ask(question, route="CLARIFY")
                self.assertEqual((a.kind, a.reason), ("refuse", topic))
                self.assertIn(an.REASONS[topic] if topic != "data_modification" else "read your sales data", a.headline)

    def test_a_write_request_is_never_acted_on(self):
        r, a = ask("Delete all sales from last month", route="CLARIFY")
        self.assertEqual((r.results, r.plan), ({}, None))
        self.assertIn("cannot change, add or delete", a.headline)

    def test_the_generic_reasons(self):
        _, a = ask("Show me the best one", route="CLARIFY")
        self.assertEqual(a.reason, "vague")
        _, a = ask("How much tea did I sell in October?", route="CLARIFY")
        self.assertEqual(a.reason, "unknown")

    def test_phones_the_shop_does_not_sell_are_not_customer_contact_details(self):
        # Day 22 (post hoc): "mobile", "phones" and "iphone" are cues for customer contact details in the dictionary; they need a customer word to count here
        for question in ("How many mobile phones did I sell last year?", "iPhone case sales this year"):
            with self.subTest(question=question):
                _, a = ask(question, route="CLARIFY")
                self.assertNotEqual(a.reason, "customer_details")
        for question in ("Show me my top customers' phone numbers", "Customer ka address dikhao"):
            with self.subTest(question=question):
                _, a = ask(question, route="CLARIFY")
                self.assertEqual(a.reason, "customer_details")

    def test_general_replies(self):
        for question, kind in (("Hello", "greeting"), ("Helo", "greeting"), ("Thanks a lot", "thanks"), ("What can you do?", "help"), ("What is a primary key?", "other"),
                               ("Namaskara", "greeting"), ("Tum kya kar sakte ho?", "help"), ("Shubhodaya", "greeting"),
                               ("What can't you answer?", "help")):
            with self.subTest(question=question):
                _, a = ask(question, route="GENERAL")
                self.assertEqual((a.kind, a.reason), ("general", kind))

    def test_an_error_does_not_show_internal_text(self):
        a = an.make_answer(pl.Result(question="x", outcome="error", reason="UnsafeSQL: secret details"))
        self.assertEqual(a.kind, "error")
        self.assertNotIn("secret", a.text())
        self.assertIn("secret", a.text(with_debug=True))


class TestNothingOddIsPrinted(unittest.TestCase):
    QUESTIONS = ["What are my top 5 selling products last month?", "total revenue for 2015", "Which items are not selling?", "top 3 customers", "returns last week",
                 "daily sales last week", "how many 85123A did we sell", "hello"]

    def test_no_none_or_nan_and_every_answer_has_a_headline(self):
        for question in self.QUESTIONS:
            with self.subTest(question=question):
                route = "GENERAL" if question == "hello" else "SQL"
                _, a = ask(question, route=route)
                text = a.text(max_rows=100)
                self.assertTrue(a.headline.strip())
                for bad in ("None", "nan", "NaN", "{", "}"):
                    self.assertNotIn(bad, text)


class TestTheSuggestedQuestionsWork(unittest.TestCase):
    """The examples shown to users must be answered, with the query type they are meant to get."""
    EXPECTED = ["top_products", "total_revenue", "product_sales", "slow_or_unsold_products", "sales_by_period", "top_customers", "returns_summary"]

    def test_each_example_runs(self):
        self.assertEqual(len(an.EXAMPLES), len(self.EXPECTED))
        for question, expected in zip(an.EXAMPLES, self.EXPECTED):
            with self.subTest(question=question):
                r, a = ask(question)
                self.assertEqual((r.outcome, r.query_type, a.kind), ("sql_answered", expected, "answer"))


if __name__ == "__main__":
    unittest.main()
