"""
cli.py
------
Try "Ask Your Shop" in the terminal, on the research database. Run from the project folder:

    python src/nlq/cli.py "Who was my best customer last month?"

When it asks a follow-up question, type the number of your answer.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sql_validator as sv  # noqa: E402
from nlq import engine  # noqa: E402
from nlq.schemas import Choice  # noqa: E402


def show(response: engine.Response) -> None:
    badge = " (offline mode)" if response.offline else ""
    print(f"\n[{response.kind}]{badge} {response.message}")
    if response.kind == "answer":
        print("\n" + " | ".join(response.columns))
        for row in response.rows[:10]:
            print(" | ".join(str(value) for value in row))
        print(f"\nDates of this query: {response.date_range}")
        print(f"The data covers only: {response.data_range}")
        for assumption in response.assumptions:
            print(f"Note: {assumption}")
        if response.saved_by_surrogate:
            print("A doubt was settled by the extra check, so you were not asked.")
        print(f"\nSQL:\n{response.sql}")


def choose(response: engine.Response):
    clarification = response.clarification
    for number, option in enumerate(clarification.options, 1):
        print(f"  {number}. {option.label}")
    while True:
        typed = input("Type a number (or q to stop): ").strip().lower()
        if typed == "q":
            return None
        if typed.isdigit() and 1 <= int(typed) <= len(clarification.options):
            return Choice(term=clarification.term, option=clarification.options[int(typed) - 1])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    question = " ".join(sys.argv[1:]).strip() or input("Your question: ")
    choices = []
    while True:
        response = engine.ask(question, sv.DB_PATH, "£", choices=choices)
        show(response)
        if response.kind != "clarify":
            return
        picked = choose(response)
        if picked is None:
            return
        choices.append(picked)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
