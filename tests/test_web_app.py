"""Tests for the web app backend: accounts, roles, private data per owner, CSV import, the three suggestions and read-only safety.
Uses a temporary folder for all app data and hands in Stage 1 numbers, so the embedding model is not loaded and the real data is not touched."""

import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

TEMP = tempfile.mkdtemp(prefix="stockql_test_")
os.environ["STOCKQL_APP_DIR"] = TEMP
os.environ["STOCKQL_SKIP_PRELOAD"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import csv_import  # noqa: E402
import pipeline as pl  # noqa: E402
from app_store import Store  # noqa: E402

api.ready.set()                                                              # these tests hand in Stage 1, so no model needs to load

CSV ="""Bill No,Sale Date,Item Name,Qty,Rate,Customer
B1,15/03/2024,Tata Salt 1kg,10,"Rs 28.00",Ramesh
B1,15/03/2024,Parle G Biscuit,20,10,Ramesh
B2,16/03/2024,Tata Salt 1kg,5,28,Suresh
B3,02/04/2024,Amul Butter 100g,4,60,
B4,03/04/2024,Tata Salt 1kg,-2,28,Suresh
B5,not a date,Parle G Biscuit,3,10,Ramesh
B6,04/04/2024,Parle G Biscuit,1.5,10,Ramesh
B7,05/04/2024,Amul Butter 100g,2,0,Ramesh
"""
MAPPING = {"date": "Sale Date", "product": "Item Name", "quantity": "Qty", "price": "Rate", "invoice": "Bill No", "customer": "Customer"}


def stage1(route, risk=0.05):
    return lambda question: pl.Stage1(route, {"CLARIFY": 0.1, "GENERAL": 0.1, "SQL": 0.8}, {"D": risk, "baseline": risk})


def set_router(route, risk=0.05):
    api.assistant.pipeline.stage1 = stage1(route, risk)


def owner(email):
    client = TestClient(api.app)
    response = client.post("/api/auth/signup", json={"email": email, "password": "correct-horse", "shop_name": email.split("@")[0]})
    assert response.status_code == 200, response.text
    return client


def upload(client, text=CSV, mapping=MAPPING):
    response = client.post("/api/owner/upload", files={"file": ("shop.csv", text.encode(), "text/csv")})
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    confirm = client.post(f"/api/owner/upload/{token}/confirm", json={"mapping": mapping, "day_first": True})
    assert confirm.status_code == 200, confirm.text
    return confirm.json()["dataset"]


def tearDownModule():
    shutil.rmtree(TEMP, ignore_errors=True)


class TestAccountsAndRoles(unittest.TestCase):
    def test_passwords_are_not_stored_in_plain_text(self):
        owner("hash@test.com")
        connection = sqlite3.connect(os.path.join(TEMP, "app.db"))
        stored = connection.execute("SELECT password_hash FROM users WHERE email = 'hash@test.com'").fetchone()[0]
        connection.close()
        self.assertNotIn("correct-horse", stored)
        self.assertTrue(stored.startswith("scrypt$"))

    def test_nobody_can_sign_up_as_admin(self):
        client = TestClient(api.app)
        response = client.post("/api/auth/signup", json={"email": "sneaky@test.com", "password": "correct-horse", "shop_name": "x", "role": "admin"})
        self.assertEqual(response.json()["role"], "owner")
        self.assertEqual(client.get("/api/admin/overview").status_code, 403)

    def test_login_required_and_wrong_password_refused(self):
        client = TestClient(api.app)
        self.assertEqual(client.get("/api/owner/dataset").status_code, 401)
        self.assertEqual(client.get("/api/admin/overview").status_code, 401)
        owner("login@test.com")
        self.assertEqual(client.post("/api/auth/login", json={"email": "login@test.com", "password": "wrong-password"}).status_code, 401)
        self.assertEqual(client.post("/api/auth/login", json={"email": "login@test.com", "password": "correct-horse"}).status_code, 200)
        client.post("/api/auth/logout")
        self.assertEqual(client.get("/api/auth/me").status_code, 401)

    def test_shop_and_admin_logins_are_separate(self):
        owner("portal-owner@test.com")
        Store().create_user("portal-admin@test.com", "admin-password", "Administrator", "admin")
        shop_at_admin = TestClient(api.app)
        response = shop_at_admin.post("/api/auth/login", json={"email": "portal-owner@test.com", "password": "correct-horse", "portal": "admin"})
        self.assertEqual(response.status_code, 403)
        self.assertIn("Shop login", response.json()["detail"])
        self.assertEqual(shop_at_admin.get("/api/auth/me").status_code, 401)
        admin_at_shop = TestClient(api.app)
        response = admin_at_shop.post("/api/auth/login", json={"email": "portal-admin@test.com", "password": "admin-password", "portal": "owner"})
        self.assertEqual(response.status_code, 403)
        self.assertIn("Admin login", response.json()["detail"])
        self.assertEqual(admin_at_shop.get("/api/auth/me").status_code, 401)
        self.assertEqual(admin_at_shop.post("/api/auth/login", json={"email": "portal-admin@test.com", "password": "admin-password", "portal": "admin"}).json()["role"], "admin")

    def test_account_locks_after_five_failures(self):
        owner("lock@test.com")
        client = TestClient(api.app)
        for _ in range(5):
            client.post("/api/auth/login", json={"email": "lock@test.com", "password": "wrong-password"})
        self.assertEqual(client.post("/api/auth/login", json={"email": "lock@test.com", "password": "correct-horse"}).status_code, 401)

    def test_admin_sees_activity_answers_and_data_but_owner_cannot(self):
        set_router("SQL")
        client = owner("seen@test.com")
        upload(client)
        client.post("/api/owner/ask", json={"question": "total revenue in March 2024"})
        Store().create_user("boss@test.com", "admin-password", "Administrator", "admin")
        admin = TestClient(api.app)
        self.assertEqual(admin.post("/api/auth/login", json={"email": "boss@test.com", "password": "admin-password"}).json()["role"], "admin")
        owners = admin.get("/api/admin/overview").json()["owners"]
        target = next(o for o in owners if o["email"] == "seen@test.com")
        events = admin.get(f"/api/admin/activity?user_id={target['id']}").json()["events"]
        self.assertTrue(any(e["kind"] == "question" for e in events))
        self.assertTrue(any(e["kind"] == "query_run" and e["detail"]["sql"] for e in events))
        self.assertGreater(len(admin.get(f"/api/admin/owners/{target['id']}/data").json()["rows"]), 0)
        self.assertEqual(client.get(f"/api/admin/owners/{target['id']}/data").status_code, 403)
        self.assertEqual(admin.post("/api/owner/ask", json={"question": "hello"}).status_code, 403)


class TestAdminActivityAndData(unittest.TestCase):
    def admin(self, email):
        Store().create_user(email, "admin-password", "Administrator", "admin")
        client = TestClient(api.app)
        client.post("/api/auth/login", json={"email": email, "password": "admin-password"})
        return client

    def test_new_owners_are_listed_with_their_joining_date(self):
        admin = self.admin("joined-admin@test.com")
        before = admin.get("/api/admin/overview").json()["counts"]["new_owners"]
        owner("joined@test.com")
        overview = admin.get("/api/admin/overview").json()
        self.assertEqual(overview["counts"]["new_owners"], before + 1)
        self.assertTrue(next(o for o in overview["owners"] if o["email"] == "joined@test.com")["created_at"])

    def test_old_accounts_do_not_count_as_new(self):
        owner("veteran@test.com")
        admin = self.admin("old-admin@test.com")
        before = admin.get("/api/admin/overview").json()["counts"]["new_owners"]
        connection = sqlite3.connect(os.path.join(TEMP, "app.db"))
        with connection:
            connection.execute("UPDATE users SET created_at = '2020-01-01T00:00:00+00:00' WHERE email = 'veteran@test.com'")
        connection.close()
        self.assertEqual(admin.get("/api/admin/overview").json()["counts"]["new_owners"], before - 1)

    def test_logins_logouts_and_failures_are_recorded_and_filtered(self):
        client = owner("tracked@test.com")
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"email": "tracked@test.com", "password": "very-wrong-secret"})
        client.post("/api/auth/login", json={"email": "tracked@test.com", "password": "correct-horse"})
        admin = self.admin("track-admin@test.com")
        target = next(o for o in admin.get("/api/admin/overview").json()["owners"] if o["email"] == "tracked@test.com")
        events = admin.get(f"/api/admin/activity?user_id={target['id']}&group=accounts").json()["events"]
        self.assertEqual([e["kind"] for e in events], ["login", "login_failed", "logout", "signup"])
        self.assertNotIn("very-wrong-secret", str(events))
        self.assertEqual(admin.get(f"/api/admin/activity?user_id={target['id']}&group=uploads").json()["events"], [])
        self.assertEqual(admin.get("/api/admin/activity?group=everything").status_code, 422)

    def test_each_table_of_a_dataset_can_be_read_page_by_page(self):
        client = owner("tables@test.com")
        upload(client)
        admin = self.admin("tables-admin@test.com")
        target = next(o for o in admin.get("/api/admin/overview").json()["owners"] if o["email"] == "tables@test.com")
        url = f"/api/admin/owners/{target['id']}/data"
        pages = {table: admin.get(f"{url}?table={table}").json() for table in ("sales", "returns", "products")}
        self.assertEqual((pages["sales"]["total"], pages["returns"]["total"], pages["products"]["total"]), (4, 1, 3))
        self.assertEqual(len(pages["returns"]["rows"]), 1)
        with patch.object(api, "PREVIEW_ROWS", 3):
            second = admin.get(f"{url}?table=sales&offset=3").json()
        self.assertEqual((len(second["rows"]), second["offset"]), (1, 3))
        self.assertEqual(admin.get(f"{url}?table=sales&offset=-5").json()["offset"], 0)
        self.assertEqual(admin.get(f"{url}?table=users").status_code, 422)
        self.assertEqual(client.get(f"{url}?table=sales").status_code, 403)

    def test_activity_database_holds_every_owners_actions(self):
        set_router("SQL")
        client = owner("database@test.com")
        upload(client)
        client.post("/api/owner/ask", json={"question": "total revenue in March 2024"})
        admin = self.admin("database-admin@test.com")
        target = next(o for o in admin.get("/api/admin/overview").json()["owners"] if o["email"] == "database@test.com")
        page = admin.get(f"/api/admin/database/activity?owner_id={target['id']}").json()
        records = [dict(zip(page["columns"], row)) for row in page["rows"]]
        self.assertEqual({r["activity"] for r in records}, {"signup", "upload", "question", "query_run"})
        asked = next(r for r in records if r["activity"] == "query_run")
        self.assertEqual(asked["question"], "total revenue in March 2024")
        self.assertIn("SELECT", asked["sql_query"])
        self.assertTrue(asked["answer"])
        self.assertFalse({"password_hash", "token_hash"} & set(page["columns"]))
        summary = admin.get(f"/api/admin/database/owners?owner_id={target['id']}").json()
        row = dict(zip(summary["columns"], summary["rows"][0]))
        self.assertEqual((row["uploads"], row["questions"], row["queries_run"], row["dataset_file"]), (1, 1, 1, "shop.csv"))
        self.assertNotIn("password_hash", summary["columns"])

    def test_database_search_dates_and_pages(self):
        owner("filters_one@test.com")
        owner("filtersXone@test.com")
        admin = self.admin("filter-admin@test.com")
        search = lambda query: admin.get("/api/admin/database/owners", params=query).json()
        self.assertEqual(search({"search": "filters_one"})["total"], 1)                      # "_" is a letter here, not a wildcard
        self.assertEqual(search({"search": "' OR '1'='1"})["total"], 0)
        self.assertEqual(search({"search": "filters", "since": "2000-01-01T00:00:00Z", "until": "2999-01-01T00:00:00Z"})["total"], 2)
        self.assertEqual(search({"search": "filters", "until": "2000-01-01T00:00:00+05:30"})["total"], 0)
        with patch.object(api, "PREVIEW_ROWS", 1):
            second = search({"search": "filters", "offset": 1})
        self.assertEqual((second["total"], len(second["rows"])), (2, 1))
        self.assertEqual(admin.get("/api/admin/database/users").status_code, 422)
        self.assertEqual(admin.get("/api/admin/database/owners?since=yesterday").status_code, 422)

    def test_database_download_is_admin_only_and_safe_for_spreadsheets(self):
        client = TestClient(api.app)
        client.post("/api/auth/signup", json={"email": "formula@test.com", "password": "correct-horse", "shop_name": "=HYPERLINK(1)"})
        for url in ("/api/admin/database/activity", "/api/admin/database/activity/export", "/api/admin/database/owners/export"):
            self.assertEqual(client.get(url).status_code, 403, url)
            self.assertEqual(TestClient(api.app).get(url).status_code, 401, url)
        admin = self.admin("export-admin@test.com")
        response = admin.get("/api/admin/database/owners/export?search=formula")
        self.assertEqual(response.status_code, 200)
        self.assertIn('filename="stockql_owners.csv"', response.headers["content-disposition"])
        self.assertIn("'=HYPERLINK(1)", response.text)
        self.assertNotIn("scrypt$", response.text)

    def test_the_login_cookie_ends_with_the_browser(self):
        client = TestClient(api.app)
        response = client.post("/api/auth/signup", json={"email": "cookie@test.com", "password": "correct-horse", "shop_name": "c"})
        header = response.headers["set-cookie"].lower()
        self.assertIn("httponly", header)
        self.assertNotIn("max-age", header)
        self.assertNotIn("expires", header)


