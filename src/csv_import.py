"""
csv_import.py
-------------
Turns an owner's CSV file into a private SQLite database with the SAME tables as db/kirana.db, so the seven safe query templates
and the SQL validator work on it unchanged.

  1. inspect_csv()      reads the first rows and guesses which column is the date, product, quantity, price, and so on
  2. the owner confirms or corrects that guess on screen
  3. build_owner_db()   cleans the file with the same ideas as src/clean_data.py and writes the database

Rules (every skipped row is counted and reported to the owner)
  - Required columns: date, product, quantity, price. Optional: stock code, invoice, customer, country.
  - A negative quantity is a return. A zero or decimal quantity, a price of zero or less, an unreadable date or a blank product is skipped.
    (Decimal quantities such as 1.5 kg are not supported: the answer layer reports whole units.)
  - With no invoice column, each row counts as one invoice.
  - Dates such as 03/04/2024 are ambiguous, so the owner chooses day-first or month-first (day-first is the default for India).
"""

import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

REQUIRED = ("date", "product", "quantity", "price")
OPTIONAL = ("code", "invoice", "customer", "country")
ROLES = REQUIRED + OPTIONAL
CURRENCIES = ("₹", "$", "£", "€")
SYNONYMS = {
    "date": ["date", "invoicedate", "saledate", "orderdate", "billdate", "transactiondate", "datetime", "soldon", "tarikh", "dinanka"],
    "product": ["product", "productname", "description", "item", "itemname", "itemdescription", "name", "goods", "saman", "vastu"],
    "quantity": ["quantity", "qty", "units", "unitssold", "quantitysold", "qtysold", "count", "nos", "pieces", "pcs"],
    "price": ["price", "unitprice", "sellingprice", "saleprice", "rate", "mrp", "priceperunit", "unitcost", "keemat", "bele"],
    "code": ["stockcode", "productcode", "itemcode", "sku", "code", "barcode", "productid", "itemid"],
    "invoice": ["invoice", "invoiceno", "invoicenumber", "invoiceid", "billno", "billnumber", "bill", "orderid", "orderno", "receiptno", "transactionid"],
    "customer": ["customer", "customerid", "customername", "customerno", "clientid", "client", "buyer", "grahak"],
    "country": ["country", "nation"],
}
PRICE_JUNK = re.compile(r"(?i)rs\.?|inr|[₹$£€,\s]")
CODE_OK = re.compile(r"^[A-Za-z0-9]{1,12}$")
ISO_START = r"^\s*\d{4}-\d{1,2}-\d{1,2}"
OWNER_SCHEMA = """
CREATE TABLE products (stock_code TEXT PRIMARY KEY, description TEXT NOT NULL);
CREATE TABLE sales (invoice TEXT NOT NULL, stock_code TEXT NOT NULL REFERENCES products(stock_code), quantity INTEGER NOT NULL CHECK (quantity > 0),
                    unit_price REAL NOT NULL CHECK (unit_price > 0), invoice_date TEXT NOT NULL, customer_id TEXT, country TEXT NOT NULL);
CREATE TABLE returns (invoice TEXT NOT NULL, stock_code TEXT NOT NULL REFERENCES products(stock_code), quantity INTEGER NOT NULL CHECK (quantity > 0),
                      unit_price REAL NOT NULL CHECK (unit_price > 0), invoice_date TEXT NOT NULL, customer_id TEXT, country TEXT NOT NULL);
CREATE VIEW sales_revenue AS SELECT *, quantity * unit_price AS revenue FROM sales;
"""
OWNER_INDEXES = """
CREATE INDEX idx_sales_product_date ON sales(stock_code, invoice_date);
CREATE INDEX idx_sales_date ON sales(invoice_date);
CREATE INDEX idx_sales_cust ON sales(customer_id);
CREATE INDEX idx_returns_product ON returns(stock_code);
CREATE INDEX idx_returns_date ON returns(invoice_date);
"""


