"""
calibrate.py
------------
Finds the conformal threshold q_hat from the questions your team labelled. For each one it samples schema linking K times,
scores how often the needed columns were chosen, and saves q_hat to data/nlq_threshold.json.

    python src/nlq/calibrate.py

It uses K AI calls per question (120 for 40 questions) and waits whenever the free limit is reached, so it can take about
ten minutes or more. Replies are saved as it goes: running it again continues where it stopped and costs nothing for
questions already done.
"""

import json
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sql_validator as sv  # noqa: E402
from nlq import config, conformal, schema_catalog, uncertainty  # noqa: E402
from nlq.label_calibration import load  # noqa: E402
from nlq.llm_client import GeminiClient, LLMBadReply, LLMRateLimited, LLMUnavailable  # noqa: E402
from nlq.schemas import LinkSample  # noqa: E402

WAIT_SECONDS = 30
MAX_WAITS = 10
MINIMUM_QUESTIONS = 30


def gold(item: dict) -> list:
    return sorted({c for c in (uncertainty.canonical(name) for name in item["gold_columns"]) if c})


def sample_with_waits(question: str, schema_text: str, client) -> list:
    for _ in range(MAX_WAITS):
        try:
            return uncertainty.sample(question, schema_text, client)
        except LLMRateLimited as error:
            if "PerDay" in str(error):
                raise SystemExit("The daily free limit is used up. Run this again tomorrow; finished questions are saved.")
            print(f"  free limit reached, waiting {WAIT_SECONDS} s ...")
        except LLMUnavailable as error:
            if "No API key" in str(error) or str(error).startswith("ClientError"):      # waiting cannot fix a wrong or missing key
                raise SystemExit(f"The AI service refused the request: {str(error)[:200]}")
            print(f"  the AI service is busy or unreachable, waiting {WAIT_SECONDS} s ...")
        except LLMBadReply:
            print("  the reply was not usable, trying again ...")
        time.sleep(WAIT_SECONDS)
    raise SystemExit("Still not working after several waits. Run this again later; finished questions are saved.")


def score_all(items: list, schema_text: str, client, cache: dict, save_cache) -> list:
    rows = []
    for number, item in enumerate(items, 1):
        key = f"{client.model}|{config.SAMPLES}|{item['question']}"
        if key not in cache:
            print(f"{number}/{len(items)} {item['question']}")
            cache[key] = [one.model_dump() for one in sample_with_waits(item["question"], schema_text, client)]
            save_cache(cache)
        evidence = uncertainty.summarise([LinkSample.model_validate(one) for one in cache[key]])
        rows.append({"question": item["question"], "score": conformal.nonconformity(evidence.agreement, gold(item)), "gold": gold(item),
                     "agreement": evidence.agreement})
    return rows


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    items = [item for item in load() if item.get("gold_columns")]
    if len(items) < MINIMUM_QUESTIONS:
        sys.exit(f"Only {len(items)} questions are labelled. Label at least {MINIMUM_QUESTIONS} first: python src/nlq/label_calibration.py")
    cache = {}
    if os.path.exists(config.SCORES_FILE):
        with open(config.SCORES_FILE, encoding="utf-8") as handle:
            cache = json.load(handle)

    def save_cache(data):
        with open(config.SCORES_FILE, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)

    client = GeminiClient()
    rows = score_all(items, schema_catalog.render_for_llm(sv.DB_PATH, "£"), client, cache, save_cache)
    q_hat = conformal.quantile([row["score"] for row in rows], config.ALPHA)
    report = {"q_hat": q_hat, "alpha": config.ALPHA, "questions": len(rows), "runs": config.SAMPLES, "model": client.model,
              "temperature": config.SAMPLE_TEMPERATURE, "date": date.today().isoformat(),
              "score_counts": {f"{value:.2f}": sum(abs(row["score"] - value) < 1e-9 for row in rows) for value in sorted({row["score"] for row in rows})}}
    with open(config.THRESHOLD_FILE, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(f"\nq_hat = {q_hat:.3f} from {len(rows)} questions. Score counts: {report['score_counts']}")
    if q_hat >= 1:
        print("q_hat is 1: on some questions a needed column was never chosen, too often for a 90% promise. Report this result as it is.")
    print(f"Saved to {os.path.relpath(config.THRESHOLD_FILE, config.ROOT)}")


if __name__ == "__main__":
    main()
