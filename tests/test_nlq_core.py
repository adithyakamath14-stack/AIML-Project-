"""Tests for Phase 3 of "Ask Your Shop". A fake LLM is used, so no key and no internet are needed."""

import hashlib
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import csv_import  # noqa: E402
from nlq import answer, engine, sql_guard  # noqa: E402
from nlq import schema_catalog as sc  # noqa: E402
from nlq.llm_client import GeminiClient, LLMBadReply, LLMUnavailable  # noqa: E402
from nlq.schemas import ColumnChoice, SQLAnswer, TableChoice  # noqa: E402

CSV = ("Bill,Date,Item,Qty,Rate\n"
       "B1,2025-01-05,Red Label Tea,2,140\n"
       "B2,2025-02-09,Tata Salt,5,28\n"
       "B3,2025-02-10,Tata Salt,3,28\n")
MAPPING = {"invoice": "Bill", "date": "Date", "product": "Item", "quantity": "Qty", "price": "Rate"}
GOOD_SQL = ("SELECT p.description AS product, SUM(s.quantity) AS units FROM sales AS s JOIN products AS p ON p.stock_code = s.stock_code "
            "GROUP BY p.description ORDER BY units DESC")


class FakeLLM:
    """Returns prepared replies in order and remembers every prompt it was given."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def generate(self, instructions, prompt, shape, temperature=0.0):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        assert isinstance(reply, shape), f"expected {shape.__name__}"
        return reply


def tables(*names, answerable=True):
    return TableChoice(answerable=answerable, reason="test reason", tables=list(names))


def columns(*names):
    return ColumnChoice(columns=list(names), ambiguous_terms=[])


def sql(text):
    return SQLAnswer(sql=text, assumptions=["units, not money"], date_range="all dates", result_kind="table")


class OwnerDatabase(unittest.TestCase):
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
        cls.folder.cleanup()

    def fingerprint(self):
        with open(self.db, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()


class TestGuard(OwnerDatabase):
    def test_normal_queries_run(self):
        for text in (GOOD_SQL,
                     "SELECT strftime('%Y-%m', invoice_date) AS month, ROUND(SUM(revenue), 2) AS revenue FROM sales_revenue GROUP BY month",
                     "WITH totals AS (SELECT stock_code, SUM(quantity) AS units FROM sales GROUP BY stock_code) SELECT MAX(units) AS most FROM totals",
                     "SELECT description FROM products WHERE UPPER(description) LIKE '%SALT%';",
                     "SELECT COUNT(*) AS n FROM products WHERE stock_code NOT IN (SELECT stock_code FROM returns)",
                     "SELECT product, units FROM (SELECT stock_code AS product, SUM(quantity) AS units FROM sales GROUP BY stock_code) AS t ORDER BY units"):
            sql_guard.run(text, self.db)

    def test_a_limit_is_added_only_when_missing(self):
        self.assertTrue(sql_guard.check("SELECT description FROM products").endswith("LIMIT 200"))
        self.assertEqual(sql_guard.check("SELECT description FROM products LIMIT 3"), "SELECT description FROM products LIMIT 3")

    def test_hostile_or_wrong_queries_are_refused(self):
        before = self.fingerprint()
        for text in ("DELETE FROM sales", "UPDATE sales SET quantity = 1", "DROP TABLE sales", "INSERT INTO products VALUES ('a', 'b')",
                     "SELECT 1; DELETE FROM sales", "ATTACH DATABASE 'x.db' AS x", "PRAGMA table_info(sales)", "SELECT name FROM sqlite_master",
                     "SELECT password_hash FROM users", "SELECT * FROM products", "SELECT description FROM main.products",
                     "SELECT description FROM products -- hide", "SELECT load_extension('x')", "SELECT randomblob(10) AS x FROM products",
                     "SELECT description FROM products, sales", "SELECT date('now') AS d", "SELECT CURRENT_DATE AS d",
                     "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT x FROM c",
                     "WITH t AS (SELECT stock_code FROM products) DELETE FROM sales", "", "not sql at all"):
            with self.subTest(text=text), self.assertRaises(sql_guard.UnsafeSQL):
                sql_guard.run(text, self.db)
        self.assertEqual(self.fingerprint(), before)

    def test_database_layers_hold_without_the_text_check(self):
        before = self.fingerprint()
        for text in ("DELETE FROM sales", "DROP TABLE products", "SELECT name FROM sqlite_master", "SELECT randomblob(10)",
                     "SELECT 1; DELETE FROM sales", "ATTACH DATABASE ':memory:' AS x", "CREATE TABLE t (x)"):
            with self.subTest(text=text), self.assertRaises(sql_guard.UnsafeSQL):
                sql_guard.run(text, self.db, checked=False)
        self.assertEqual(self.fingerprint(), before)

    def test_a_slow_query_is_stopped(self):
        endless = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c"
        with self.assertRaises(sql_guard.UnsafeSQL):                      # the authorizer refuses recursion before the time limit is needed
            sql_guard.run(endless, self.db, timeout=0.2, checked=False)


class TestEngine(OwnerDatabase):
    PLAIN = engine.MODES["plain"]                      # Phase 3 behaviour; clarification is tested in test_nlq_clarify.py

    def test_full_answer(self):
        llm = FakeLLM(tables("sales", "products"), columns("sales.quantity", "products.description", "sales.made_up"), sql(GOOD_SQL))
        result = engine.ask("what sold most?", self.db, "₹", llm, settings=self.PLAIN)
        self.assertEqual(result.kind, "answer")
        self.assertEqual(result.rows[0], ["Tata Salt", 8])
        self.assertEqual(result.linked_columns, ["products.description", "sales.quantity"])      # the invented column was dropped
        self.assertIn("8", result.message)
        self.assertEqual(len(llm.prompts), 3)                                                     # nothing is sent after the query runs

    def test_unanswerable_question_stops_before_sql(self):
        llm = FakeLLM(tables(answerable=False))
        result = engine.ask("how much stock is left?", self.db, "₹", llm, settings=self.PLAIN)
        self.assertEqual((result.kind, result.sql, len(llm.prompts)), ("abstain", "", 1))

    def test_invented_tables_become_abstain(self):
        result = engine.ask("show suppliers", self.db, "₹", FakeLLM(tables("suppliers")), settings=self.PLAIN)
        self.assertEqual(result.kind, "abstain")

    def test_unsafe_sql_from_the_model_never_runs(self):
        before = self.fingerprint()
        llm = FakeLLM(tables("sales"), columns("sales.quantity"), sql("DELETE FROM sales"))
        result = engine.ask("remove everything please", self.db, "₹", llm, settings=self.PLAIN)
        self.assertEqual((result.kind, result.sql), ("abstain", ""))
        self.assertEqual(self.fingerprint(), before)

    def test_provider_problems(self):
        self.assertEqual(engine.ask("units?", self.db, "₹", FakeLLM(LLMBadReply("bad")), settings=self.PLAIN).kind, "abstain")
        self.assertEqual(engine.ask("   ", self.db, "₹", FakeLLM()).kind, "abstain")


class TestClientAndAnswer(unittest.TestCase):
    def test_reply_is_retried_once_then_rejected(self):
        client = GeminiClient(api_key="test-key")
        replies = ["not json", '{"columns": [], "ambiguous_terms": []}']
        client._send = lambda *args: replies.pop(0)
        self.assertEqual(client.generate("i", "p", ColumnChoice).columns, [])
        client._send = lambda *args: "{}"
        with self.assertRaises(LLMBadReply):
            client.generate("i", "p", ColumnChoice)

    def test_no_key_means_unavailable(self):
        client = GeminiClient(api_key="x")
        client._key = None
        with self.assertRaises(LLMUnavailable):
            client.generate("i", "p", ColumnChoice)

    def test_sentences(self):
        self.assertIn("no matching", answer.sentence(["revenue"], [(None,)], "£"))
        self.assertIn("£1,234.50", answer.sentence(["revenue"], [(1234.5,)], "£"))
        self.assertIn("customer id: 12346", answer.sentence(["customer_id"], [(12346,)], "£"))


if __name__ == "__main__":
    unittest.main()
