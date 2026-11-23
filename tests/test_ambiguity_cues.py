"""
Unit tests for src/ambiguity_cues.py. Written BEFORE the module, from the labelling rules in docs/annotation_guidelines.md
(rules 6 and 7: vague words and unresolved pronouns make a question ambiguous; "best selling" does not).

Run from the project root:   python -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ambiguity_cues import ambiguity_features        # noqa: E402


class TestVagueWords(unittest.TestCase):
    def test_vague_questions_have_a_vague_term(self):
        for question in ("Show me the best one", "Which products are doing well?", "Is business good?", "Show me the important products",
                         "Kaun sa maal accha chal raha hai?", "Olle grahakaru yaaru?", "Which one is better?"):
            with self.subTest(question=question):
                self.assertGreaterEqual(ambiguity_features(question)["ambig_n_vague"], 1)

    def test_vague_time_words(self):
        for question in ("How are my sales going recently?", "Haal mein bikri kaisi chal rahi hai?", "Which items sold well lately?"):
            with self.subTest(question=question):
                self.assertEqual(ambiguity_features(question)["ambig_vague_time"], 1)

    def test_best_selling_is_not_vague(self):
        # the guidelines: "best selling" means by units, so it is answerable
        for question in ("What are my best selling items?", "Show top 10 best sellers", "Who sold the most?"):
            with self.subTest(question=question):
                self.assertEqual(ambiguity_features(question)["ambig_n_vague"], 0)


class TestUnresolvedReferences(unittest.TestCase):
    def test_pronouns_with_no_earlier_conversation(self):
        for question in ("How many did it sell?", "Wo kitna bika?", "What about the previous one?", "What about last time?", "Adu eshtu maaraata aaytu?"):
            with self.subTest(question=question):
                self.assertGreaterEqual(ambiguity_features(question)["ambig_n_unresolved_ref"], 1)

    def test_a_long_question_with_it_is_not_flagged(self):
        self.assertEqual(ambiguity_features("Is it better to give discounts or free gifts to regular customers?")["ambig_n_unresolved_ref"], 0)


class TestClearQuestionsHaveNoCues(unittest.TestCase):
    def test_no_ambiguity_cues(self):
        for question in ("What are my top 5 selling products last month?", "Total revenue for November 2011",
                         "How many units of item code 22423 sold in 2011?", "Which items are not selling?"):
            with self.subTest(question=question):
                f = ambiguity_features(question)
                self.assertEqual(f["ambig_n_vague"], 0, f)
                self.assertEqual(f["ambig_n_unresolved_ref"], 0, f)
                self.assertEqual(f["ambig_vague_time"], 0, f)
                self.assertEqual(f["ambig_tell_me_about"], 0, f)
                self.assertEqual(f["ambig_no_entity_or_metric"], 0, f)


class TestShortAndBareQuestions(unittest.TestCase):
    def test_bare_questions(self):
        for question in ("How much?", "Kitna?", "Which one?"):
            with self.subTest(question=question):
                f = ambiguity_features(question)
                self.assertEqual(f["ambig_bare_question"], 1, f)
                self.assertEqual(f["ambig_very_short"], 1, f)

    def test_a_greeting_is_short_but_not_a_bare_question(self):
        f = ambiguity_features("Hello")
        self.assertEqual(f["ambig_very_short"], 1)
        self.assertEqual(f["ambig_bare_question"], 0)

    def test_tell_me_about(self):
        self.assertEqual(ambiguity_features("Tell me about my customers")["ambig_tell_me_about"], 1)
        self.assertEqual(ambiguity_features("Nanna vastugala bagge heli")["ambig_tell_me_about"], 1)


class TestNoEntityOrMetric(unittest.TestCase):
    def test_nothing_the_database_knows(self):
        self.assertEqual(ambiguity_features("Show me the best one")["ambig_no_entity_or_metric"], 1)
        self.assertEqual(ambiguity_features("What is a reorder point?")["ambig_no_entity_or_metric"], 1)

    def test_a_database_word_is_present(self):
        self.assertEqual(ambiguity_features("Show sales by country")["ambig_no_entity_or_metric"], 0)


class TestRobustness(unittest.TestCase):
    def test_odd_inputs_never_crash_and_give_numbers(self):
        for text in ("", "   ", "?!?!", "12345", "ಕನ್ನಡ ಪ್ರಶ್ನೆ", "x" * 500, "SELECT * FROM sales; DROP TABLE sales"):
            with self.subTest(text=text[:30]):
                f = ambiguity_features(text)
                self.assertTrue(all(isinstance(v, (int, float)) for v in f.values()), f)

    def test_deterministic(self):
        self.assertEqual(ambiguity_features("How many did it sell?"), ambiguity_features("How many did it sell?"))


if __name__ == "__main__":
    unittest.main()
