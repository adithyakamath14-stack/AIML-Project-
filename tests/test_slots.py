"""Tests for src/product_matcher.py and src/slots.py (they need db/kirana.db)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from product_matcher import ProductMatcher  # noqa: E402
from slots import extract_slots  # noqa: E402

MATCHER = ProductMatcher()


class TestProductMatcher(unittest.TestCase):
    def code(self, question):
        return MATCHER.match(question).stock_code

    def test_full_name_any_case(self):
        self.assertEqual(self.code("How many JUMBO BAG RED RETROSPOT did I sell?"), "85099B")
        self.assertEqual(self.code("how many jumbo bag red retrospot have i sold in total?"), "85099B")

    def test_shortened_name(self):
        self.assertEqual(self.code("White hanging heart holder pichle mahine kitne bike?"), "85123A")
        self.assertEqual(self.code("Regency cakestand pichle mahine kitne bike?"), "22423")

    def test_start_of_a_long_name(self):
        self.assertEqual(self.code("World war 2 gliders ittuvarege eshtu maaraata aagide?"), "84077")

    def test_stock_code_in_the_question(self):
        self.assertEqual(self.code("Sales figures for item code 21931 this year"), "21931")
        self.assertEqual(self.code("sales of 85123a"), "85123A")

    def test_no_product_in_a_general_question(self):
        for question in ["What are my top 5 selling products last month?", "Which items are not selling?", "What is a reorder point?", "Hello"]:
            with self.subTest(question=question):
                self.assertIsNone(self.code(question))

    def test_items_that_are_not_in_the_catalogue_are_not_matched(self):
        for question in ["How many kg of basmati rice did I sell last month?", "How many bottles of shampoo did I sell last year?",
                         "How much rice did I sell in 2011?", "Sales of laptops this year", "How many packets of biscuits did we sell this year?"]:
            with self.subTest(question=question):
                self.assertIsNone(self.code(question))

    def test_whole_words_only(self):
        # "rice" sits inside "PRICE" and "dal" inside "SANDALWOOD"; neither may match
        self.assertIsNone(self.code("What is the price of rice?"))
        self.assertIsNone(self.code("Kitna dal bika?"))

    def test_a_short_phrase_that_fits_many_products_is_ambiguous_not_guessed(self):
        result = MATCHER.match("How many jumbo bag did I sell?")
        self.assertNotEqual(result.status, "found")


class TestSlots(unittest.TestCase):
    def test_top_n_and_period_do_not_confuse_each_other(self):
        s = extract_slots("Top 5 products this week")
        self.assertEqual((s.top_n, s.period), (5, "2011-12-05|2011-12-10"))

    def test_numbers_in_a_period_are_not_a_count(self):
        self.assertIsNone(extract_slots("Top products for the last 30 days").top_n)
        self.assertIsNone(extract_slots("Which items have had zero sales in the last 14 days?").top_n)
        self.assertEqual(extract_slots("Show me the top 15 products of 2011").top_n, 15)

    def test_numbers_in_a_product_name_are_not_a_count(self):
        s = extract_slots("How many PACK OF 72 RETROSPOT CAKE CASES did I sell in 2011?")
        self.assertIsNone(s.top_n)
        self.assertEqual(s.product, "21212")

    def test_count_is_capped_at_20(self):
        self.assertEqual(extract_slots("Top 50 products").top_n, 20)

    def test_number_words_and_hinglish(self):
        self.assertEqual(extract_slots("Top five customers").top_n, 5)
        self.assertEqual(extract_slots("Is saal ke sabse bade 3 grahak kaun hain?").top_n, 3)

    def test_metric(self):
        self.assertEqual(extract_slots("Which 5 products made the most money in 2010?").metric, "revenue")
        self.assertEqual(extract_slots("Top 5 products by units sold").metric, "units")
        self.assertEqual(extract_slots("What are my best selling items?").metric, "units")

    def test_granularity_stated_and_default(self):
        self.assertEqual(extract_slots("Show weekly sales for the last 30 days").granularity, "week")
        self.assertEqual(extract_slots("2011 mein har mahine ki bikri dikhao").granularity, "month")
        self.assertEqual(extract_slots("Sales for last week").granularity, "day")            # default: period of 31 days or less
        self.assertEqual(extract_slots("Sales for 2011").granularity, "month")               # default: longer period

    def test_unsupported_period_is_reported(self):
        self.assertEqual(extract_slots("Show sales for the Christmas season").period_status, "unsupported")

    def test_a_product_name_is_not_read_as_a_season(self):
        s = extract_slots("How many FLOWER FAIRY SUMMER BOUQUET SACHET did we sell last month?")
        self.assertEqual(s.period_status, "found")
        self.assertEqual(s.period, "2011-11-01|2011-12-01")
        self.assertEqual(s.product_status, "found")


    def test_a_threshold_is_not_a_count(self):
        self.assertIsNone(extract_slots("Which customers bought more than 10 items last week?").top_n)


if __name__ == "__main__":
    unittest.main()
