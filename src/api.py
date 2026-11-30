"""
api.py
------
The web server between the React site and our Python pipeline.

    python -m uvicorn api:app --app-dir src --port 8765

Two kinds of account
  owner   signs up, uploads a CSV, asks questions, picks a suggested query, sees only their own data
  admin   created once on the website's /setup page, which works only on this computer and only while no admin exists
          sees every owner and when they joined, the full activity log, questions, SQL, answers and the uploaded data, page by page

Login uses an HttpOnly cookie that page scripts cannot read, and lasts only until the page is loaded again or the browser closes. The browser never sends SQL: it sends a question, or the id of a suggestion made by the server.
"""

import csv
import io
import os
import re
import secrets
import shutil
import sqlite3
import sys
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, Literal, Optional

from fastapi import Cookie, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

sys.path.insert(0, os.path.dirname(__file__))
import csv_import  # noqa: E402
from app_store import Store, app_dir  # noqa: E402
from owner_assistant import Assistant  # noqa: E402
from query_templates import MissingSlot  # noqa: E402
from sql_validator import QueryTimeout, UnsafeSQL  # noqa: E402

COOKIE = "stockql_session"
MAX_UPLOAD_BYTES = 150 * 1024 * 1024
MAX_QUESTION = 300
PREVIEW_ROWS = 50
EXPORT_ROWS = 50_000
LOCAL_ADDRESSES = {"127.0.0.1", "::1"}
LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}
ACTIVITY_GROUPS = {"accounts": ["signup", "login", "logout", "login_failed"], "uploads": ["upload"],
                   "questions": ["question", "query_run"], "errors": ["error"]}
_LINES = ("SELECT s.invoice_date, s.invoice, s.stock_code, p.description, s.quantity, s.unit_price, s.customer_id, s.country "
          "FROM {table} s JOIN products p ON p.stock_code = s.stock_code ORDER BY s.invoice_date DESC, s.rowid DESC LIMIT ? OFFSET ?")
DATA_PAGES = {"sales": _LINES.format(table="sales"), "returns": _LINES.format(table="returns"),
              "products": "SELECT stock_code, description FROM products ORDER BY description, stock_code LIMIT ? OFFSET ?"}
DATA_COUNTS = {table: f"SELECT COUNT(*) FROM {table}" for table in DATA_PAGES}
store = Store()
assistant = Assistant()
ready = threading.Event()


def _warm_up() -> None:
    try:
        assistant.preload()
    finally:
        ready.set()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not os.environ.get("STOCKQL_SKIP_PRELOAD"):
        threading.Thread(target=_warm_up, daemon=True).start()                   # loading the models can take a while; the site stays usable meanwhile
    else:
        ready.set()
    yield


