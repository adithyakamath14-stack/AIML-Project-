"""Correctness tests for src/query_templates.py: every template is compared with an INDEPENDENT pandas calculation from the CSV files
(not from the database), and the slot-checking rules are tested. Needs db/kirana.db and dataset/*.csv."""

import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import query_templates as qt  # noqa: E402
import sql_validator as sv  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
NOV = ("2011-11-01", "2011-12-01")
sales = returns = None


def setUpModule():
    global sales, returns
    types = {"Invoice": str, "StockCode": str}
    sales = pd.read_csv(os.path.join(ROOT, "dataset", "online_retail_cleaned.csv"), dtype=types)
    returns = pd.read_csv(os.path.join(ROOT, "dataset", "returns.csv"), dtype=types)
    for frame in (sales, returns):
        frame["code"] = frame.StockCode.str.upper()
        frame["money"] = frame.Quantity.abs() * frame.Price
        frame["units"] = frame.Quantity.abs()


def window(frame, start, end):
    return frame[(frame.InvoiceDate >= start) & (frame.InvoiceDate < end)]


def run(query_type, **slots):
    plan = qt.build_plan(query_type, **slots)
    return plan, qt.run_plan(plan)


class TestTemplatesAgainstPandas(unittest.TestCase):
    def test_total_revenue(self):
        _, res = run("total_revenue", period="|".join(NOV))
        revenue, units, invoices = res["total"]["rows"][0]
        part = window(sales, *NOV)
        self.assertAlmostEqual(revenue, part.money.sum(), places=1)
        self.assertEqual(units, part.units.sum())
        self.assertEqual(invoices, part.Invoice.nunique())

    def test_top_products_by_units_and_by_revenue(self):
        part = window(sales, *NOV).groupby("code").agg(units=("units", "sum"), money=("money", "sum"))
        _, res = run("top_products", period="|".join(NOV), top_n=5)
        self.assertEqual([r[0] for r in res["top"]["rows"]], part.sort_values("units", ascending=False).head(5).index.tolist())
        _, res = run("top_products", period="|".join(NOV), top_n=5, metric="revenue")
        self.assertEqual([r[0] for r in res["top"]["rows"]], part.sort_values("money", ascending=False).head(5).index.tolist())

    def test_product_sales_adds_both_spellings_of_the_code(self):
        # 85123A and 85123a are separate rows in the database; the question is about one product
        for start, end in [("2009-12-01", "2011-12-10"), NOV]:
            _, res = run("product_sales", product="85123A", period=f"{start}|{end}")
            units, revenue, invoices = res["sales"]["rows"][0]
            part = window(sales[sales.code == "85123A"], start, end)
            self.assertEqual(units, part.units.sum())
            self.assertAlmostEqual(revenue, part.money.sum(), places=1)
            self.assertEqual(invoices, part.Invoice.nunique())
        _, lower = run("product_sales", product="85123a")                         # the way a user might type it
        _, upper = run("product_sales", product="85123A")
        self.assertEqual(lower["sales"]["rows"], upper["sales"]["rows"])

    def test_product_with_no_sales_gives_zeros_not_an_error(self):
        _, res = run("product_sales", product="85123A", period="2015-01-01|2016-01-01")
        self.assertEqual(res["sales"]["rows"][0], (0, 0, 0))

    def test_slow_or_unsold(self):
        plan, res = run("slow_or_unsold_products")                                  # default: the last 90 days
        self.assertEqual((plan.start, plan.end), ("2011-09-11", "2011-12-10"))
        part = window(sales, plan.start, plan.end)
        connection = sv.connect_readonly()
        db_products = {row[0].upper() for row in connection.execute("SELECT stock_code FROM products")}
        connection.close()
        self.assertEqual(res["unsold_count"]["rows"][0][0], len(db_products - set(part.code)))
        per_product = part.groupby("code").units.sum().reset_index().sort_values(["units", "code"]).head(5)
        self.assertEqual([(r[0], r[2]) for r in res["slowest"]["rows"]], list(zip(per_product.code, per_product.units)))

    def test_sales_by_period(self):
        _, res = run("sales_by_period", period="2011-01-01|2012-01-01")             # default granularity: month
        months = window(sales, "2011-01-01", "2012-01-01").assign(m=lambda d: d.InvoiceDate.str[:7]).groupby("m").money.sum()
        self.assertEqual([r[0] for r in res["series"]["rows"]], months.index.tolist())
        for (label, revenue, _), expected in zip(res["series"]["rows"], months):
            self.assertAlmostEqual(revenue, expected, places=1)
        _, res = run("sales_by_period", period="2011-11-21|2011-11-28")            # default granularity: day
        days_with_sales = window(sales, "2011-11-21", "2011-11-28").InvoiceDate.str[:10].nunique()        # the shop has no Saturday sales, so 6 not 7
        self.assertEqual(len(res["series"]["rows"]), days_with_sales)
        _, res = run("sales_by_period", period="2011-11-01|2011-12-01", granularity="week")
        days = pd.to_datetime(window(sales, *NOV).InvoiceDate.str[:10])
        mondays = (days - pd.to_timedelta(days.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
        self.assertEqual([r[0] for r in res["series"]["rows"]], sorted(set(mondays)))

    def test_top_customers(self):
        part = window(sales.dropna(subset=["Customer ID"]), *NOV).groupby("Customer ID").money.sum().sort_values(ascending=False).head(5)
        _, res = run("top_customers", period="|".join(NOV))
        self.assertEqual([r[0] for r in res["top"]["rows"]], [int(c) for c in part.index])
        for row, expected in zip(res["top"]["rows"], part):
            self.assertAlmostEqual(row[1], expected, places=1)

    def test_returns_summary(self):
        _, res = run("returns_summary", period="|".join(NOV))
        lines, units, value, invoices = res["returns"]["rows"][0]
        part = window(returns, *NOV)
        self.assertEqual((lines, units, invoices), (len(part), part.units.sum(), part.Invoice.nunique()))
        self.assertAlmostEqual(value, part.money.sum(), places=1)

    def test_a_period_outside_the_data_gives_zeros(self):
        _, res = run("returns_summary", period="2015-01-01|2016-01-01")
        self.assertEqual(res["returns"]["rows"][0], (0, 0, 0, 0))
        _, res = run("total_revenue", period="2015-01-01|2016-01-01")
        self.assertEqual(res["total"]["rows"][0], (0, 0, 0))


class TestSlotChecksAndDefaults(unittest.TestCase):
    def test_defaults_are_reported(self):
        plan = qt.build_plan("top_products")
        self.assertEqual((plan.top_n, plan.metric, plan.start, plan.end), (5, "units", "2009-12-01", "2011-12-10"))
        self.assertEqual(plan.defaults_used, ["period: all data", "top_n: 5", "metric: units"])
        self.assertEqual(qt.build_plan("slow_or_unsold_products").defaults_used[0], "period: the last 90 days")

    def test_granularity_default_depends_on_period_length(self):
        self.assertEqual(qt.build_plan("sales_by_period", period="2011-11-01|2011-12-01").granularity, "day")        # 30 days
        self.assertEqual(qt.build_plan("sales_by_period", period="2011-10-01|2011-12-01").granularity, "month")      # 61 days

    def test_top_n_is_capped_and_odd_values_refused(self):
        self.assertEqual(qt.build_plan("top_customers", top_n=50).top_n, 20)
        self.assertEqual(qt.build_plan("top_customers", top_n="7").top_n, 7)
        for bad in ["5; DROP", -1, "abc", 2.5, True]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    qt.build_plan("top_customers", top_n=bad)

    def test_product_sales_needs_a_product(self):
        with self.assertRaises(qt.MissingSlot):
            qt.build_plan("product_sales")
        with self.assertRaises(qt.MissingSlot):
            qt.run_query_type("product_sales", {"product": None, "product_status": "ambiguous"})

    def test_period_labels(self):
        self.assertEqual(qt.describe_period("2011-11-01", "2011-12-01"), "November 2011")
        self.assertEqual(qt.describe_period("2011-01-01", "2012-01-01"), "2011")
        self.assertEqual(qt.describe_period("2011-12-08", "2011-12-09"), "8 Dec 2011")
        self.assertEqual(qt.describe_period("2011-10-01", "2011-10-16"), "1 Oct 2011 to 15 Oct 2011")

    def test_every_template_passes_the_validator(self):
        for query_type in qt.QUERY_TYPES:
            plan = qt.build_plan(query_type, product="85123A")
            for name, query in plan.queries.items():
                with self.subTest(query_type=query_type, name=name):
                    result = sv.validate(query.sql, query.params)
                    self.assertTrue(result.ok, result.reason)
        for granularity in ("day", "week", "month"):
            query = qt.build_plan("sales_by_period", granularity=granularity).queries["series"]
            self.assertTrue(sv.validate(query.sql, query.params).ok)

    def test_the_sql_never_contains_user_text(self):
        plan = qt.build_plan("product_sales", product="85123A", period="2011-11-01|2011-12-01")
        for query in plan.queries.values():
            self.assertNotIn("85123", query.sql)
            self.assertNotIn("2011", query.sql)


if __name__ == "__main__":
    unittest.main()
