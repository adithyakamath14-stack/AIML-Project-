"""Tests for src/pipeline.py. The two checks that matter most: the live feature code gives EXACTLY the stored Day 16 feature table, and the Stage 2 rule
gives EXACTLY the stored Day 19 out-of-fold predictions. Needs the stored result tables, db/kirana.db and the saved models."""

import json
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import pipeline as pl  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def path(*parts):
    return os.path.join(ROOT, *parts)


class TestLiveFeaturesEqualStoredTable(unittest.TestCase):
    def test_all_612_development_questions(self):
        table = pd.read_csv(path("data", "results", "deferral_features.csv"), dtype={"id": str})
        oof = pd.read_csv(path("data", "results", "cv_oof_predictions.csv"), dtype={"id": str})
        calibrated = pd.read_csv(path("data", "results", "cv_oof_calibrated_probabilities.csv"), dtype={"id": str})
        sigmoid = calibrated[(calibrated.model == "B2") & (calibrated.method == "sigmoid")].set_index("id").loc[oof.id]
        questions = pd.read_csv(path("data", "questions.csv"), dtype=str, keep_default_na=False).set_index("id").question
        with open(path("data", "results", "deferral_feature_groups.json"), encoding="utf-8") as handle:
            wanted = json.load(handle)["default_feature_set"]
        worst = 0.0
        for i, row in oof.iterrows():
            feats = pl.route_features(questions[row.id], [row[f"proba_B1_{c}"] for c in pl.CLASSES], [row[f"proba_B2_{c}"] for c in pl.CLASSES],
                                      [row[f"proba_C_{c}"] for c in pl.CLASSES], sigmoid.loc[row.id, [f"p_{c}" for c in pl.CLASSES]].to_numpy())
            stored = table.loc[i, wanted].to_numpy(dtype=float)
            live = np.array([feats[name] for name in wanted], dtype=float)
            worst = max(worst, float(np.abs(stored - live).max()))
            self.assertEqual(table.loc[i, "id"], row.id)
        self.assertLess(worst, 1e-9)


class TestStage2Rule(unittest.TestCase):
    def test_rule_reproduces_the_stored_out_of_fold_predictions(self):
        s2 = pd.read_csv(path("data", "results", "stage2_oof_predictions.csv"), dtype={"id": str})
        from product_matcher import ProductMatcher
        matcher = ProductMatcher()
        differs = 0
        for r in s2.itertuples():
            status = matcher.match(r.question).status
            chosen = pl.choose_query_type([getattr(r, f"proba_B2_{t}") for t in pl.TYPES], status)
            if chosen != r.pred_B2P:
                differs += 1
                self.assertEqual(status, "ambiguous", "only the documented 'ambiguous product' extension may differ from S2-B2P")
        self.assertLessEqual(differs, 3)

    def test_constraint_cases(self):
        flat = np.ones(len(pl.TYPES)) / len(pl.TYPES)
        self.assertEqual(pl.choose_query_type(flat, "found"), "product_sales")
        self.assertEqual(pl.choose_query_type(flat, "ambiguous"), "product_sales")
        favours_product = np.zeros(len(pl.TYPES))
        favours_product[pl.TYPES.index("product_sales")], favours_product[pl.TYPES.index("total_revenue")] = 0.9, 0.05
        self.assertEqual(pl.choose_query_type(favours_product, "none"), "total_revenue")        # product_sales is not allowed without a product


