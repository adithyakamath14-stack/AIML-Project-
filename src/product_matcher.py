"""
product_matcher.py
------------------
Finds which product (stock_code) a question names, by fuzzy matching against products.description. No learning.

How it works
  1. A stock code written in the question ("item code 21931") is taken as it is, if it exists in the products table.
  2. Otherwise every run of 1 to 9 consecutive WORDS of the question is compared with every product description using
     rapidfuzz's fuzz.ratio (0-100; default_process lower-cases and strips punctuation). The best pair wins if its
     score is at least THRESHOLD.
  3. Only whole words are ever compared, so "rice" can never match inside "PRICE'S CANDLE" (docs/query_types.md section 7).
  4. People often give only the START of a long name ("world war 2 gliders" for "WORLD WAR 2 GLIDERS ASSTD DESIGNS"). So a
     window of 3 or more words is also compared with the first words of each description; such a match is scored 10 points
     lower than a full-name match (PREFIX_PENALTY). If two different descriptions tie for the best score, the question does
     not identify one product and the status is "ambiguous" (the pipeline asks which one; it never picks at random).
  5. Several stock codes can share one description (the data has upper- and lower-case variants such as 85123A and
     85123a). The code with the most sales rows is returned; `n_same_description` says how many there were.

If nothing reaches the threshold the answer is "none". For a question routed to the product_sales query type this means
"product not found" (the pipeline then asks the user, it never guesses).

THRESHOLD was chosen on the TRAIN split only (docs/results_slots.md says how); validation was used once to measure it.
"""

import os
import re
import sqlite3
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np
from rapidfuzz import fuzz, process, utils

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "db", "kirana.db")
THRESHOLD = 80
MAX_WORDS = 9
PREFIX_PENALTY = 10
MIN_PREFIX_WORDS = 3
CODE_PATTERN = re.compile(r"\b(\d{5}[a-z]{0,2})\b")


@dataclass
class ProductMatch:
    stock_code: Optional[str]
    status: str                                   # found | none | ambiguous
    description: str = ""
    score: float = 0.0
    window: str = ""                              # the words of the question that matched
    span: Optional[Tuple[int, int]] = None        # character range of those words in the lower-cased question
    runner_up: float = 0.0                        # best score of a DIFFERENT description (small gap = risky match)
    n_same_description: int = 1
    via: str = ""                                 # "code" or "fuzzy"


class ProductMatcher:
    def __init__(self, db_path: str = DB_PATH, threshold: float = THRESHOLD):
        self.threshold = threshold
        connection = sqlite3.connect(f"file:{os.path.abspath(db_path)}?mode=ro", uri=True)
        rows = connection.execute(
            "SELECT p.stock_code, p.description, COALESCE(s.n, 0) FROM products p "
            "LEFT JOIN (SELECT stock_code, COUNT(*) AS n FROM sales GROUP BY stock_code) s USING (stock_code)").fetchall()
        connection.close()
        self.codes = {}                                                    # typed code (any case) -> the stored variant with the most sales rows
        for code, _, n in sorted(rows, key=lambda r: r[2]):
            self.codes[code.lower()] = code
        best = {}                                                          # processed description -> (sales rows, code, original text, count)
        for code, description, n in rows:
            key = utils.default_process(description)
            count = best[key][3] + 1 if key in best else 1
            if key not in best or n > best[key][0]:
                best[key] = (n, code, description, count)
            else:
                best[key] = best[key][:3] + (count,)
        self.keys = list(best)
        self.entries = [best[key] for key in self.keys]
        self.prefix_keys, starts = [], []                                  # first 2..n words of every description (for step 4)
        for key in self.keys:
            starts.append(len(self.prefix_keys))
            parts = key.split()
            self.prefix_keys += [" ".join(parts[:k]) for k in range(2, len(parts) + 1)] or [key]
        self.prefix_starts = np.array(starts)

    def _scores(self, windows):
        """windows x descriptions matrix: the better of the full-name score and the (penalised) prefix score."""
        full = process.cdist(windows, self.keys, scorer=fuzz.ratio, processor=utils.default_process, dtype=np.uint8).astype(float)
        long_windows = [i for i, w in enumerate(windows) if len(w.split()) >= MIN_PREFIX_WORDS]
        if long_windows:
            prefix = process.cdist([windows[i] for i in long_windows], self.prefix_keys, scorer=fuzz.ratio,
                                   processor=utils.default_process, dtype=np.uint8).astype(float)
            per_description = np.maximum.reduceat(prefix, self.prefix_starts, axis=1) - PREFIX_PENALTY
            full[long_windows] = np.maximum(full[long_windows], per_description)
        return full

    def match(self, question: str) -> ProductMatch:
        text = question.lower()
        m = CODE_PATTERN.search(text)
        if m and m.group(1) in self.codes:
            code = self.codes[m.group(1)]
            return ProductMatch(code, "found", score=100.0, window=m.group(1), span=m.span(1), via="code")

        words = [(w.group(0), w.span()) for w in re.finditer(r"[a-z0-9]+", text)]
        windows, spans = [], []
        for i in range(len(words)):
            for j in range(i, min(i + MAX_WORDS, len(words))):
                windows.append(" ".join(w for w, _ in words[i:j + 1]))
                spans.append((words[i][1][0], words[j][1][1]))
        if not windows:
            return ProductMatch(None, "none")
        scores = self._scores(windows)
        flat = int(scores.argmax())
        w, k = divmod(flat, scores.shape[1])
        best = float(scores[w, k])
        if best < self.threshold:
            return ProductMatch(None, "none", score=best, window=windows[w])
        other = float(np.delete(scores[w], k).max()) if scores.shape[1] > 1 else 0.0       # a catalogue can have a single product
        _, code, description, count = self.entries[k]
        if other >= best:                                                   # a tie: the words do not identify one product
            return ProductMatch(None, "ambiguous", description, best, windows[w], spans[w], other, count, "fuzzy")
        return ProductMatch(code, "found", description, best, windows[w], spans[w], other, count, "fuzzy")

    def candidates(self, question: str, top: int = 5) -> List[Tuple[str, str, float]]:
        """The best few (stock_code, description, score) pairs, for inspecting mistakes."""
        text = question.lower()
        words = re.findall(r"[a-z0-9]+", text)
        windows = [" ".join(words[i:j + 1]) for i in range(len(words)) for j in range(i, min(i + MAX_WORDS, len(words)))]
        if not windows:
            return []
        scores = self._scores(windows).max(axis=0)
        order = np.argsort(-scores)[:top]
        return [(self.entries[k][1], self.entries[k][2], float(scores[k])) for k in order]
