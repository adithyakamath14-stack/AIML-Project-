"""
review_benchmark.py
-------------------
Your team checks the AI-drafted benchmark here, one question at a time: is the category right, and does each correct query
really answer that meaning? Saved after every question, so you can stop and continue.

    python src/nlq/review_benchmark.py

Do this BEFORE looking at any benchmark result. Do not change questions after seeing results.
"""

import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sql_validator as sv  # noqa: E402
from nlq import benchmark as bm  # noqa: E402
from nlq import config, sql_guard  # noqa: E402


def save(items: list, path: str = config.BENCHMARK_FILE) -> None:
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


SAMPLE_SEED = 7
CHECKLIST = """For each one, check before typing y:
  1. the dates in the SQL match the meaning
  2. it measures the right thing: units (quantity), money (revenue) or orders (COUNT(DISTINCT invoice))
  3. any product, country or customer filter is right
  (for 'unanswerable': sales and returns data really cannot answer it)"""


def sample_ids(items: list, size: int) -> list:
    """The same random questions every time, spread over the three categories in proportion."""
    chooser = random.Random(SAMPLE_SEED)
    picked = []
    for category in bm.CATEGORIES:
        group = [item["id"] for item in items if item["category"] == category]
        picked += chooser.sample(group, max(1, round(size * len(group) / len(items))))
    return sorted(picked)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    items = bm.load()
    size = 0
    if sys.argv[1:]:
        if sys.argv[1] != "--sample" or len(sys.argv) != 3 or not sys.argv[2].isdigit() or not 3 <= int(sys.argv[2]) <= len(items):
            sys.exit("Use:  python src/nlq/review_benchmark.py            (all unchecked questions)\n"
                     "      python src/nlq/review_benchmark.py --sample 10  (careful check of 10 random questions)")
        size = int(sys.argv[2])
    chosen = set(sample_ids(items, size)) if size else None
    field = "careful_check_by" if size else "verified_by"
    name = input("Your name or initials: ").strip()
    if not name:
        sys.exit("A name is needed, so we know a person checked the questions.")
    if size:
        print(CHECKLIST)
    for position, item in enumerate(items, 1):
        if (chosen is not None and item["id"] not in chosen) or item.get(field):
            continue
        print(f"\n{'=' * 70}\n{position} of {len(items)}  [{item['category']}]  {item['question']}")
        if item["category"] == "unanswerable":
            print("Claim: this data CANNOT answer it (it only has sales and returns).")
        for one in item["interpretations"]:
            print(f"\n  Meaning '{one['key']}'{' (the owner means this one)' if one['key'] == item['intended'] else ''}: {one['meaning']}")
            print(f"  SQL: {one['sql']}")
            _, columns, rows = sql_guard.run(one["sql"], sv.DB_PATH)
            print(f"  Result ({len(rows)} rows): {rows[:5]}")
        typed = input("\nCorrect? (y = yes, n = no, q = quit): ").strip().lower()
        if typed == "q":
            break
        if typed == "y":
            item[field], item["review_note"] = name, ""
        elif typed == "n":
            item["review_note"] = input("What is wrong? ").strip() or "marked wrong"
        else:
            print("Skipped. Only y or n is recorded.")
            continue
        save(items)
    done = [item["id"] for item in items if item.get(field) and (chosen is None or item["id"] in chosen)]
    wrong = [item["id"] for item in items if item["review_note"]]
    print(f"\n{'Carefully checked' if size else 'Verified'}: {len(done)} of {len(chosen) if chosen else len(items)}.")
    if wrong:
        print(f"Marked as wrong: {wrong}. These must be fixed before the real run.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Your checks so far are saved.")