def _read(path: str, **kwargs) -> pd.DataFrame:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=encoding, on_bad_lines="skip", **kwargs)
        except UnicodeDecodeError:
            continue
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as error:
            raise ValueError("This file could not be read as a CSV.") from error
    raise ValueError("This file's text encoding could not be read.")


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def guess_mapping(columns: List[str]) -> Dict[str, Optional[str]]:
    """Exact synonym matches first (so 'InvoiceDate' is the date, not the invoice), then names that contain a synonym."""
    mapping: Dict[str, Optional[str]] = {role: None for role in ROLES}
    free = list(columns)
    for role in ROLES:
        for synonym in SYNONYMS[role]:
            hit = next((c for c in free if _norm(c) == synonym), None)
            if hit is not None:
                mapping[role] = hit
                free.remove(hit)
                break
    for role in ROLES:
        if mapping[role] is None:
            hit = next((c for c in free if any(len(s) >= 4 and s in _norm(c) for s in SYNONYMS[role])), None)
            if hit is not None:
                mapping[role] = hit
                free.remove(hit)
    return mapping


def guess_day_first(values: List[str]) -> Tuple[bool, bool]:
    """(day_first, certain). A first number above 12 proves day-first; a second number above 12 proves month-first."""
    day, month = False, False
    for value in values:
        m = re.match(r"^\s*(\d{1,2})[/\-.](\d{1,2})[/\-.]\d{2,4}", str(value))
        if m:
            day = day or int(m.group(1)) > 12
            month = month or int(m.group(2)) > 12
    if day != month:
        return day, True
    return True, False


def guess_currency(values: List[str]) -> str:
    """The symbol written in the price column; rupees if none is written (the app is for kirana shops). The owner can change it."""
    text = " ".join(str(v) for v in values[:500])
    for symbol in ("£", "$", "€"):
        if symbol in text:
            return symbol
    return "₹"


def inspect_csv(path: str) -> Dict[str, Any]:
    frame = _read(path, nrows=500)
    if frame.empty or len(frame.columns) < 4:
        raise ValueError("The file needs a header row and at least four columns: date, product, quantity and price.")
    columns = [str(c) for c in frame.columns]
    mapping = guess_mapping(columns)
    day_first, certain = True, False
    if mapping["date"]:
        day_first, certain = guess_day_first(frame[mapping["date"]].tolist())
        if frame[mapping["date"]].str.match(ISO_START).all():
            certain = True
    return {"columns": columns, "mapping": mapping, "day_first": day_first, "date_format_certain": certain, "sample": frame.head(5).values.tolist(),
            "required": list(REQUIRED), "optional": list(OPTIONAL), "currency": guess_currency(frame[mapping["price"]].tolist()) if mapping["price"] else "₹",
            "currencies": list(CURRENCIES)}


def check_mapping(mapping: Dict[str, Optional[str]], columns: List[str]) -> Dict[str, str]:
    clean = {role: mapping.get(role) for role in ROLES if mapping.get(role)}
    missing = [role for role in REQUIRED if role not in clean]
    if missing:
        raise ValueError("Please choose a column for: " + ", ".join(missing) + ".")
    unknown = [c for c in clean.values() if c not in columns]
    if unknown:
        raise ValueError("Unknown column: " + ", ".join(unknown))
    if len(set(clean.values())) != len(clean):
        raise ValueError("Each column can be used only once.")
    return clean


def _dates(values: pd.Series, day_first: bool) -> pd.Series:
    values = values.astype(str).str.strip()
    iso = values.str.match(ISO_START)
    parts = []
    if iso.any():
        parts.append(pd.to_datetime(values[iso], format="ISO8601", errors="coerce"))
    if (~iso).any():
        parts.append(pd.to_datetime(values[~iso], format="mixed", dayfirst=day_first, errors="coerce"))
    return pd.concat(parts).reindex(values.index)


