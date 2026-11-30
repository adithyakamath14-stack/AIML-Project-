"""
config.py
---------
The one place for "Ask Your Shop" settings: which LLM provider and model to use, and the limits on a query.
The API key is read from the .env file in the project folder. It is never written into code, printed or logged.
"""

import os
from typing import Optional

from dotenv import dotenv_values

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENV_FILE = os.path.join(ROOT, ".env")

PROVIDER = "gemini"
KEY_NAME = "GEMINI_API_KEY"
# Listed as free of charge on Google's pricing page and available to our key (checked on 2026-11-30).
# Note: Google may use free-tier requests to improve its products.
MODEL = os.environ.get("STOCKQL_LLM_MODEL", "gemini-3.5-flash-lite")
TEMPERATURE = 0.0
LLM_TIMEOUT_SECONDS = 30
LLM_ATTEMPTS = 2                      # one retry if the reply does not match the expected shape

# Clarification engine (Phase 4)
SAMPLES = 3                           # self-consistency runs. The upgrade file asked for 5; 3 because of the free-tier request limit
SAMPLE_TEMPERATURE = 0.7
ALPHA = 0.1                           # conformal: aim to keep the truly needed columns 90% of the time
DEFAULT_Q_HAT = 2 / 3                 # used until calibrate.py has run: any disagreement between runs counts
VOTE = "2of3"                         # "2of3" or "any1". A glossary match always asks; this decides when only the model detectors fire
USE_SURROGATE = True
SURROGATE_MAX_COLUMNS = 2             # only a borderline doubt (this many competing columns or fewer) gets the extra check
MAX_CLARIFICATIONS = 2
CALIBRATION_FILE = os.path.join(ROOT, "data", "nlq_calibration.jsonl")
SCORES_FILE = os.path.join(ROOT, "data", "nlq_calibration_scores.json")
THRESHOLD_FILE = os.path.join(ROOT, "data", "nlq_threshold.json")

# Benchmark (Phase 5)
BENCHMARK_FILE = os.path.join(ROOT, "data", "nlq_benchmark.jsonl")
CACHE_FILE = os.path.join(ROOT, "data", "nlq_llm_cache.json")
REVIEW_NOTE_FILE = os.path.join(ROOT, "data", "nlq_review_note.txt")      # facts about the human review, copied into the report
REPORT_FOLDER = os.path.join(ROOT, "reports")
SECONDS_BETWEEN_CALLS = 4.5           # keeps a long run under the free per-minute limit

MAX_ROWS = 200                      # most rows one answer may return
QUERY_TIMEOUT_SECONDS = 10.0
MAX_QUESTION_LENGTH = 300


def api_key() -> Optional[str]:
    """The key from the environment, or else from .env. None means "no key", which later becomes offline mode."""
    value = os.environ.get(KEY_NAME)
    if not value and os.path.exists(ENV_FILE):
        value = dotenv_values(ENV_FILE, encoding="utf-8-sig").get(KEY_NAME)    # utf-8-sig also reads files saved by Notepad with a BOM
    return value.strip() if value and value.strip() else None