class TestAdminSetupPage(unittest.TestCase):
    """The first admin is created on the website, only on this computer and only once."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="stockql_setup_")
        self.env = patch.dict(os.environ, {"STOCKQL_APP_DIR": self.folder})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.folder, ignore_errors=True)

    @staticmethod
    def local():
        return TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 50000))

    def test_first_admin_can_be_created_then_page_locks(self):
        client = self.local()
        self.assertTrue(client.get("/api/setup/status").json()["needs_admin"])
        created = client.post("/api/setup/admin", json={"email": "first@test.com", "password": "admin-password"})
        self.assertEqual(created.json()["role"], "admin")
        self.assertEqual(client.get("/api/admin/overview").status_code, 200)
        self.assertFalse(client.get("/api/setup/status").json()["needs_admin"])
        second = self.local().post("/api/setup/admin", json={"email": "second@test.com", "password": "admin-password"})
        self.assertEqual(second.status_code, 409)
        self.assertEqual(self.local().post("/api/auth/login", json={"email": "second@test.com", "password": "admin-password"}).status_code, 401)

    def test_other_devices_and_addresses_are_refused(self):
        body = {"email": "remote@test.com", "password": "admin-password"}
        other_device = TestClient(api.app, base_url="http://localhost", client=("192.168.1.20", 50000))
        other_address = TestClient(api.app, base_url="http://192.168.1.5:5175", client=("127.0.0.1", 50000))
        for client in (other_device, other_address):
            self.assertFalse(client.get("/api/setup/status").json()["needs_admin"])
            self.assertEqual(client.post("/api/setup/admin", json=body).status_code, 403)
        self.assertFalse(Store().has_admin())

    def test_bad_details_create_nothing(self):
        client = self.local()
        self.assertEqual(client.post("/api/setup/admin", json={"email": "not-an-email", "password": "admin-password"}).status_code, 400)
        self.assertEqual(client.post("/api/setup/admin", json={"email": "ok@test.com", "password": "short"}).status_code, 400)
        self.assertFalse(Store().has_admin())

    def test_an_owner_email_cannot_become_admin(self):
        owner("taken@test.com")
        response = self.local().post("/api/setup/admin", json={"email": "taken@test.com", "password": "admin-password"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Store().has_admin())


class TestDemoViews(unittest.TestCase):
    """New Day 24: the safety check shown with the SQL, and the side-by-side deferral view."""

    @staticmethod
    def set_risks(route, risk_d, risk_baseline):
        api.assistant.pipeline.stage1 = lambda question: pl.Stage1(route, {"CLARIFY": 0.1, "GENERAL": 0.1, "SQL": 0.8}, {"D": risk_d, "baseline": risk_baseline})

    @staticmethod
    def admin(email):
        Store().create_user(email, "admin-password", "Administrator", "admin")
        client = TestClient(api.app)
        client.post("/api/auth/login", json={"email": email, "password": "admin-password"})
        return client

    def test_safety_report_uses_the_real_validator(self):
        import sql_validator as sv
        good = sv.safety_report("SELECT SUM(quantity) AS units FROM sales WHERE invoice_date >= ? LIMIT 1", ("2011-01-01",))
        self.assertTrue(good["passed"])
        self.assertIn("Only allowed tables: sales", good["checks"])
        bad = sv.safety_report("DROP TABLE sales")
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["checks"], [])

    def test_an_answer_carries_a_passed_safety_check(self):
        set_router("SQL")
        client = owner("safety@test.com")
        upload(client)
        answer = client.post("/api/owner/ask", json={"question": "total revenue in March 2024"}).json()["answer"]
        self.assertTrue(all(query["safety"]["passed"] for query in answer["sql"]))

    def test_only_the_admin_can_compare(self):
        self.assertEqual(TestClient(api.app).post("/api/admin/compare", json={"question": "top products"}).status_code, 401)
        self.assertEqual(owner("nocompare@test.com").post("/api/admin/compare", json={"question": "top products"}).status_code, 403)

    def test_compare_shows_when_the_methods_disagree(self):
        self.set_risks("SQL", risk_d=0.9, risk_baseline=0.1)
        response = self.admin("compare@test.com").post("/api/admin/compare", json={"question": "total revenue in November 2011"})
        self.assertEqual(response.status_code, 200, response.text)
        r = response.json()
        methods = {m["key"]: m for m in r["methods"]}
        self.assertFalse(r["same_decision"])
        self.assertEqual((methods["baseline"]["decision"], methods["baseline"]["outcome"]), ("answers", "sql_answered"))
        self.assertIn("November 2011", methods["baseline"]["headline"])
        self.assertTrue(methods["baseline"]["sql"][0]["safety"]["passed"])
        self.assertEqual((methods["D"]["decision"], methods["D"]["outcome"], methods["D"]["sql"]), ("asks", "deferred", []))

    def test_compare_uses_each_methods_own_limit(self):
        self.set_risks("GENERAL", risk_d=pl.PROVISIONAL_THRESHOLDS["D"], risk_baseline=pl.PROVISIONAL_THRESHOLDS["baseline"] + 0.01)
        r = self.admin("limits@test.com").post("/api/admin/compare", json={"question": "hello"}).json()
        methods = {m["key"]: m for m in r["methods"]}
        self.assertEqual((methods["D"]["decision"], methods["baseline"]["decision"]), ("answers", "asks"))


class TestCsvImport(unittest.TestCase):
    def test_columns_are_guessed(self):
        guess = csv_import.guess_mapping(["Bill No", "Sale Date", "Item Name", "Qty", "Rate", "Customer"])
        self.assertEqual({k: v for k, v in guess.items() if v}, MAPPING)
        retail = csv_import.guess_mapping(["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"])
        self.assertEqual((retail["date"], retail["invoice"], retail["product"], retail["code"]), ("InvoiceDate", "Invoice", "Description", "StockCode"))

    def test_day_first_detection(self):
        self.assertEqual(csv_import.guess_day_first(["15/03/2024"]), (True, True))
        self.assertEqual(csv_import.guess_day_first(["03/15/2024"]), (False, True))
        self.assertEqual(csv_import.guess_day_first(["03/04/2024"]), (True, False))

    def test_cleaning_counts_every_row(self):
        client = owner("clean@test.com")
        stats = upload(client)["stats"]
        self.assertEqual((stats["rows_read"], stats["rows_sales"], stats["rows_returns"], stats["rows_skipped"], stats["rows_products"]), (8, 4, 1, 3, 3))
        self.assertEqual(stats["skipped"], {"unreadable date": 1, "zero or decimal quantity": 1, "price missing or not above zero": 1})
        self.assertEqual((stats["date_min"], stats["date_max"]), ("2024-03-15", "2024-04-02"))

    def test_bad_files_are_refused(self):
        client = owner("bad@test.com")
        self.assertEqual(client.post("/api/owner/upload", files={"file": ("x.txt", b"a,b", "text/plain")}).status_code, 400)
        self.assertEqual(client.post("/api/owner/upload", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")}).status_code, 400)
        response = client.post("/api/owner/upload", files={"file": ("x.csv", CSV.encode(), "text/csv")})
        partial = {"date": "Sale Date", "product": "Item Name", "quantity": "Qty"}
        self.assertEqual(client.post(f"/api/owner/upload/{response.json()['token']}/confirm", json={"mapping": partial}).status_code, 400)

    def test_a_single_product_file_works(self):
        set_router("SQL")
        client = owner("single@test.com")
        upload(client, "Date,Product,Qty,Price\n2024-01-05,Tata Salt,3,20\n", {"date": "Date", "product": "Product", "quantity": "Qty", "price": "Price"})
        self.assertEqual(client.post("/api/owner/ask", json={"question": "how many tata salt did we sell"}).status_code, 200)


class TestAsking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = owner("ask@test.com")
        upload(cls.client)

    def ask(self, question, route="SQL", risk=0.05):
        set_router(route, risk)
        response = self.client.post("/api/owner/ask", json={"question": question})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_a_clear_question_runs_on_the_owners_data_with_three_suggestions(self):
        r = self.ask("total revenue in March 2024")
        self.assertEqual((r["kind"], len(r["suggestions"])), ("answer", 3))
        self.assertIn("₹620.00", r["answer"]["headline"])                       # 10 x 28 + 20 x 10 + 5 x 28
        self.assertIn("35 units", r["answer"]["headline"])
        self.assertEqual(r["active"], r["suggestions"][0]["id"])

    def test_last_month_is_counted_from_the_owners_last_sale(self):
        r = self.ask("total revenue last month")                                # the data ends on 2 April 2024, so last month is March 2024
        self.assertIn("March 2024", r["answer"]["headline"])
        self.assertIn("₹620.00", r["answer"]["headline"])
        from period_parser import parse_period
        self.assertEqual(parse_period("last month").period, "2011-11-01|2011-12-01")     # the research pipeline is not affected

    def test_a_vague_question_runs_nothing_until_a_suggestion_is_picked(self):
        r = self.ask("how is my shop doing", route="CLARIFY")
        self.assertEqual((r["kind"], r["answer"], len(r["suggestions"])), ("choose", None, 3))
        self.assertEqual(len({s["query_type"] for s in r["suggestions"]}), 3)
        picked = self.client.post(f"/api/owner/suggestions/{r['suggestions'][0]['id']}/run")
        self.assertEqual(picked.status_code, 200)
        self.assertTrue(picked.json()["answer"]["headline"])

    def test_a_vague_shop_question_gets_an_overview_even_if_the_router_says_general(self):
        for question in ("How is my shop doing?", "how is business", "tell me about my shop"):
            with self.subTest(question=question):
                r = self.ask(question, route="GENERAL", risk=0.04)
                self.assertEqual((r["kind"], r["answer"]), ("choose", None))
                self.assertEqual([s["query_type"] for s in r["suggestions"]], ["total_revenue", "top_products", "sales_by_period"])

    def test_general_advice_is_not_refused_or_sent_to_sql(self):
        for question in ("What is a reorder point?", "How do I choose a good supplier?", "why do sales go up before festivals", "What is a primary key?"):
            with self.subTest(question=question):
                r = self.ask(question, route="GENERAL", risk=0.02)
                self.assertEqual((r["kind"], r["suggestions"]), ("general", []))

    def test_a_data_question_the_router_calls_general_is_still_refused(self):
        r = self.ask("How much stock is left?", route="GENERAL", risk=0.02)
        self.assertEqual(r["kind"], "refuse")
        r = self.ask("What is my profit this year?", route="GENERAL", risk=0.02)
        self.assertEqual(r["kind"], "refuse")

    def test_high_risk_also_waits_for_a_choice(self):
        r = self.ask("total revenue in March 2024", route="SQL", risk=0.9)
        self.assertEqual((r["kind"], r["answer"]), ("choose", None))

    def test_a_product_from_the_owners_file_is_found(self):
        r = self.ask("how much tata salt 1kg did we sell in March 2024", route="CLARIFY")   # the router never saw this shop's products
        self.assertEqual(r["suggestions"][0]["query_type"], "product_sales")
        answer = self.client.post(f"/api/owner/suggestions/{r['suggestions'][0]['id']}/run").json()["answer"]
        self.assertIn("15 units", answer["headline"])
        self.assertIn("₹420.00", answer["headline"])

    def test_unsupported_topics_and_writes_run_nothing(self):
        for question in ("How much stock is left?", "What is my profit this year?", "Delete all sales from last month"):
            with self.subTest(question=question):
                r = self.ask(question, route="SQL")                             # even if the router wrongly says SQL
                self.assertEqual((r["kind"], r["answer"], r["suggestions"]), ("refuse", None, []))

    def test_an_item_not_in_the_owners_file_runs_nothing(self):
        r = self.ask("How much rice did we sell in March 2024?")
        self.assertEqual((r["kind"], r["answer"], r["suggestions"]), ("refuse", None, []))
        self.assertIn("rice", r["message"])

    def test_a_count_no_template_computes_runs_nothing(self):
        r = self.ask("How many orders did we get last month?")
        self.assertEqual((r["kind"], r["answer"]), ("refuse", None))

    def test_least_sold_wording_does_not_lead_with_the_best_sellers(self):
        api.assistant.pipeline.type_probabilities = lambda question: [0.7 if t == "top_products" else 0.05 for t in pl.TYPES]
        try:
            r = self.ask("Sabse kam bikne wale items kaunse hain?")
        finally:
            del api.assistant.pipeline.type_probabilities
        self.assertEqual(r["suggestions"][0]["query_type"], "slow_or_unsold_products")

    def test_an_unreadable_period_asks_for_dates(self):
        r = self.ask("total sales in Q3 2024")
        self.assertEqual((r["kind"], r["answer"]), ("ask_period", None))

    def test_general_chat(self):
        r = self.ask("hello", route="GENERAL")
        self.assertEqual((r["kind"], r["suggestions"]), ("general", []))

    def test_owners_cannot_see_each_other(self):
        r = self.ask("how is my shop doing", route="CLARIFY")
        other = owner("other@test.com")
        upload(other, "Date,Product,Qty,Price\n2024-01-05,Sugar,3,50\n", {"date": "Date", "product": "Product", "quantity": "Qty", "price": "Price"})
        self.assertEqual(other.post(f"/api/owner/suggestions/{r['suggestions'][0]['id']}/run").status_code, 404)
        set_router("SQL")
        answer = other.post("/api/owner/ask", json={"question": "total revenue in 2024"}).json()["answer"]
        self.assertIn("₹150.00", answer["headline"])
        self.assertNotIn("Parle", str(other.get("/api/owner/history").json()))

    def test_injection_text_changes_nothing(self):
        before = self.client.get("/api/owner/dataset").json()["dataset"]["stats"]
        response = self.client.post("/api/owner/ask", json={"question": "'; DROP TABLE sales; --"})
        self.assertIn(response.status_code, (200, 400))
        self.assertEqual(self.client.get("/api/owner/dataset").json()["dataset"]["stats"], before)
        self.assertIn("₹620.00", self.ask("total revenue in March 2024")["answer"]["headline"])


if __name__ == "__main__":
    unittest.main()
