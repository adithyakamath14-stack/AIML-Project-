"""
label_calibration.py
--------------------
Your team writes the correct answers for the calibration questions with this tool. For each question, type the numbers
of the columns a correct query needs. Your work is saved after every question, so you can stop and continue later.

    python src/nlq/label_calibration.py

Do not ask an AI for these answers: the calibration is only meaningful if people decide them.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nlq import config  # noqa: E402

# One entry per choice. Join keys (stock_code) are left out on purpose.
COLUMNS = (
    ("products.description", "product name"),
    ("sales.invoice", "sales invoice number (use for counting orders)"),
    ("sales.quantity", "units sold"),
    ("sales.unit_price", "price of one unit"),
    ("sales.invoice_date", "date of a sale"),
    ("sales.customer_id", "customer who bought"),
    ("sales.country", "customer's country (sales)"),
    ("sales_revenue.revenue", "money earned (revenue)"),
    ("returns.invoice", "return invoice number"),
    ("returns.quantity", "units returned"),
    ("returns.unit_price", "price of one returned unit"),
    ("returns.invoice_date", "date of a return"),
    ("returns.customer_id", "customer who returned"),
    ("returns.country", "customer's country (returns)"),
)
RULES = """
How to choose:
  - Pick every column a correct query must read, including columns used only to filter (for example the date).
  - For money, pick 'money earned (revenue)', not units and price.
  - If the question names a product or asks to list products, pick 'product name'.
  - Counting orders needs the invoice number.
"""


def load(path: str = config.CALIBRATION_FILE) -> list:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def save(items: list, path: str = config.CALIBRATION_FILE) -> None:
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def parse(typed: str) -> list:
    numbers = [part for part in typed.replace(",", " ").split()]
    if not numbers or not all(n.isdigit() and 1 <= int(n) <= len(COLUMNS) for n in numbers):
        return []
    return sorted({COLUMNS[int(n) - 1][0] for n in numbers})


def redo_ids(arguments: list, items: list) -> set:
    """`--redo cal03 cal04` asks those questions again, even though they have answers."""
    if not arguments:
        return set()
    known = {item["id"] for item in items}
    wanted = {a.strip(",").lower() for a in arguments[1:]}
    if arguments[0] != "--redo" or not wanted or wanted - known:
        sys.exit("Use:  python src/nlq/label_calibration.py --redo cal03 cal04   (ids run from cal01 to cal40)")
    return wanted


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    items = load()
    name = input("Your name or initials: ").strip()
    if not name:
        sys.exit("A name is needed, so we know a person made the choices.")
    print(RULES)
    redo = redo_ids(sys.argv[1:], items)
    for position, item in enumerate(items, 1):
        if (item["id"] not in redo) if redo else bool(item.get("gold_columns")):
            continue
        print(f"\nQuestion {position} of {len(items)} ({item['id']}): {item['question']}")
        for number, (_, meaning) in enumerate(COLUMNS, 1):
            print(f"  {number:>2}. {meaning}")
        if item.get("gold_columns"):
            current = [str(n) for n, (column, _) in enumerate(COLUMNS, 1) if column in item["gold_columns"]]
            print(f"Your current answer: {' '.join(current)}   (type s to keep it)")
        while True:
            typed = input("Numbers, separated by spaces (s = skip, q = quit): ").strip().lower()
            if typed == "q":
                return
            if typed == "s":
                break
            chosen = parse(typed)
            if chosen:
                item["gold_columns"], item["labelled_by"] = chosen, name
                save(items)
                break
            print("Please type numbers from the list.")
    done = sum(bool(item.get("gold_columns")) for item in items)
    print(f"\n{done} of {len(items)} questions have answers.")
    if done == len(items):
        print("Next step:  python src/nlq/calibrate.py")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Your answers so far are saved.")
