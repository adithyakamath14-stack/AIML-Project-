"""Tests for the two Day 25 scope rules (src/scope_rules.py)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pipeline as pl  # noqa: E402
import scope_rules as sr  # noqa: E402


class TestLeastSold(unittest.TestCase):
    def test_least_sold_wording_changes_top_products(self):
        for question in ("Which products sold the least?", "Lowest selling items", "Sabse kam bikne wale items kaunse hain?", "Kaun se products nahi bike?"):
            self.assertEqual(sr.apply_direction(question, "top_products"), "slow_or_unsold_products", question)

    def test_other_questions_and_types_do_not_change(self):
        self.assertEqual(sr.apply_direction("What are my top products?", "top_products"), "top_products")
        self.assertEqual(sr.apply_direction("Which customer spent the least?", "top_customers"), "top_customers")
        self.assertEqual(sr.apply_direction("Which is the lowest price item?", "top_products"), "top_products")


class TestWeDoNotHaveThat(unittest.TestCase):
    def test_counts_no_template_computes(self):
        for question in ("How many orders did we get last month?", "Number of invoices last week", "Pichle mahine kitne orders aaye?", "How many different products sold last month?"):
            self.assertEqual(sr.unsupported_request(question, "none")[0], "no_template", question)

    def test_items_not_in_the_catalogue(self):
        for question, item in (("How much tea did I sell in October?", "tea"), ("Sales of laptops this year", "laptops"), ("October mein kitni chai bikri?", "chai"), ("Total units of sugar sold in 2011", "sugar")):
            self.assertEqual(sr.unsupported_request(question, "none"), ("product_not_found", item), question)

    def test_ordinary_sales_questions_still_run(self):
        for question in ("How many units did we sell last month?", "Total sales last month", "Top customers in 2011", "Pichle mahine kitna maal bika?", "Sales of last month"):
            self.assertIsNone(sr.unsupported_request(question, "none"), question)

    def test_a_matched_product_is_never_blocked(self):
        self.assertIsNone(sr.unsupported_request("How much tea did I sell?", "found"))
        self.assertIsNone(sr.unsupported_request("How many orders of tea?", "ambiguous"))


class TestInThePipeline(unittest.TestCase):
    stage1 = pl.Stage1.from_stored("SQL", 0.05, 0.05)
    probabilities = [0.9 if t == "top_products" else 0.1 / 6 for t in pl.TYPES]

    def test_the_gate_runs_no_query(self):
        r = pl.Pipeline("D").run("How much tea did I sell in October 2011?", stage1=self.stage1, type_probabilities=self.probabilities)
        self.assertEqual((r.outcome, r.plan), ("clarify", None))

    def test_rules_can_be_switched_off(self):
        r = pl.Pipeline("D", rules=False).run("Which products sold the least in November 2011?", stage1=self.stage1, type_probabilities=self.probabilities)
        self.assertEqual(r.query_type, "top_products")

    def test_the_direction_rule_changes_the_query(self):
        r = pl.Pipeline("D").run("Which products sold the least in November 2011?", stage1=self.stage1, type_probabilities=self.probabilities)
        self.assertEqual(r.query_type, "slow_or_unsold_products")


if __name__ == "__main__":
    unittest.main()
