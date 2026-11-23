"""Tests for src/sql_validator.py. The full injection table is src/safety_tests.py (it writes docs/safety_tests.md); the last test runs it."""

import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import sql_validator as sv  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


class TestValidator(unittest.TestCase):
    def refused(self, sql, params=()):
        self.assertFalse(sv.validate(sql, params).ok, sql)

    def test_accepts_a_plain_bounded_select(self):
        self.assertTrue(sv.validate("SELECT COUNT(*) FROM sales WHERE invoice_date >= ? LIMIT 1", ("2011-01-01",)).ok)
        self.assertTrue(sv.validate("SELECT s.stock_code, SUM(s.quantity) AS units FROM sales s JOIN products p ON p.stock_code = s.stock_code "
                                    "GROUP BY s.stock_code ORDER BY units DESC LIMIT 5").ok)

    def test_refuses_writes_and_admin_statements(self):
        for sql in ["DROP TABLE sales", "DELETE FROM sales", "UPDATE sales SET quantity = 0", "INSERT INTO sales (invoice) VALUES ('x')",
                    "CREATE TABLE t (a TEXT)", "ATTACH DATABASE 'x.db' AS x", "PRAGMA writable_schema = 1", "VACUUM INTO 'x.db'"]:
            with self.subTest(sql=sql):
                self.refused(sql)

    def test_refuses_chaining_and_comments(self):
        self.refused("SELECT 1 FROM sales LIMIT 1; DROP TABLE sales")
        self.refused("SELECT COUNT(*) FROM sales LIMIT 1 -- hidden")
        self.refused("SELECT COUNT(*) /* x */ FROM sales LIMIT 1")

    def test_refuses_unknown_tables_columns_and_functions(self):
        self.refused("SELECT name FROM sqlite_master LIMIT 1")
        self.refused("SELECT profit FROM sales LIMIT 1")
        self.refused("SELECT load_extension('x') FROM sales LIMIT 1")
        self.refused("SELECT randomblob(1000000000) FROM sales LIMIT 1")

    def test_requires_a_sensible_limit(self):
        self.refused("SELECT stock_code FROM sales")
        self.refused("SELECT stock_code FROM sales LIMIT 100000")
        self.refused("SELECT stock_code FROM sales LIMIT 0")

    def test_refuses_expensive_shapes(self):
        self.refused("SELECT COUNT(*) FROM sales a, sales b LIMIT 1")
        self.refused("SELECT COUNT(*) FROM sales a CROSS JOIN sales b LIMIT 1")
        self.refused("SELECT stock_code FROM sales UNION SELECT stock_code FROM returns LIMIT 1")
        self.refused("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT x FROM c LIMIT 5")

    def test_values_must_be_bound(self):
        self.refused("SELECT COUNT(*) FROM sales WHERE stock_code = '85123A' LIMIT 1")
        self.refused("SELECT COUNT(*) FROM sales WHERE invoice_date >= ? LIMIT 1", ())
        self.refused("SELECT COUNT(*) FROM sales WHERE invoice_date >= ? LIMIT 1", ("a", "b"))
        self.refused("SELECT COUNT(*) FROM sales WHERE invoice_date >= ? LIMIT 1", (b"x",))


class TestEngine(unittest.TestCase):
    def test_a_read_works_and_a_write_does_not_even_without_the_validator(self):
        columns, rows = sv.execute_safely("SELECT COUNT(*) AS n FROM products LIMIT 1")
        self.assertEqual(columns, ["n"])
        self.assertGreater(rows[0][0], 1000)
        with self.assertRaises(sv.UnsafeSQL):
            sv.execute_safely("DELETE FROM products", check=False)

    def test_a_slow_query_is_stopped(self):
        with self.assertRaises(sv.QueryTimeout):
            sv.execute_safely("SELECT COUNT(*) FROM sales a JOIN sales b ON a.stock_code = b.stock_code LIMIT 1", check=False, timeout=0.5)

    def test_at_most_max_rows_come_back(self):
        _, rows = sv.execute_safely("SELECT invoice FROM sales LIMIT 1000")
        self.assertLessEqual(len(rows), sv.MAX_ROWS)


class TestInjectionTable(unittest.TestCase):
    def test_the_full_table_passes_and_the_database_is_unchanged(self):
        result = subprocess.run([sys.executable, os.path.join(ROOT, "src", "safety_tests.py")], cwd=ROOT, capture_output=True, text=True, timeout=600)
        self.assertEqual(result.returncode, 0, result.stdout[-2000:])


if __name__ == "__main__":
    unittest.main()
