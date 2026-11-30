"""
app_store.py
------------
Storage for the web app: accounts, login sessions, each owner's dataset, query suggestions and the activity log the admin reads.
It is a separate SQLite file (data/app/app.db) and never touches db/kirana.db or the research data.

Passwords are stored only as salted scrypt hashes. A login token is random, and only its hash is stored.
Set the environment variable STOCKQL_APP_DIR to keep the app's data somewhere else (the tests do this).
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SESSION_DAYS = 7
MAX_FAILED_LOGINS, LOCK_MINUTES = 5, 15
MIN_PASSWORD = 8
NEW_OWNER_DAYS = 7                     # "new this week" on the admin page
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    shop_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin')),
    created_at TEXT NOT NULL,
    last_login TEXT,
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS datasets (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    file_name TEXT NOT NULL,
    db_file TEXT NOT NULL,
    stats_json TEXT NOT NULL,
    uploaded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_uploads (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    file_name TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suggestions (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    question TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, id);
CREATE INDEX IF NOT EXISTS idx_events_time ON events(created_at);

-- The admin's activity database. Both are views, so they always match the records above, including older ones.
-- Neither shows password hashes or login tokens.
CREATE VIEW IF NOT EXISTS owner_activity AS
    SELECT e.id AS record_id, e.created_at AS time_utc, u.id AS owner_id, u.shop_name, u.email, e.kind AS activity, e.summary AS details,
           CASE WHEN e.kind = 'question' THEN e.summary ELSE json_extract(e.detail_json, '$.question') END AS question,
           COALESCE(json_extract(e.detail_json, '$.headline'), json_extract(e.detail_json, '$.message')) AS answer,
           json_extract(e.detail_json, '$.sql[0].sql') AS sql_query
    FROM events e JOIN users u ON u.id = e.user_id WHERE u.role = 'owner';
CREATE VIEW IF NOT EXISTS owner_summary AS
    SELECT u.id AS owner_id, u.shop_name, u.email, u.created_at AS joined_utc, u.last_login AS last_login_utc,
           COALESCE(SUM(e.kind = 'login'), 0) AS logins, COALESCE(SUM(e.kind = 'login_failed'), 0) AS failed_logins,
           COALESCE(SUM(e.kind = 'upload'), 0) AS uploads, COALESCE(SUM(e.kind = 'question'), 0) AS questions,
           COALESCE(SUM(e.kind = 'query_run'), 0) AS queries_run, COALESCE(SUM(e.kind = 'error'), 0) AS errors,
           MAX(e.created_at) AS last_activity_utc, d.file_name AS dataset_file, d.uploaded_at AS dataset_uploaded_utc
    FROM users u LEFT JOIN events e ON e.user_id = u.id LEFT JOIN datasets d ON d.user_id = u.id
    WHERE u.role = 'owner' GROUP BY u.id;
"""

# what the admin may browse: view name, columns the search box looks in, the column dates filter on, and the order
DATABASE_TABLES = {
    "activity": ("owner_activity", ("shop_name", "email", "activity", "details", "question", "answer"), "time_utc", "record_id DESC"),
    "owners": ("owner_summary", ("shop_name", "email", "dataset_file"), "joined_utc", "owner_id DESC"),
}


def app_dir() -> str:
    return os.path.abspath(os.environ.get("STOCKQL_APP_DIR") or os.path.join(ROOT, "data", "app"))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    os.makedirs(os.path.join(app_dir(), "owners"), exist_ok=True)
    os.makedirs(os.path.join(app_dir(), "uploads"), exist_ok=True)
    connection = sqlite3.connect(os.path.join(app_dir(), "app.db"), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)
    return connection