app = FastAPI(title="StockQL", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class SignupBody(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    shop_name: str = Field(max_length=80)


class LoginBody(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    portal: Optional[Literal["owner", "admin"]] = None                           # which login page was used: Shop login or Admin login


class SetupBody(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class ConfirmBody(BaseModel):
    mapping: Dict[str, Optional[str]]
    day_first: bool = True
    currency: str = Field(default="₹", max_length=1)


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


def current_user(stockql_session: Optional[str] = Cookie(default=None)) -> Dict[str, Any]:
    user = store.session_user(stockql_session)
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


def owner_only(user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
    if user["role"] != "owner":
        raise HTTPException(403, "This page is for inventory owners.")
    return user


def admin_only(user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
    if user["role"] != "admin":
        raise HTTPException(403, "Admins only.")
    return user


def _set_cookie(response: Response, token: str) -> None:
    # no max_age: the browser drops this cookie when it closes. The website also logs out whenever a page is loaded again.
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=bool(os.environ.get("STOCKQL_HTTPS")), path="/")


# ------------------------------------------------------------------ accounts
@app.get("/api/health")
def health():
    return {"ok": True, "models_ready": ready.is_set()}


def _on_this_computer(request: Request) -> bool:
    """True only when both the connection and the address typed in the browser are this computer, so another device or website cannot claim the admin account."""
    client = request.client.host if request.client else ""
    host = request.url.hostname or ""
    return client in LOCAL_ADDRESSES and host in LOCAL_NAMES


@app.get("/api/setup/status")
def setup_status(request: Request):
    return {"needs_admin": _on_this_computer(request) and not store.has_admin()}


@app.post("/api/setup/admin")
def setup_admin(body: SetupBody, request: Request, response: Response):
    if not _on_this_computer(request):
        raise HTTPException(403, "The admin account can only be created on the computer running StockQL.")
    try:
        user_id = store.create_first_admin(body.email, body.password)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    if user_id is None:
        raise HTTPException(409, "An admin account already exists. Please log in.")
    store.log(user_id, "signup", "Created the admin account on the setup page")
    _set_cookie(response, store.create_session(user_id))
    return store.user(user_id)


@app.post("/api/auth/signup")
def signup(body: SignupBody, response: Response):
    try:
        user_id = store.create_user(body.email, body.password, body.shop_name, "owner")
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    store.log(user_id, "signup", "Created an owner account")
    _set_cookie(response, store.create_session(user_id))
    return store.user(user_id)


@app.post("/api/auth/login")
def login(body: LoginBody, response: Response):
    user = store.verify_login(body.email, body.password)
    if not user:
        known = store.user_id_for_email(body.email)
        if known:                                                                # the password is never recorded
            store.log(known, "login_failed", "Failed login (wrong password or locked account)")
        raise HTTPException(401, "That email and password do not match. Try again. After 5 failed tries, the account locks for 15 minutes.")
    if body.portal and user["role"] != body.portal:
        right_page = "Admin login" if user["role"] == "admin" else "Shop login"
        raise HTTPException(403, f"This account uses {right_page}. Switch to {right_page} to continue.")
    store.log(user["id"], "login", "Logged in")
    _set_cookie(response, store.create_session(user["id"]))
    return user


@app.post("/api/auth/logout")
def logout(response: Response, stockql_session: Optional[str] = Cookie(default=None)):
    user = store.session_user(stockql_session)
    if user:
        store.log(user["id"], "logout", "Logged out")
    store.delete_session(stockql_session)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: Dict[str, Any] = Depends(current_user)):
    return user


# ------------------------------------------------------------------ the owner's data
def _public_dataset(dataset: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not dataset:
        return None
    return {"file_name": dataset["file_name"], "uploaded_at": dataset["uploaded_at"], "stats": dataset["stats"]}


@app.get("/api/owner/dataset")
def get_dataset(user: Dict[str, Any] = Depends(owner_only)):
    return {"dataset": _public_dataset(store.dataset(user["id"]))}


@app.post("/api/owner/upload")
def upload(file: UploadFile = File(...), user: Dict[str, Any] = Depends(owner_only)):
    name = os.path.basename((file.filename or "").replace("\\", "/"))
    if not name.lower().endswith(".csv"):
        raise HTTPException(400, "Please upload a .csv file.")
    path = os.path.join(app_dir(), "uploads", f"{user['id']}_{secrets.token_hex(8)}.csv")
    store.counts()                                                               # makes sure the folders exist
    written = 0
    with open(path, "wb") as out:
        while chunk := file.file.read(1024 * 1024):
            written += len(chunk)
            if written > MAX_UPLOAD_BYTES:
                out.close()
                os.remove(path)
                raise HTTPException(413, "The file is larger than 150 MB.")
            out.write(chunk)
    try:
        preview = csv_import.inspect_csv(path)
    except ValueError as error:
        os.remove(path)
        raise HTTPException(400, str(error)) from None
    token = store.add_pending(user["id"], name[:200], path)
    return {"token": token, "file_name": name[:200], **preview}


@app.post("/api/owner/upload/{token}/confirm")
def confirm_upload(token: str, body: ConfirmBody, user: Dict[str, Any] = Depends(owner_only)):
    pending = store.pending(token, user["id"])
    if not pending:
        raise HTTPException(404, "This upload has expired. Please choose the file again.")
    db_file = f"owner_{user['id']}_{secrets.token_hex(8)}.db"
    out_path = os.path.join(app_dir(), "owners", db_file)
    try:
        stats = csv_import.build_owner_db(pending["path"], body.mapping, body.day_first, out_path, body.currency)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    store.save_dataset(user["id"], pending["file_name"], db_file, stats)
    store.finish_pending(token)
    store.log(user["id"], "upload", f"Uploaded {pending['file_name']}: {stats['rows_sales']:,} sales, {stats['rows_returns']:,} returns, {stats['rows_skipped']:,} skipped", stats)
    return {"dataset": _public_dataset(store.dataset(user["id"]))}


# ------------------------------------------------------------------ asking
def _run_spec(user: Dict[str, Any], dataset: Dict[str, Any], question: str, spec: Dict[str, Any]) -> Dict[str, Any]:
    try:
        answer = assistant.run(spec, dataset)
    except (UnsafeSQL, QueryTimeout, MissingSlot, ValueError, KeyError) as error:
        store.log(user["id"], "error", f"Query failed for: {question}", {"error": f"{type(error).__name__}: {error}", "spec": spec})
        raise HTTPException(500, "Sorry, I could not get that answer. Nothing was changed.") from None
    store.log(user["id"], "query_run", f"{answer['title']}", {"question": question, "query_type": spec["query_type"], "sql": answer["sql"], "headline": answer["headline"],
                                                               "columns": answer["columns"], "rows": answer["rows"][:20], "used": answer["used"], "notes": answer["notes"]})
    return answer


@app.post("/api/owner/ask")
def ask(body: AskBody, user: Dict[str, Any] = Depends(owner_only)):
    question = re.sub(r"\s+", " ", body.question).strip()
    if not question:
        raise HTTPException(400, "Please type a question.")
    dataset = store.dataset(user["id"])
    if not dataset:
        raise HTTPException(409, "Please upload your CSV file first.")
    ready.wait(timeout=240)
    if not ready.is_set():
        raise HTTPException(503, "The assistant is still starting. Please try again in a minute.")
    try:
        result = assistant.ask(question, dataset)
        suggestions = []
        for spec in result["specs"]:
            suggestions.append({"id": store.add_suggestion(user["id"], question, spec), **assistant.describe(spec)})
    except (UnsafeSQL, QueryTimeout, ValueError, KeyError, sqlite3.Error) as error:
        store.log(user["id"], "error", f"Could not process: {question}", {"error": f"{type(error).__name__}: {error}"})
        raise HTTPException(500, "Sorry, I could not process that question. Nothing was changed.") from None
    store.log(user["id"], "question", question, {"kind": result["kind"], "reason": result["reason"], "message": result["message"], **result["trace"],
                                                 "suggestions": [s["title"] for s in suggestions]})
    answer = _run_spec(user, dataset, question, result["specs"][0]) if result["run_first"] else None
    return {"question": question, "kind": result["kind"], "message": result["message"], "suggestions": suggestions, "active": suggestions[0]["id"] if answer else None,
            "answer": answer, "trace": result["trace"]}


@app.post("/api/owner/suggestions/{suggestion_id}/run")
def run_suggestion(suggestion_id: str, user: Dict[str, Any] = Depends(owner_only)):
    saved = store.suggestion(suggestion_id, user["id"])
    dataset = store.dataset(user["id"])
    if not saved or not dataset:
        raise HTTPException(404, "This suggestion is no longer available. Please ask again.")
    return {"active": suggestion_id, "answer": _run_spec(user, dataset, saved["question"], saved["spec"])}


@app.get("/api/owner/history")
def history(user: Dict[str, Any] = Depends(owner_only)):
    return {"events": [{"id": e["id"], "question": e["summary"], "kind": e["detail"].get("kind"), "created_at": e["created_at"]}
                       for e in store.events(user["id"], ["question"], 30)]}


# ------------------------------------------------------------------ admin
@app.get("/api/admin/overview")
def admin_overview(_: Dict[str, Any] = Depends(admin_only)):
    return {"counts": store.counts(), "owners": store.owners()}


@app.get("/api/admin/activity")
def admin_activity(user_id: Optional[int] = None, limit: int = 100, group: Optional[Literal["accounts", "uploads", "questions", "errors"]] = None,
                   _: Dict[str, Any] = Depends(admin_only)):
    return {"events": store.events(user_id, ACTIVITY_GROUPS.get(group), max(1, limit))}


def _csv_cell(value: Any) -> Any:
    """Text typed by users must not turn into a formula when the file is opened in a spreadsheet."""
    return "'" + value if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


@app.get("/api/admin/database/{table}")
def admin_database(table: Literal["activity", "owners"], owner_id: Optional[int] = None, search: str = "", since: Optional[datetime] = None,
                   until: Optional[datetime] = None, offset: int = 0, _: Dict[str, Any] = Depends(admin_only)):
    return store.database(table, owner_id, search[:100], since, until, PREVIEW_ROWS, min(max(0, offset), 2**31))


@app.get("/api/admin/database/{table}/export")
def admin_database_export(table: Literal["activity", "owners"], owner_id: Optional[int] = None, search: str = "", since: Optional[datetime] = None,
                          until: Optional[datetime] = None, admin: Dict[str, Any] = Depends(admin_only)):
    found = store.database(table, owner_id, search[:100], since, until, EXPORT_ROWS, 0)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(found["columns"])
    writer.writerows([_csv_cell(value) for value in row] for row in found["rows"])
    store.log(admin["id"], "admin_view", f"Downloaded the {table} database ({len(found['rows'])} rows)", {"table": table})
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",           # the BOM lets Excel read ₹ correctly
                    headers={"Content-Disposition": f'attachment; filename="stockql_{table}.csv"'})


@app.post("/api/admin/compare")
def admin_compare(body: AskBody, admin: Dict[str, Any] = Depends(admin_only)):
    question = re.sub(r"\s+", " ", body.question).strip()
    if not question:
        raise HTTPException(400, "Please type a question.")
    ready.wait(timeout=240)
    if not ready.is_set():
        raise HTTPException(503, "The assistant is still starting. Please try again in a minute.")
    try:
        result = assistant.compare(question)
    except (UnsafeSQL, QueryTimeout, ValueError, KeyError, sqlite3.Error) as error:
        store.log(admin["id"], "error", f"Could not compare: {question}", {"error": f"{type(error).__name__}: {error}"})
        raise HTTPException(500, "Sorry, I could not compare that question. Nothing was changed.") from None
    store.log(admin["id"], "compare", question, {"route": result["route"], "same_decision": result["same_decision"],
                                                 "decisions": {m["key"]: {"risk": m["risk"], "threshold": m["threshold"], "decision": m["decision"], "outcome": m["outcome"]} for m in result["methods"]}})
    return result


@app.get("/api/admin/owners/{user_id}/data")
def admin_owner_data(user_id: int, table: Literal["sales", "returns", "products"] = "sales", offset: int = 0, admin: Dict[str, Any] = Depends(admin_only)):
    target = store.user(user_id)
    dataset = store.dataset(user_id)
    if not target or target["role"] != "owner" or not dataset:
        raise HTTPException(404, "This owner has no uploaded data.")
    offset = min(max(0, offset), 2**31)
    connection = sqlite3.connect(f"file:{os.path.abspath(dataset['path'])}?mode=ro", uri=True)
    try:
        total = connection.execute(DATA_COUNTS[table]).fetchone()[0]
        cursor = connection.execute(DATA_PAGES[table], (PREVIEW_ROWS, offset))
        columns, rows = [d[0] for d in cursor.description], cursor.fetchall()
    finally:
        connection.close()
    if offset == 0:
        store.log(admin["id"], "admin_view", f"Viewed {table} of {target['email']}", {"owner_id": user_id, "table": table})
    return {"owner": target, "file_name": dataset["file_name"], "stats": dataset["stats"], "table": table, "total": total, "offset": offset,
            "page_size": PREVIEW_ROWS, "columns": columns, "rows": rows}
