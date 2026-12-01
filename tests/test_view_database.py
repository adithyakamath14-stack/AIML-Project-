"""Tests for the terminal menu on the activity database (src/view_database.py). Uses a temporary app folder."""

import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import view_database as vd  # noqa: E402
from app_store import Store  # noqa: E402


class TestMenu(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patcher = patch.dict(os.environ, {"STOCKQL_APP_DIR": self.folder.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        store = Store()
        self.shop = store.create_user("menu-shop@test.com", "correct-horse", "Menu Shop")
        store.create_user("menu-admin@test.com", "admin-password", "Administrator", "admin")
        store.log(self.shop, "signup", "Created an owner account")
        store.log(self.shop, "login_failed", "Failed login")
        store.log(self.shop, "question", "total sales", {"kind": "refuse", "message": "I cannot say"})
        store.log(self.shop, "query_run", "Total sales", {"question": "total sales", "headline": "₹100", "sql": [{"sql": "SELECT 1"}]})
        store.save_dataset(self.shop, "shop.csv", "x.db", {"rows_sales": 4, "rows_returns": 1, "rows_products": 2, "date_min": "2025-01-01", "date_max": "2025-02-01"})
        self.connection = vd.connect()
        self.addCleanup(self.connection.close)

    def output(self, number, *answers):
        replies = list(answers)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            vd.show(self.connection, number, ask=lambda prompt: replies.pop(0))
        return out.getvalue()

    def test_every_option_runs_and_hides_private_data(self):
        self.assertEqual(len(vd.OPTIONS), 15)
        for number, (title, _, needs) in enumerate(vd.OPTIONS, 1):
            text = self.output(number, str(self.shop) if needs == "shop" else "sales")
            self.assertIn(title, text)
            for secret in ("scrypt$", "password_hash", "token_hash", "menu-admin@test.com"):
                self.assertNotIn(secret, text, title)

    def test_results(self):
        number = {title: i for i, (title, _, _) in enumerate(vd.OPTIONS, 1)}
        self.assertIn("Menu Shop", self.output(number["All shops"]))
        self.assertIn("I cannot say", self.output(number["Questions that were refused or not understood"]))
        self.assertIn("₹100", self.output(number["Latest answers given"]))
        self.assertIn("SELECT 1", self.output(number["SQL queries that were run"]))
        self.assertIn("menu-shop@test.com", self.output(number["Failed logins"]))
        self.assertIn("shop.csv", self.output(number["Uploaded datasets"]))
        self.assertIn("Nothing to show.", self.output(number["Errors"]))

    def test_wrong_input_is_handled(self):
        self.assertIn("not in the list", self.output(5, "999"))
        self.assertIn("No word", self.output(15, "  "))
        self.assertIn("Nothing to show.", self.output(15, "' OR 1=1 --"))

    def test_the_database_cannot_be_changed(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.connection.execute("DELETE FROM events")


if __name__ == "__main__":
    unittest.main()