class TestPipelineBehaviour(unittest.TestCase):
    """Uses Stage 1 numbers that are handed in, so no embedding model is loaded."""

    @classmethod
    def setUpClass(cls):
        cls.p = pl.Pipeline("D")
        cls.p._stage2 = None

    def run_sql(self, question, risk=0.1):
        return self.p.run(question, stage1=pl.Stage1.from_stored("SQL", risk, risk), type_probabilities=None)

    def test_a_sql_question_runs_and_reports_its_defaults(self):
        r = self.run_sql("What are my top 3 selling products last month?")
        self.assertEqual((r.outcome, r.query_type), ("sql_answered", "top_products"))
        self.assertEqual(len(r.results["top"]["rows"]), 3)
        self.assertEqual(r.plan.period_label, "November 2011")
        self.assertEqual(r.plan.metric, "units")
        self.assertEqual(r.plan.defaults_used, ["metric: units"])      # "top 3" and "last month" were stated; units or money was not (Day 22: stated flags)

    def test_high_risk_defers_and_nothing_runs(self):
        r = self.p.run("What are my top 3 selling products last month?", stage1=pl.Stage1.from_stored("SQL", 0.9, 0.9))
        self.assertEqual(r.outcome, "deferred")
        self.assertEqual(r.results, {})

    def test_deferral_none_never_defers(self):
        none = pl.Pipeline("none")
        r = none.run("total revenue in November 2011", stage1=pl.Stage1.from_stored("SQL", 0.99, 0.99))
        self.assertEqual(r.outcome, "sql_answered")

    def test_the_two_deferral_methods_use_their_own_risk(self):
        s1 = pl.Stage1.from_stored("SQL", 0.9, 0.1)                          # D is worried, the ordinary baseline is not
        self.assertEqual(pl.Pipeline("D").run("total revenue in November 2011", stage1=s1).outcome, "deferred")
        self.assertEqual(pl.Pipeline("baseline").run("total revenue in November 2011", stage1=s1).outcome, "sql_answered")

    def test_general_and_clarify_routes_do_not_touch_the_database(self):
        for route in ("GENERAL", "CLARIFY"):
            r = self.p.run("anything", stage1=pl.Stage1.from_stored(route, 0.1, 0.1))
            self.assertEqual((r.outcome, r.results, r.plan), (route.lower(), {}, None))

    def test_unsupported_period_asks_instead_of_using_a_default(self):
        r = self.run_sql("total sales during Diwali")
        self.assertEqual(r.outcome, "needs_period")
        self.assertEqual(r.results, {})

    def test_without_a_product_the_type_is_never_product_sales(self):
        only_product_sales = np.zeros(len(pl.TYPES))
        only_product_sales[pl.TYPES.index("product_sales")] = 1.0
        r = self.p.run("how many did it sell", stage1=pl.Stage1.from_stored("SQL", 0.1, 0.1), type_probabilities=only_product_sales)
        self.assertNotEqual(r.query_type, "product_sales")                       # no product found, so product_sales is masked (S2-B2P rule)

    def test_a_product_named_twice_over_asks_which_one(self):
        # "paper chain kit" is the start of two different products, so the matcher answers "ambiguous" (none of the 765 dataset questions does this)
        question = "how many paper chain kits did we sell"
        r = self.run_sql(question)
        self.assertEqual(r.slots.product_status, "ambiguous")
        self.assertEqual((r.query_type, r.outcome), ("product_sales", "needs_product"))
        self.assertEqual(r.results, {})

    def test_a_year_outside_the_data_gives_zeros_not_all_time_revenue(self):
        r = self.run_sql("total revenue for 2015")
        self.assertEqual(r.outcome, "sql_answered")
        self.assertEqual(r.plan.period_label, "2015")
        self.assertEqual(r.results["total"]["rows"][0], (0, 0, 0))
        self.assertEqual(r.plan.defaults_used, [])

    def test_the_default_thresholds_are_the_documented_provisional_ones(self):
        self.assertEqual(pl.PROVISIONAL_THRESHOLDS, {"D": 0.51, "baseline": 0.43})
        risk = pd.read_csv(path("data", "results", "deferral_oof_risk.csv"))
        for name, t in pl.PROVISIONAL_THRESHOLDS.items():
            self.assertEqual(int((risk[f"risk_{name}"] <= t).sum()), 551)         # 90% of 612


if __name__ == "__main__":
    unittest.main()
