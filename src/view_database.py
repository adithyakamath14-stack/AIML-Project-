"""
view_database.py
----------------
A numbered menu for looking at the shop owners' activity database in the terminal. Type a number, see the result.
It opens the database read-only, so nothing can be changed, and it never shows passwords or login tokens.

    python src/view_database.py        opens the menu
    python src/view_database.py 4      shows option 4 and stops
"""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
import pandas as pd  # noqa: E402

from app_store import app_dir  # noqa: E402

LIMIT = 20
TIME = "datetime(time_utc, 'localtime') AS time"
NEWEST = f"ORDER BY record_id DESC LIMIT {LIMIT}"
SHOPS = ("SELECT owner_id AS id, shop_name AS shop, email, date(joined_utc, 'localtime') AS joined, "
         "datetime(last_login_utc, 'localtime') AS last_login, uploads, questions FROM owner_summary")

# (title, SQL, what to ask for first: None, "shop" or "word")
OPTIONS = (
    ("All shops", SHOPS + " ORDER BY owner_id", None),
    ("Shops added in the last 7 days", SHOPS + " WHERE julianday(joined_utc) >= julianday('now', '-7 days') ORDER BY joined_utc DESC", None),
    (f"Latest {LIMIT} activities", f"SELECT {TIME}, shop_name AS shop, activity, details FROM owner_activity {NEWEST}", None),
    ("Today's activity", f"SELECT {TIME}, shop_name AS shop, activity, details FROM owner_activity "
                         "WHERE date(time_utc, 'localtime') = date('now', 'localtime') ORDER BY record_id DESC", None),
    ("Activity of one shop", f"SELECT {TIME}, activity, details FROM owner_activity WHERE owner_id = ? {NEWEST}", "shop"),
    ("Latest questions asked", f"SELECT {TIME}, shop_name AS shop, question FROM owner_activity WHERE activity = 'question' {NEWEST}", None),
    ("Latest answers given", f"SELECT {TIME}, shop_name AS shop, question, answer FROM owner_activity WHERE activity = 'query_run' {NEWEST}", None),
    ("Questions that were refused or not understood",
     "SELECT datetime(e.created_at, 'localtime') AS time, u.shop_name AS shop, e.summary AS question, json_extract(e.detail_json, '$.message') AS reply "
     "FROM events e JOIN users u ON u.id = e.user_id WHERE u.role = 'owner' AND e.kind = 'question' "
     f"AND json_extract(e.detail_json, '$.kind') IN ('refuse', 'choose', 'ask_period', 'general') ORDER BY e.id DESC LIMIT {LIMIT}", None),
    ("SQL queries that were run", f"SELECT {TIME}, shop_name AS shop, question, sql_query FROM owner_activity WHERE activity = 'query_run' {NEWEST}", None),
    ("Login and logout history", f"SELECT {TIME}, shop_name AS shop, activity FROM owner_activity WHERE activity IN ('signup', 'login', 'logout') {NEWEST}", None),
    ("Failed logins", f"SELECT {TIME}, shop_name AS shop, email FROM owner_activity WHERE activity = 'login_failed' {NEWEST}", None),
    ("Uploaded datasets",
     "SELECT u.shop_name AS shop, d.file_name AS file, datetime(d.uploaded_at, 'localtime') AS uploaded, json_extract(d.stats_json, '$.rows_sales') AS sales, "
     "json_extract(d.stats_json, '$.rows_returns') AS returns, json_extract(d.stats_json, '$.rows_products') AS products, "
     "json_extract(d.stats_json, '$.date_min') AS first_date, json_extract(d.stats_json, '$.date_max') AS last_date "
     "FROM datasets d JOIN users u ON u.id = d.user_id ORDER BY d.uploaded_at DESC", None),
    ("Most active shops", "SELECT shop_name AS shop, questions, queries_run, uploads, logins, datetime(last_activity_utc, 'localtime') AS last_activity "
                          "FROM owner_summary ORDER BY questions + queries_run + uploads + logins DESC, owner_id", None),
    ("Errors", f"SELECT {TIME}, shop_name AS shop, details FROM owner_activity WHERE activity = 'error' {NEWEST}", None),
    ("Search activity for a word",
     f"SELECT {TIME}, shop_name AS shop, activity, details FROM owner_activity "
     f"WHERE instr(lower(coalesce(shop_name, '') || ' ' || coalesce(details, '') || ' ' || coalesce(answer, '')), lower(?)) > 0 {NEWEST}", "word"),
)


def connect() -> sqlite3.Connection:
    path = os.path.join(app_dir(), "app.db")
    if not os.path.exists(path):
        sys.exit("There is no app database yet. Start the backend once and create an account.")
    connection = sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro", uri=True)
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'owner_activity'").fetchone():
        connection.close()
        sys.exit("The activity views are not there yet. Start the backend once, open the admin page, then run this again.")
    return connection


def result(connection: sqlite3.Connection, sql: str, params=()) -> pd.DataFrame:
    return pd.read_sql(sql, connection, params=list(params))


def show(connection: sqlite3.Connection, number: int, ask=input) -> None:
    title, sql, needs = OPTIONS[number - 1]
    params = []
    if needs == "shop":
        shops = connection.execute("SELECT owner_id, shop_name, email FROM owner_summary ORDER BY owner_id").fetchall()
        if not shops:
            print("There are no shops yet.")
            return
        for owner_id, name, email in shops:
            print(f"  {owner_id}. {name} ({email})")
        typed = ask("Shop id: ").strip()
        if not typed.isdigit() or int(typed) not in {row[0] for row in shops}:
            print("That id is not in the list.")
            return
        params = [int(typed)]
    elif needs == "word":
        word = ask("Word to search for: ").strip()
        if not word:
            print("No word was typed.")
            return
        params = [word]
    table = result(connection, sql, params)
    print(f"\n=== {title} ===")
    if table.empty:
        print("Nothing to show.")
        return
    table = table.astype(object).where(table.notna(), "-")
    print(table.to_string(index=False, max_colwidth=60))
    print(f"({len(table)} rows)")


def menu() -> None:
    print("\nStockQL activity database")
    for number, (title, _, _) in enumerate(OPTIONS, 1):
        print(f"  {number:>2}. {title}")
    print("   0. Exit")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    connection = connect()
    try:
        if sys.argv[1:]:
            if not (sys.argv[1].isdigit() and 1 <= int(sys.argv[1]) <= len(OPTIONS)):
                sys.exit(f"Use a number from 1 to {len(OPTIONS)}.")
            show(connection, int(sys.argv[1]))
            return
        menu()
        while True:
            typed = input("\nEnter an option number (m = show menu, 0 = exit): ").strip().lower()
            if typed == "0":
                return
            if typed == "m":
                menu()
            elif typed.isdigit() and 1 <= int(typed) <= len(OPTIONS):
                show(connection, int(typed))
            else:
                print(f"Please type a number from 0 to {len(OPTIONS)}.")
    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nClosed.")
