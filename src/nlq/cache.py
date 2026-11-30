"""
cache.py
--------
Saves every AI reply to data/nlq_llm_cache.json, so a benchmark run can be repeated with the same results and without
using up the free tier, and can continue after an interruption.

Asking the same thing three times for self-consistency gives three separate saved replies. `start()` is called before each
(question, mode) run, so every mode sees the same replies in the same order, which makes the modes directly comparable.
"""

import hashlib
import json
import os
import time
from collections import Counter

from nlq import config
from nlq.llm_client import LLMBadReply, LLMRateLimited, LLMUnavailable

WAIT_SECONDS = 30
MAX_ATTEMPTS = 8


class BenchmarkStopped(Exception):
    """The AI service cannot be used right now. Deliberately not an LLM error, so the engine never switches to offline mode mid-benchmark."""


class CachedClient:
    def __init__(self, inner, path: str = config.CACHE_FILE, pause: float = config.SECONDS_BETWEEN_CALLS, sleep=time.sleep):
        self.inner, self.path, self.pause, self.sleep = inner, path, pause, sleep
        self.model = inner.model
        self.replies = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                self.replies = json.load(handle)
        self.new_calls = 0
        self._last_call = 0.0
        self.start()

    def start(self):
        """Begins a new run: `calls` and `seconds` count what this run would have cost without the cache."""
        self.seen, self.calls, self.seconds = Counter(), 0, 0.0

    def _key(self, instructions, prompt, shape, temperature):
        text = json.dumps([self.model, instructions, prompt, shape.__name__, temperature], ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()

    def _save(self):
        temporary = self.path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(self.replies, handle, ensure_ascii=False, indent=1)
        os.replace(temporary, self.path)

    def _fetch(self, instructions, prompt, shape, temperature) -> dict:
        problem = ""
        for _ in range(MAX_ATTEMPTS):
            wait = self.pause - (time.monotonic() - self._last_call)
            if wait > 0:
                self.sleep(wait)
            started = self._last_call = time.monotonic()
            try:
                reply = self.inner.generate(instructions, prompt, shape, temperature)
                return {"reply": reply.model_dump(), "seconds": round(time.monotonic() - started, 3)}
            except LLMBadReply as error:
                return {"bad": str(error), "seconds": round(time.monotonic() - started, 3)}
            except LLMRateLimited as error:
                if "PerDay" in str(error):
                    raise BenchmarkStopped("The daily free limit is used up. Run the command again tomorrow; finished replies are saved.") from None
                problem = str(error)
                self.sleep(WAIT_SECONDS)
            except LLMUnavailable as error:
                problem = str(error)
                self.sleep(WAIT_SECONDS)
        raise BenchmarkStopped(f"The AI service stayed unavailable. Run the command again later; finished replies are saved. Last error: {problem[:200]}")

    def generate(self, instructions, prompt, shape, temperature=config.TEMPERATURE):
        base = self._key(instructions, prompt, shape, temperature)
        key = f"{base}#{self.seen[base]}"
        if key not in self.replies:
            self.replies[key] = self._fetch(instructions, prompt, shape, temperature)
            self.new_calls += 1
            self._save()
        self.seen[base] += 1
        saved = self.replies[key]
        self.calls += 1
        self.seconds += saved["seconds"]
        if "bad" in saved:
            raise LLMBadReply(saved["bad"])
        return shape.model_validate(saved["reply"])
