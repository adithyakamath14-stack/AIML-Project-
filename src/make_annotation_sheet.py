"""
make_annotation_sheet.py
------------------------
Builds the BLIND sheet for the second annotator (inter-annotator agreement, Day 10).

What it does
  1. Picks 100 questions from data/questions.csv for the second annotator to label independently.
       - at most ONE question per family (paraphrases would make agreement look better than it is)
       - 35 SQL / 35 GENERAL / 30 CLARIFY, with extra Hinglish and Kannada so each language has a
         usable number of rows (about 56 English / 23 Hinglish / 21 Kannada)
       - hard cases first (no_keywords, stock_word, partial_match, vague, ...), and a spread over
         the query types and the reasons for CLARIFY
       - never a template question, and never a question that is quoted in the guidelines
         (the annotator reads the guidelines, so a quoted example would give the answer away)
  2. Writes data/annotation/second_annotator_sheet.xlsx
       - codes A001..A100 in random order instead of the real ids, no labels, no notes
       - drop-down lists for the answers, plus a "READ ME" tab with the rules
  3. Writes data/annotation/private/agreement_key.csv  (code -> id). DO NOT SHARE THIS FILE.

Run from the project root:   python src/make_annotation_sheet.py
To rebuild (changes the sheet): python src/make_annotation_sheet.py --force
"""

import argparse
import os
import random
import sys

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

QUESTIONS_PATH = "data/questions.csv"
SHEET_PATH = "data/annotation/second_annotator_sheet.xlsx"
KEY_PATH = "data/annotation/private/agreement_key.csv"
DOCS_TO_HIDE = ["docs/annotation_guidelines.md", "docs/query_types.md"]    # questions quoted here are excluded
SEED = 2026

# How many questions per (route, language). Total 100.
QUOTA = {("SQL", "en"): 20, ("SQL", "hinglish"): 8, ("SQL", "kannada"): 7,
         ("GENERAL", "en"): 20, ("GENERAL", "hinglish"): 8, ("GENERAL", "kannada"): 7,
         ("CLARIFY", "en"): 16, ("CLARIFY", "hinglish"): 7, ("CLARIFY", "kannada"): 7}
RARE_HARD = {"no_keywords", "stock_word", "partial_match"}          # the thin groups: pick these first
QUERY_TYPES = ["top_products", "total_revenue", "product_sales", "slow_or_unsold_products",
               "sales_by_period", "top_customers", "returns_summary"]

parser = argparse.ArgumentParser()
parser.add_argument("--force", action="store_true", help="rebuild the sheet (the annotator would need the new one)")
args = parser.parse_args()
if os.path.exists(SHEET_PATH) and not args.force:
    sys.exit(f"{SHEET_PATH} already exists. If it has been sent out, do NOT rebuild it. Use --force only to start over.")


def note(notes, key):
    for token in notes.split(";"):
        if token.startswith(key + "="):
            return token.split("=", 1)[1]
    return ""


df = pd.read_csv(QUESTIONS_PATH, dtype=str, keep_default_na=False)
df["lang"] = df["notes"].apply(lambda n: note(n, "lang"))
df["sub"] = df["notes"].apply(lambda n: note(n, "sub"))
df["hard"] = df["notes"].apply(lambda n: note(n, "hard"))
df["src"] = df["notes"].apply(lambda n: note(n, "src"))
df["group"] = df["query_type"].where(df["route"] == "SQL", df["sub"])       # kind of question, for spreading the sample

# Exclude template questions and any question that is quoted in the guidelines.
hidden_text = " ".join(open(p, encoding="utf-8").read().lower() for p in DOCS_TO_HIDE)
quoted = df["question"].str.lower().apply(lambda q: q.strip(" ?.!") in hidden_text)
pool = df[(df["src"] != "template") & ~quoted].copy()
print(f"{len(df)} questions; {int(quoted.sum())} quoted in the guidelines and {int((df['src'] == 'template').sum())} template questions excluded; {len(pool)} left")

rng = random.Random(SEED)
pool["tiebreak"] = [rng.random() for _ in range(len(pool))]
pool["priority"] = pool["hard"].apply(lambda h: 0 if h in RARE_HARD else (1 if h else 2))

chosen, used_families = [], set()
# Fill the scarce cells first so common cells cannot use up their families.
cells = sorted(QUOTA, key=lambda c: len(pool[(pool["route"] == c[0]) & (pool["lang"] == c[1])]))
for route, lang in cells:
    cell = pool[(pool["route"] == route) & (pool["lang"] == lang)].sort_values(["priority", "tiebreak"])
    by_group = {g: list(rows.itertuples()) for g, rows in cell.groupby("group")}
    order = sorted(by_group)
    picked = []
    while len(picked) < QUOTA[(route, lang)] and any(by_group.values()):
        for g in order:                                   # one from each kind of question in turn
            while by_group[g] and by_group[g][0].family_id in used_families:
                by_group[g].pop(0)
            if by_group[g] and len(picked) < QUOTA[(route, lang)]:
                row = by_group[g].pop(0)
                picked.append(row)
                used_families.add(row.family_id)
    if len(picked) < QUOTA[(route, lang)]:
        print(f"  WARNING: only {len(picked)} of {QUOTA[(route, lang)]} found for {route}/{lang}")
    chosen += picked

sample = df[df["id"].isin([r.id for r in chosen])].sample(frac=1, random_state=SEED).reset_index(drop=True)
sample["code"] = [f"A{i:03d}" for i in range(1, len(sample) + 1)]