class Store:
    """Each call opens and closes its own connection, so it is safe from the API's worker threads."""

    def _run(self, sql: str, params=()) -> List[sqlite3.Row]:
        connection = connect()
        try:
            with connection:
                return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def _insert(self, sql: str, params=()) -> int:
        connection = connect()
        try:
            with connection:
                return connection.execute(sql, params).lastrowid
        finally:
            connection.close()

    # ---------------------------------------------------------------- accounts
    def create_user(self, email: str, password: str, shop_name: str, role: str = "owner") -> int:
        email = email.strip()
        if not EMAIL.match(email) or len(email) > 200:
            raise ValueError("Please enter a valid email address.")
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"Password must be at least {MIN_PASSWORD} characters.")
        shop_name = shop_name.strip()
        if not 1 <= len(shop_name) <= 80:
            raise ValueError("Please enter a shop name (up to 80 characters).")
        try:
            return self._insert("INSERT INTO users (email, shop_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                                (email, shop_name, hash_password(password), role, now()))
        except sqlite3.IntegrityError:
            raise ValueError("An account with this email already exists.") from None

    def has_admin(self) -> bool:
        return bool(self._run("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1"))

    def create_first_admin(self, email: str, password: str) -> Optional[int]:
        """Creates the admin only if none exists. One single SQL statement does the check and the insert, so two people cannot both become the first admin."""
        if self.has_admin():
            return None
        email = email.strip()
        if not EMAIL.match(email) or len(email) > 200:
            raise ValueError("Please enter a valid email address.")
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"Password must be at least {MIN_PASSWORD} characters.")
        connection = connect()
        try:
            with connection:
                cursor = connection.execute("INSERT INTO users (email, shop_name, password_hash, role, created_at) "
                                            "SELECT ?, 'Administrator', ?, 'admin', ? WHERE NOT EXISTS (SELECT 1 FROM users WHERE role = 'admin')",
                                            (email, hash_password(password), now()))
                return cursor.lastrowid if cursor.rowcount == 1 else None
        except sqlite3.IntegrityError:
            raise ValueError("An account with this email already exists.") from None
        finally:
            connection.close()

    def user(self, user_id: int) -> Optional[Dict[str, Any]]:
        rows = self._run("SELECT id, email, shop_name, role, created_at, last_login FROM users WHERE id = ?", (user_id,))
        return dict(rows[0]) if rows else None

    def user_id_for_email(self, email: str) -> Optional[int]:
        """Used only to record a failed login against the right account."""
        rows = self._run("SELECT id FROM users WHERE email = ?", (email.strip(),))
        return rows[0]["id"] if rows else None

    def verify_login(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        rows = self._run("SELECT * FROM users WHERE email = ?", (email.strip(),))
        if not rows:
            verify_password(password, DUMMY_HASH)                                # takes the same time whether or not the account exists
            return None
        row = rows[0]
        if row["locked_until"] and row["locked_until"] > now():
            verify_password(password, DUMMY_HASH)
            return None
        if not verify_password(password, row["password_hash"]):
            failed = row["failed_logins"] + 1
            locked = (datetime.now(timezone.utc) + timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds") if failed >= MAX_FAILED_LOGINS else None
            self._run("UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?", (0 if locked else failed, locked, row["id"]))
            return None
        self._run("UPDATE users SET failed_logins = 0, locked_until = NULL, last_login = ? WHERE id = ?", (now(), row["id"]))
        return self.user(row["id"])

    # ---------------------------------------------------------------- sessions
    def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        self._run("DELETE FROM sessions WHERE expires_at < ?", (now(),))
        self._run("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)", (_token_hash(token), user_id, expires))
        self._run("UPDATE users SET last_login = ? WHERE id = ?", (now(), user_id))
        return token

    def session_user(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        rows = self._run("SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?", (_token_hash(token), now()))
        return self.user(rows[0]["user_id"]) if rows else None

    def delete_session(self, token: Optional[str]) -> None:
        if token:
            self._run("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))

    # ---------------------------------------------------------------- datasets and uploads
    def dataset(self, user_id: int) -> Optional[Dict[str, Any]]:
        rows = self._run("SELECT * FROM datasets WHERE user_id = ?", (user_id,))
        if not rows:
            return None
        data = dict(rows[0])
        data["stats"] = json.loads(data.pop("stats_json"))
        data["path"] = os.path.join(app_dir(), "owners", data["db_file"])
        return data

    def save_dataset(self, user_id: int, file_name: str, db_file: str, stats: Dict[str, Any]) -> None:
        old = self.dataset(user_id)
        self._run("INSERT INTO datasets (user_id, file_name, db_file, stats_json, uploaded_at) VALUES (?, ?, ?, ?, ?) "
                  "ON CONFLICT(user_id) DO UPDATE SET file_name = excluded.file_name, db_file = excluded.db_file, "
                  "stats_json = excluded.stats_json, uploaded_at = excluded.uploaded_at", (user_id, file_name, db_file, json.dumps(stats), now()))
        self._run("DELETE FROM suggestions WHERE user_id = ?", (user_id,))     # old suggestions refer to the old data
        if old and old["path"] != os.path.join(app_dir(), "owners", db_file):
            try:
                os.remove(old["path"])
            except OSError:
                pass

    def add_pending(self, user_id: int, file_name: str, path: str) -> str:
        for row in self._run("SELECT token, path FROM pending_uploads WHERE user_id = ?", (user_id,)):
            _remove(row["path"])
        self._run("DELETE FROM pending_uploads WHERE user_id = ?", (user_id,))
        token = secrets.token_urlsafe(16)
        self._run("INSERT INTO pending_uploads (token, user_id, file_name, path, created_at) VALUES (?, ?, ?, ?, ?)", (token, user_id, file_name, path, now()))
        return token

    def pending(self, token: str, user_id: int) -> Optional[Dict[str, Any]]:
        rows = self._run("SELECT * FROM pending_uploads WHERE token = ? AND user_id = ?", (token, user_id))
        return dict(rows[0]) if rows else None

    def finish_pending(self, token: str) -> None:
        for row in self._run("SELECT path FROM pending_uploads WHERE token = ?", (token,)):
            _remove(row["path"])
        self._run("DELETE FROM pending_uploads WHERE token = ?", (token,))

    # ---------------------------------------------------------------- suggestions
    def add_suggestion(self, user_id: int, question: str, spec: Dict[str, Any]) -> str:
        suggestion_id = secrets.token_urlsafe(12)
        self._run("INSERT INTO suggestions (id, user_id, question, spec_json, created_at) VALUES (?, ?, ?, ?, ?)",
                  (suggestion_id, user_id, question, json.dumps(spec), now()))
        return suggestion_id

    def suggestion(self, suggestion_id: str, user_id: int) -> Optional[Dict[str, Any]]:
        rows = self._run("SELECT question, spec_json FROM suggestions WHERE id = ? AND user_id = ?", (suggestion_id, user_id))
        return {"question": rows[0]["question"], "spec": json.loads(rows[0]["spec_json"])} if rows else None

    # ---------------------------------------------------------------- activity log
    def log(self, user_id: Optional[int], kind: str, summary: str, detail: Optional[Dict[str, Any]] = None) -> None:
        self._insert("INSERT INTO events (user_id, kind, summary, detail_json, created_at) VALUES (?, ?, ?, ?, ?)",
                     (user_id, kind, summary[:300], json.dumps(detail or {}, default=str), now()))

    def events(self, user_id: Optional[int] = None, kinds: Optional[List[str]] = None, limit: int = 100) -> List[Dict[str, Any]]:
        where, params = [], []
        if user_id is not None:
            where.append("e.user_id = ?")
            params.append(user_id)
        if kinds:
            where.append("e.kind IN (" + ",".join("?" * len(kinds)) + ")")
            params += kinds
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        rows = self._run(f"SELECT e.*, u.email, u.shop_name FROM events e LEFT JOIN users u ON u.id = e.user_id {clause} ORDER BY e.id DESC LIMIT ?",
                         tuple(params) + (min(limit, 500),))
        out = []
        for row in rows:
            event = dict(row)
            event["detail"] = json.loads(event.pop("detail_json"))
            out.append(event)
        return out

    def owners(self) -> List[Dict[str, Any]]:
        rows = self._run("SELECT u.id, u.email, u.shop_name, u.created_at, u.last_login, d.file_name, d.stats_json, d.uploaded_at, "
                         "(SELECT COUNT(*) FROM events e WHERE e.user_id = u.id AND e.kind = 'question') AS questions "
                         "FROM users u LEFT JOIN datasets d ON d.user_id = u.id WHERE u.role = 'owner' ORDER BY u.id DESC")
        out = []
        for row in rows:
            owner = dict(row)
            stats = owner.pop("stats_json")
            owner["stats"] = json.loads(stats) if stats else None
            out.append(owner)
        return out

    def database(self, table: str, owner_id: Optional[int] = None, search: str = "", since: Optional[datetime] = None,
                 until: Optional[datetime] = None, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        """One page of the admin's activity database. `since` is included, `until` is not. Only the two views above can be read."""
        view, searched, dated, order = DATABASE_TABLES[table]
        where, params = [], []
        if owner_id is not None:
            where.append("owner_id = ?")
            params.append(owner_id)
        if search.strip():
            text = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("(" + " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in searched) + ")")
            params += [f"%{text}%"] * len(searched)
        for moment, sign in ((since, ">="), (until, "<")):
            if moment:
                where.append(f"{dated} {sign} ?")
                params.append(_utc_text(moment))
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        connection = connect()
        try:
            total = connection.execute(f"SELECT COUNT(*) FROM {view} {clause}", params).fetchone()[0]
            cursor = connection.execute(f"SELECT * FROM {view} {clause} ORDER BY {order} LIMIT ? OFFSET ?", params + [limit, offset])
            columns = [item[0] for item in cursor.description]
            rows = [list(row) for row in cursor.fetchall()]
        finally:
            connection.close()
        return {"table": table, "columns": columns, "rows": rows, "total": total, "offset": offset, "page_size": limit}

    def counts(self) -> Dict[str, int]:
        one = lambda sql, params=(): self._run(sql, params)[0][0]
        week_ago = (datetime.now(timezone.utc) - timedelta(days=NEW_OWNER_DAYS)).isoformat(timespec="seconds")
        return {"owners": one("SELECT COUNT(*) FROM users WHERE role = 'owner'"), "datasets": one("SELECT COUNT(*) FROM datasets"),
                "new_owners": one("SELECT COUNT(*) FROM users WHERE role = 'owner' AND created_at >= ?", (week_ago,)),
                "questions": one("SELECT COUNT(*) FROM events WHERE kind = 'question'"), "queries_run": one("SELECT COUNT(*) FROM events WHERE kind = 'query_run'"),
                "refused": one("SELECT COUNT(*) FROM events WHERE kind = 'question' AND json_extract(detail_json, '$.kind') = 'refuse'"),
                "errors": one("SELECT COUNT(*) FROM events WHERE kind = 'error'")}


def _utc_text(moment: datetime) -> str:
    """Written the same way as the stored times, so comparing the text compares the moments. A time without a zone is read as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=2 ** 14, r=8, p=1, dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