def build_owner_db(csv_path: str, mapping: Dict[str, Optional[str]], day_first: bool, out_path: str, currency: str = "₹") -> Dict[str, Any]:
    if currency not in CURRENCIES:
        raise ValueError("Please choose a currency.")
    header = [str(c) for c in _read(csv_path, nrows=1).columns]
    chosen = check_mapping(mapping, header)
    raw = _read(csv_path, usecols=list(chosen.values()))
    rows_read = len(raw)
    frame = pd.DataFrame({role: raw[column].astype(str).str.strip() for role, column in chosen.items()})

    dates = _dates(frame["date"], day_first)
    quantity = pd.to_numeric(frame["quantity"].str.replace(",", "", regex=False), errors="coerce")
    price = pd.to_numeric(frame["price"].str.replace(PRICE_JUNK, "", regex=True), errors="coerce")
    reasons = {"unreadable date": dates.isna(), "blank product": frame["product"].eq(""), "quantity not a number": quantity.isna(),
               "zero or decimal quantity": quantity.notna() & (quantity.eq(0) | quantity.mod(1).ne(0)),
               "price missing or not above zero": ~(price > 0)}
    bad = pd.Series(False, index=frame.index)
    skipped = {}
    for reason, mask in reasons.items():
        fresh = mask & ~bad                                                       # each skipped row is counted under its first reason
        if fresh.any():
            skipped[reason] = int(fresh.sum())
        bad |= mask
    good = frame[~bad].copy()
    if good.empty:
        raise ValueError("No usable rows were found. Check the column choices and the date format.")
    good["when"], good["qty"], good["unit"] = dates[~bad], quantity[~bad].astype(int), price[~bad].astype(float)
    if not (good["qty"] > 0).any():
        raise ValueError("The file has no sales rows (every quantity is negative).")

    # one stable code per product: the owner's code if it is usable, otherwise a generated one
    codes = good["code"].str.upper() if "code" in good else pd.Series("", index=good.index)
    usable = codes.str.fullmatch(CODE_OK.pattern)
    names = good["product"].str.upper().str.replace(r"\s+", " ", regex=True)
    generated = {name: f"X{i:05d}" for i, name in enumerate(sorted(set(names[~usable])), 1)}
    good["stock_code"] = codes.where(usable, names.map(generated))
    catalogue = (good.groupby(["stock_code", "product"]).size().reset_index(name="n").sort_values("n", ascending=False)
                 .drop_duplicates("stock_code")[["stock_code", "product"]].rename(columns={"product": "description"}))

    blank = lambda name: good[name].where(good[name].ne(""), None) if name in good else pd.Series(None, index=good.index, dtype=object)
    row_ids = pd.Series([f"L{i}" for i in range(1, len(good) + 1)], index=good.index)
    invoice = blank("invoice")
    table = pd.DataFrame({"invoice": invoice.astype(object).where(invoice.notna(), row_ids), "stock_code": good["stock_code"], "quantity": good["qty"].abs(), "unit_price": good["unit"],
                          "invoice_date": good["when"].dt.strftime("%Y-%m-%d %H:%M:%S"), "customer_id": blank("customer").astype(object),
                          "country": blank("country").astype(object).where(blank("country").notna(), "Unknown")})
    sales, returns = table[good["qty"] > 0], table[good["qty"] < 0]

    connection = sqlite3.connect(out_path)
    try:
        connection.executescript(OWNER_SCHEMA)
        catalogue.to_sql("products", connection, if_exists="append", index=False)
        sales.to_sql("sales", connection, if_exists="append", index=False, chunksize=50000)
        if len(returns):
            returns.to_sql("returns", connection, if_exists="append", index=False, chunksize=50000)
        connection.executescript(OWNER_INDEXES)
        connection.commit()
    except Exception:
        connection.close()
        if os.path.exists(out_path):
            os.remove(out_path)
        raise
    connection.close()
    return {"rows_read": rows_read, "rows_sales": len(sales), "rows_returns": len(returns), "rows_products": len(catalogue), "rows_skipped": int(bad.sum()), "skipped": skipped,
            "date_min": sales["invoice_date"].min()[:10], "date_max": sales["invoice_date"].max()[:10], "day_first": bool(day_first), "currency": currency, "mapping": chosen,
            "has_invoice_column": "invoice" in chosen, "has_customer_column": "customer" in chosen}
