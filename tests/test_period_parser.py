"""Tests for src/period_parser.py. The first group is the documented table in docs/annotation_guidelines.md section 3
(reference date 2011-12-09); the rest are edge cases that must not be misread."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from period_parser import parse_period  # noqa: E402


class TestDocumentedTable(unittest.TestCase):
    CASES = {
        "last month": "2011-11-01|2011-12-01",
        "What were the sales in November 2011?": "2011-11-01|2011-12-01",
        "this month": "2011-12-01|2011-12-10",
        "this year": "2011-01-01|2011-12-10",
        "How many items did we sell in 2011?": "2011-01-01|2012-01-01",
        "last week": "2011-11-28|2011-12-05",
        "this week": "2011-12-05|2011-12-10",
        "yesterday": "2011-12-08|2011-12-09",
        "between 1 and 15 October 2011": "2011-10-01|2011-10-16",
        "top products in the last 30 days": "2011-11-10|2011-12-10",
    }

    def test_table(self):
        for phrase, expected in self.CASES.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(parse_period(phrase).period, expected)


class TestOtherEnglish(unittest.TestCase):
    def test_last_n_units(self):
        self.assertEqual(parse_period("Revenue for the last two weeks").period, "2011-11-26|2011-12-10")
        self.assertEqual(parse_period("Which stock has not moved in 90 days?").period, "2011-09-11|2011-12-10")
        self.assertEqual(parse_period("Revenue for the last 7 days").period, "2011-12-03|2011-12-10")

    def test_ranges(self):
        self.assertEqual(parse_period("Revenue from 1 to 15 November 2011").period, "2011-11-01|2011-11-16")
        self.assertEqual(parse_period("Total sales amount from 1 Oct 2011 to 15 Oct 2011").period, "2011-10-01|2011-10-16")
        self.assertEqual(parse_period("Weekly revenue from September to November 2011").period, "2011-09-01|2011-12-01")
        self.assertEqual(parse_period("first 15 days of November 2011").period, "2011-11-01|2011-11-16")

    def test_single_days_and_week_of(self):
        self.assertEqual(parse_period("What was the revenue on 5 December 2011?").period, "2011-12-05|2011-12-06")
        self.assertEqual(parse_period("Daily sales for the week of 21 November").period, "2011-11-21|2011-11-28")

    def test_month_without_year_is_most_recent(self):
        self.assertEqual(parse_period("Returns summary for October").period, "2011-10-01|2011-11-01")
        self.assertEqual(parse_period("Disembar 2010 ralli eshtu vastugalu return aadavu?").period, "2010-12-01|2011-01-01")

    def test_last_year_is_2010(self):
        self.assertEqual(parse_period("Pichle saal kitne aam bike?").period, "2010-01-01|2011-01-01")

    def test_no_period(self):
        for question in ["How many jumbo bag red retrospot have I sold in total?", "Which items are not selling?", "Top products"]:
            with self.subTest(question=question):
                self.assertEqual(parse_period(question).status, "none")

    def test_the_word_may_is_not_a_month(self):
        self.assertEqual(parse_period("May I see the top products?").status, "none")
        self.assertEqual(parse_period("How many mangoes did I sell in May?").period, "2011-05-01|2011-06-01")


class TestHinglishAndKannada(unittest.TestCase):
    CASES = {
        "Pichle mahine kitna maal wapas aaya?": "2011-11-01|2011-12-01",
        "Is hafte kitne return aaye?": "2011-12-05|2011-12-10",
        "Pichle hafte roz ki bikri dikhao": "2011-11-28|2011-12-05",
        "Is saal ke sabse bade 3 grahak kaun hain?": "2011-01-01|2011-12-10",
        "Pichle 30 din ke sabse bade grahak": "2011-11-10|2011-12-10",
        "October mein kaun se products bilkul nahi bike?": "2011-10-01|2011-11-01",
        "1 se 15 November 2011 tak ka total revenue kitna tha?": "2011-11-01|2011-11-16",
        "Hindina tingalu eshtu vastugalu return aadavu?": "2011-11-01|2011-12-01",
        "Ninne eshtu hanada maaraata aaytu?": "2011-12-08|2011-12-09",
        "Ee varsha mukhya 3 grahakaru yaaru?": "2011-01-01|2011-12-10",
        "Ee vaara mukhya 5 vastugalu yaavudu?": "2011-12-05|2011-12-10",
        "Kaleda 30 dinagalalli maaraata aagada vastugalu torisi": "2011-11-10|2011-12-10",
        "Aktobar tingalalli athyadhika maaraata aada 10 vastugalu torisi": "2011-10-01|2011-11-01",
    }

    def test_cases(self):
        for question, expected in self.CASES.items():
            with self.subTest(question=question):
                self.assertEqual(parse_period(question).period, expected)


class TestUnsupportedPhrases(unittest.TestCase):
    def test_flagged_not_guessed(self):
        for question in ["What were the sales in Q3 2011?", "Show sales for the Christmas season", "Show me sales for last weekend",
                         "How were sales during Diwali?", "Sales last quarter", "Tyohaar ke season ki bikri dikhao"]:
            with self.subTest(question=question):
                result = parse_period(question)
                self.assertEqual(result.status, "unsupported")
                self.assertIsNone(result.period)

    def test_added_after_the_first_validation_run(self):
        for question in ["What did we sell on Monday mornings?", "Sales between 9 am and 11 am", "Sales during the monsoon", "Barsaat ke mausam ki bikri"]:
            with self.subTest(question=question):
                self.assertEqual(parse_period(question).status, "unsupported")


class TestSoFar(unittest.TestCase):
    def test_so_far_stops_at_the_last_day_of_data(self):
        self.assertEqual(parse_period("Top 10 customers of 2011 so far").period, "2011-01-01|2011-12-10")
        self.assertEqual(parse_period("Total revenue 2011 ab tak").period, "2011-01-01|2011-12-10")

    def test_so_far_does_not_change_a_finished_period(self):
        self.assertEqual(parse_period("Revenue for 2010 so far").period, "2010-01-01|2011-01-01")


class TestFoundByStressTest(unittest.TestCase):
    """Phrases written after the first validation run, to see where the rules break (post hoc). Wrong answers that look right
    are worse than a question back, so open-ended and counted-back phrases are flagged instead of guessed."""

    def test_supported(self):
        self.assertEqual(parse_period("What did we sell the day before yesterday?").period, "2011-12-07|2011-12-08")
        self.assertEqual(parse_period("What was sold on 3rd of November?").period, "2011-11-03|2011-11-04")

    def test_flagged_not_guessed(self):
        for question in ["Sales two months ago", "Show the best 3 customers since October", "Revenue before December", "Revenue during the holidays"]:
            with self.subTest(question=question):
                self.assertEqual(parse_period(question).status, "unsupported")


class TestFoundByTryingThePipeline(unittest.TestCase):
    """Day 21: 'kaleda' (Kannada for 'last') was accepted for weeks but not for months and years, an inconsistency found by typing a question into the pipeline."""

    def test_kaleda_for_month_and_year(self):
        self.assertEqual(parse_period("kaleda tingalu yaava vastugalu hechchu maarataagive").period, "2011-11-01|2011-12-01")
        self.assertEqual(parse_period("kaleda varsha ondu maarata").period, "2010-01-01|2011-01-01")
        self.assertEqual(parse_period("hindina tingalu maarata").period, "2011-11-01|2011-12-01")        # the old spelling still works

    def test_a_year_outside_the_data_is_read_not_ignored(self):
        # Found on Day 21: "revenue for 2015" was answered with all-time revenue and "March 2015" with March 2011. The period is outside the data;
        # the answer is zero sales, which is what docs/annotation_guidelines.md (rule 9) asks for.
        self.assertEqual(parse_period("total revenue for 2015").period, "2015-01-01|2016-01-01")
        self.assertEqual(parse_period("sales in March 2015").period, "2015-03-01|2015-04-01")
        self.assertEqual(parse_period("sales in 2008").period, "2008-01-01|2009-01-01")
        self.assertEqual(parse_period("sales on 3rd of November 2014").period, "2014-11-03|2014-11-04")
        self.assertEqual(parse_period("top 2500 customers").status, "none")                      # a count, not a year


if __name__ == "__main__":
    unittest.main()