os.makedirs(os.path.dirname(KEY_PATH), exist_ok=True)
sample[["code", "id", "family_id"]].to_csv(KEY_PATH, index=False)

# ---------------- the Excel sheet ----------------
wb = Workbook()
readme = wb.active
readme.title = "READ ME"
lines = [
    "SECOND ANNOTATOR: please read this first",
    "",
    "What this is: a shop owner types a question. A system must decide what to do with it. You label what the system SHOULD do.",
    "The shop's database is a retail transaction record (a UK gift wholesaler, used as a stand-in for a kirana store). Questions are in English, Hinglish (Hindi in English letters) or Kannada (in English letters).",
    "",
    "THE DATABASE HAS: products (code and name), sales (product, quantity, price, date, customer number, country), returns (the same).",
    "THE DATABASE DOES NOT HAVE: stock levels, cost price or profit, suppliers, categories or brands, customer names or phone numbers, cities or branches, discounts, payments or credit, staff, expiry dates. It cannot predict the future and it cannot change data.",
    "",
    "For every row, choose ROUTE (column C) from the drop-down list:",
    "  SQL      = the database can answer it with ONE of the 7 query types below, using only what it has. A missing time period or count is fine (defaults are used).",
    "  GENERAL  = no shop data is needed: a definition, general advice, a greeting, thanks, 'what can you do?', or chit-chat and unrelated topics (weather, jokes, cricket).",
    "  CLARIFY  = anything else: too vague to answer, needs data the database does not have, a question the 7 types cannot answer, a product that does not exist, a request to change or delete data, or a time phrase such as a quarter or a season.",
    "  CANNOT_READ = you cannot understand the language of this row. Leave query_type empty.",
    "",
    "If you chose SQL, also choose QUERY_TYPE (column D):",
    "  top_products = best sellers / most sold items           total_revenue = total money from sales",
    "  product_sales = sales of ONE named product                slow_or_unsold_products = items that do not sell / sell least",
    "  sales_by_period = sales per day, week or month           top_customers = biggest customers",
    "  returns_summary = returned items (count or value)",
    "",
    "Rules of thumb:",
    "  - 'What is X?' (a definition) is GENERAL. 'What is MY X?' (shop data) is SQL or CLARIFY.",
    "  - Words like 'good', 'best', 'doing well', 'recently' with nothing concrete: CLARIFY. But 'best selling' or 'top' = SQL.",
    "  - A question that sounds like a database question but needs data the database does not have: CLARIFY.",
    "  - If you are torn between two labels, pick the SAFER one (CLARIFY is safer than SQL) and put Y in the 'unsure' column.",
    "  - Use the comment column for anything you want to tell us. Comments are optional.",
    "",
    "Please do NOT: open any other file from the project, look up the questions anywhere, or discuss rows with the first annotator until both of you have finished.",
    "Full rules (optional reading, for edge cases): docs/annotation_guidelines.md, sections 1 and 2.",
    "Time needed: about 40 to 60 minutes. When done, save the file and send it back unchanged in layout (same columns, same codes).",
]
for i, text in enumerate(lines, 1):
    readme.cell(row=i, column=1, value=text).alignment = Alignment(wrap_text=True, vertical="top")
readme["A1"].font = Font(bold=True, size=14)
readme.column_dimensions["A"].width = 150

ws = wb.create_sheet("Questions")
headers = ["code", "question", "route", "query_type", "unsure", "comment"]
ws.append(headers)
for cell in ws[1]:
    cell.font = Font(bold=True)
    cell.fill = PatternFill("solid", fgColor="DDEBF7")
for r in sample.itertuples():
    ws.append([r.code, r.question, None, None, None, None])
ws.freeze_panes = "A2"
for column, width in zip("ABCDEF", (8, 80, 16, 26, 9, 40)):
    ws.column_dimensions[column].width = width
for row in ws.iter_rows(min_row=2):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")
last = len(sample) + 1
for column, options in (("C", "SQL,GENERAL,CLARIFY,CANNOT_READ"), ("D", ",".join(QUERY_TYPES)), ("E", "Y")):
    validation = DataValidation(type="list", formula1=f'"{options}"', allow_blank=True)
    ws.add_data_validation(validation)
    validation.add(f"{column}2:{column}{last}")

os.makedirs(os.path.dirname(SHEET_PATH), exist_ok=True)
wb.save(SHEET_PATH)

print(f"\nWrote {SHEET_PATH} ({len(sample)} questions) and {KEY_PATH}")
print("Composition of the sample (this is NOT shown to the annotator):")
print("  route    :", dict(sample["route"].value_counts()))
print("  language :", dict(sample["lang"].value_counts()))
print("  SQL types:", dict(sample[sample["route"] == "SQL"]["query_type"].value_counts()))
print("  CLARIFY  :", dict(sample[sample["route"] == "CLARIFY"]["sub"].value_counts()))
print("  GENERAL  :", dict(sample[sample["route"] == "GENERAL"]["sub"].value_counts()))
print("  hard     :", dict(sample[sample["hard"] != ""]["hard"].value_counts()), "| typo rows:", int(sample["notes"].str.contains("typo").sum()))
print("  splits   :", end=" ")
splits = pd.read_csv("data/splits/splits.csv", dtype=str)
print(dict(sample.merge(splits[["id", "split"]], on="id")["split"].value_counts()))
