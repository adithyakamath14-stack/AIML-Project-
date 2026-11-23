"""
schema_grounding.py
-------------------
The SCHEMA-GROUNDING SCORE: how well do the words of a question match what the database actually contains?
This is the extra signal behind the project's novelty (PROJECT_PLAN_v2, section 4). A classifier can sound sure about
"How many packets of sugar are left?" because it looks like a database question, but the database has no stock
levels. The grounding score notices that.

Every CONTENT word of the question (words that are not filler such as "the", "what", "please") is put into one box:
  GROUNDED     names something in the database: a table or column word or a synonym (from src/synonyms.json),
               a product word or product code (from db/kirana.db), or a typo of one of those
  UNSUPPORTED  names something the database explicitly LACKS: stock levels, profit, supplier, forecast, "delete" ...
               (strong = a clear sign; weak = only a hint, so it is recorded but not counted)
  UNKNOWN      matches nothing

  coverage = grounded words / (grounded + unknown + strongly unsupported words)      (0 if there are none)
  score    = coverage, halved if any strongly unsupported concept is present          (between 0 and 1)

The halving (0.5) is a design choice, NOT a tuned number. The deferral model (Day 17) gets the separate parts
(coverage, counts, flags) from grounding_features() and learns its own weights.

Rules that came from earlier days
  - Whole words only. "rice" must never match "price", "atta" never "regatta" (Day 4).
  - Typos are tolerated only for words of 5+ letters with a rapidfuzz fuzz.ratio of 85+ (Day 8: the default scorer
    WRatio rewards substrings and is unsafe; a shorter or looser rule would match "rice" to "price").
  - The word "stock" depends on context. Next to a level cue (left, available, how much ...) it is a stock-LEVEL
    question (unsupported); next to a sales cue (sold, selling, dead, slow ...) it means the products themselves
    (fine); otherwise only a weak hint. (Day 4's "bare stock = unsupported" rule was wrong for 6 to 16 questions.)

Usage
    from schema_grounding import analyse, grounding_score, grounding_features
    grounding_score("Who sold the most?")                  # 1.0
    print(explain("How much stock is left?"))
or  python src/schema_grounding.py "How much stock is left?"
"""

import functools
import json
import os
import re
import sqlite3
import sys

from rapidfuzz import fuzz, process

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "db", "kirana.db")
SYNONYMS_PATH = os.path.join(ROOT, "src", "synonyms.json")

STRONG_UNSUPPORTED_FACTOR = 0.5          # a design choice, not tuned
FUZZY_MIN_LENGTH, FUZZY_CUTOFF = 5, 85   # typo tolerance (see the docstring)

# ---------------------------------------------------------------- word lists (written by hand; unreviewed)
STOP_EN = set("""a an the of is are was were be been being am do does did done have has had having i me my mine we us our ours you your yours he she it its
they them their this that these those there here to in on at for from with by and or but if as than then so can could should would will shall may might must what
which who whom whose when where why how about into over under up down out off again also just only very too any some all each every other another such own same
not no nor please show give tell list display find get got want need let see know like much many more less per via ok okay yes one ones thing things""".split())
STOP_HI = set("""ka ki ke ko hai hain tha thi the mein mai se par pe aur ya kya kaun kaise kab kyun mera mere meri hamara hamare tum aap ho hua hui hue raha rahi rahe
wo woh yeh ye us bhi to toh dikhao dikha batao bata do dena de karo kar kare chahiye wala wali wale koi kuch sab saare sare jo uska unka iska mujhe humein hume nahi
nahin na jaisa bahut bilkul sa""".split())
STOP_KN = set("""alli ralli inda ge annu ya ra na ide ittu yaava yaavudu yaavu yaaru enu hege nanna namma nimma ondu ee aa mattu torisi heli bantu aagide aadavu aaytu
maadi maadu maadida maadidaru maaduttaare illa bagge adu idu avaru neevu neenu naanu thumba tumba""".split())
OPERATORS = set("""top most best highest lowest least biggest largest smallest total overall average avg daily weekly monthly yearly last past next ago between since
until during so far till latest recent first second third sabse zyada kam pichle pichla hindina kaleda mukhya athyadhika hecchu ittuvarege tak ab""".split())
MONTHS_DAYS = set("""january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday
jan feb mar apr jun jul aug sep sept oct nov dec""".split())
OPERATORS |= {"fastest", "quickest", "slowest"}
STOP_HI |= {"hisab", "hisaab"}            # "ke hisaab se" means "according to"; the dictionary lists "hisab" (accounts) as a payment term
NEUTRAL = STOP_EN | STOP_HI | STOP_KN | OPERATORS | MONTHS_DAYS
# Extra schema words used ONLY by the grounding score. They were added after the first evaluation showed that everyday verbs
# for selling and spending (bought, spends, moved) were unknown. They are NOT in src/synonyms.json, which Model A also reads.
EXTRA_SCHEMA = {"table_sales": ["bought", "buy", "buys", "buying", "moved", "moving", "moves", "move"],
                "revenue": ["spend", "spends", "spent", "spending"],
                "customer": ["spender", "spenders"]}
DROP_FROM_LEXICON = [("hisab",)]
# time phrases the system cannot turn into dates (Day 4 scope): treated as strongly unsupported
UNPARSED_TIME = set("quarter quarters q1 q2 q3 q4 weekend weekends season seasons festival festive diwali monsoon financial fy half mornings tyohaar barsaat".split())

LEVEL_CUES = set("""left remaining remains available availability level levels status enough low shortage bacha bache bachi kitna kitne kitni khatam ulidide ulida
ulidiruva illa""".split())
SALES_CUES = set("""sold sell sells selling sale sales moved moving move fast slow best top dead non bik bika bike bikri becha bechna maaraata maarida returns returned
revenue""".split())


def tokens_of(text):
    """Lowercase words and numbers. Anything else (punctuation, other scripts) separates words."""
    return re.findall(r"[a-z0-9]+", text.lower())


# ---------------------------------------------------------------- the lexicon, built once
@functools.lru_cache(maxsize=1)
def _lexicon():
    with open(SYNONYMS_PATH, encoding="utf-8") as handle:
        synonyms = json.load(handle)
    lexicon = {}

    def add(phrase, kind, concept):
        key = tuple(tokens_of(phrase))
        if key:
            lexicon.setdefault(key, (kind, concept))

    for concept, c in synonyms["schema_concepts"].items():
        for language in ("en", "hinglish", "kannada"):
            for phrase in c.get(language, []):
                add(phrase, "schema", concept)
    for concept, c in synonyms["unsupported_concepts"].items():
        for language in ("en", "hinglish", "kannada"):
            for phrase in c.get(language, []):
                add(phrase, "unsupported_strong", concept)
        for phrase in c.get("weak", []):
            add(phrase, "unsupported_weak", concept)
    for kind, phrases in synonyms["supported_stock_phrases"].items():
        if kind != "note":
            for phrase in phrases:
                add(phrase, "supported_stock", kind)
    for concept, phrases in EXTRA_SCHEMA.items():
        for phrase in phrases:
            add(phrase, "schema", concept)
    for bare in (("stock",), ("stocks",)):           # decided by context instead of by the dictionary
        lexicon.pop(bare, None)
    for phrase in DROP_FROM_LEXICON:
        lexicon.pop(phrase, None)
    return lexicon


@functools.lru_cache(maxsize=1)
def _products():
    """Product words, product codes and the product each word occurs in, read from the database (read-only)."""
    db = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    rows = db.execute("SELECT stock_code, description FROM products").fetchall()
    db.close()
    codes = {code.lower() for code, _ in rows}
    word_to_products = {}
    for index, (_, description) in enumerate(rows):
        for word in set(tokens_of(description)):
            if len(word) >= 4 and word.isalpha() and word not in NEUTRAL:
                word_to_products.setdefault(word, set()).add(index)
    return codes, word_to_products


@functools.lru_cache(maxsize=1)
def _fuzzy_vocabulary():
    """Words that a misspelt word may be matched to: word -> (kind, concept)."""
    vocabulary = {}
    for phrase, (kind, concept) in _lexicon().items():
        if len(phrase) == 1 and len(phrase[0]) >= FUZZY_MIN_LENGTH and kind in ("schema", "unsupported_strong"):
            vocabulary[phrase[0]] = (kind, concept)
    for word in _products()[1]:
        if len(word) >= FUZZY_MIN_LENGTH:
            vocabulary.setdefault(word, ("product word", word))
    return vocabulary


# ---------------------------------------------------------------- the analysis
def analyse(question, use_unsupported=True):
    """Break a question into grounded / unknown / unsupported content words and compute the score.

    use_unsupported=False ignores the unsupported-topic dictionary completely: words such as "profit" or "supplier" then count as
    UNKNOWN instead of unsupported, and the score is never halved. It exists for the Day 18 ablation that asks how much of the
    deferral model's advantage depends on that dictionary (which encodes the labelling rule and shares an author with the questions)."""
    tokens = tokens_of(question)
    lexicon, (codes, word_to_products) = _lexicon(), _products()
    # for every token, once decided: (label, text, why, concept, phrase start, family)
    #   label  = grounded / strong / weak / neutral / unknown;  family = "schema" or "product" for grounded words
    taken = [None] * len(tokens)
    longest = max(len(k) for k in lexicon)

    # 1. dictionary phrases, longest first (so "stock code" beats "stock", "customer name" beats "customer")
    labels = {"schema": "grounded", "supported_stock": "grounded", "unsupported_strong": "strong", "unsupported_weak": "weak"}
    for length in range(longest, 0, -1):
        for start in range(len(tokens) - length + 1):
            if any(taken[start:start + length]):
                continue
            entry = lexicon.get(tuple(tokens[start:start + length]))
            if entry:
                kind, concept = entry
                family = "schema" if kind in ("schema", "supported_stock") else ""
                for i in range(start, start + length):
                    taken[i] = (labels[kind], " ".join(tokens[start:start + length]), "schema" if kind == "schema" else kind, concept, start, family)

    # 2. the word "stock", decided by context
    others = {tokens[i] for i in range(len(tokens)) if taken[i] is None}
    asks_quantity = any(tokens[i] == "how" and tokens[i + 1:i + 2] in (["much"], ["many"]) for i in range(len(tokens)))
    has_level, has_sales = bool(others & LEVEL_CUES), bool(others & SALES_CUES)
    for i, token in enumerate(tokens):
        if token in ("stock", "stocks") and taken[i] is None:
            if has_sales and not has_level:
                taken[i] = ("grounded", token, "stock as products", "stock", i, "schema")
            elif (has_level and not has_sales) or (asks_quantity and not has_sales):
                taken[i] = ("strong", token, "stock level", "stock_level", i, "")
            else:
                taken[i] = ("weak", token, "stock (unclear)", "stock_level", i, "")
    # "how many ... left / remaining / available" is a stock-level question even without the word stock
    if asks_quantity:
        for i, token in enumerate(tokens):
            if token in ("left", "remaining", "available") and (taken[i] is None or taken[i][0] == "weak"):
                taken[i] = ("strong", token, "stock level", "stock_level", i, "")

    # 3. everything still undecided, one word at a time
    fuzzy_words = None
    for i, token in enumerate(tokens):
        if taken[i] is not None:
            continue
        if token in codes:
            taken[i] = ("grounded", token, "product code", token, i, "product")
        elif token in UNPARSED_TIME:
            taken[i] = ("strong", token, "time we cannot parse", "unparsed_time", i, "")
        elif token in NEUTRAL or token.isdigit() or len(token) == 1:
            taken[i] = ("neutral", token, "", "", i, "")
        elif token in word_to_products:
            taken[i] = ("grounded", token, "product word", token, i, "product")
        else:
            match = None
            if len(token) >= FUZZY_MIN_LENGTH and token.isalpha():
                fuzzy_words = fuzzy_words or _fuzzy_vocabulary()
                match = process.extractOne(token, list(fuzzy_words), scorer=fuzz.ratio, score_cutoff=FUZZY_CUTOFF)
            if match:
                kind, concept = fuzzy_words[match[0]]
                if kind == "unsupported_strong":
                    taken[i] = ("strong", token, f"typo of '{match[0]}'", concept, i, "")
                else:
                    taken[i] = ("grounded", token, f"typo of '{match[0]}'", concept, i, "schema" if kind == "schema" else "product")
            else:
                taken[i] = ("unknown", token, "", "", i, "")

    if not use_unsupported:
        taken = [("unknown", tokens[i], "", "", e[4], "") if e[0] in ("strong", "weak") else e for i, e in enumerate(taken)]

    # 4. product evidence, measured BEFORE the anchoring rule: any product word or code, and a product NAME
    #    (two consecutive words that occur together in one product)
    product_words = [(i, e[1]) for i, e in enumerate(taken) if e[0] == "grounded" and e[2] in ("product word", "product code")]
    name_match = any(j == i + 1 and word in word_to_products and other in word_to_products and word_to_products[word] & word_to_products[other]
                     for i, word in product_words for j, other in product_words)

    # 5. ANCHORING RULE: product words only count as grounded if the question also has a database word
    #    (table, column or synonym). A question that merely names a product asks nothing about the data
    #    (and many everyday words, such as "hello", are also product names).
    anchored = any(e[0] == "grounded" and e[5] == "schema" for e in taken)
    if not anchored:
        taken = [("unknown", e[1], "", "", e[4], "") if e[0] == "grounded" and e[5] == "product" else e for e in taken]

    # 6. count each phrase once (a phrase covers several tokens but is one idea)
    seen, grounded, unknown, strong, weak = set(), [], [], [], []
    for label, text, why, concept, start, family in taken:
        if label in ("grounded", "strong", "weak"):
            if (label, start) in seen:
                continue
            seen.add((label, start))
        if label == "grounded":
            grounded.append((text, why))
        elif label == "unknown":
            unknown.append(text)
        elif label == "strong":
            strong.append((text, concept))
        elif label == "weak":
            weak.append((text, concept))
    n_content = len(grounded) + len(unknown) + len(strong)
    coverage = len(grounded) / n_content if n_content else 0.0
    score = coverage * (STRONG_UNSUPPORTED_FACTOR if strong else 1.0)
    return {"question": question, "score": score, "coverage": coverage, "n_content": n_content,
            "grounded": grounded, "unknown": unknown, "unsupported_strong": strong, "unsupported_weak": weak,
            "schema_match": anchored, "product_match": bool(product_words), "product_name_match": name_match}


def grounding_score(question):
    return analyse(question)["score"]


def grounding_features(question, use_unsupported=True):
    """Flat numbers for the deferral model (Day 16 and 17)."""
    r = analyse(question, use_unsupported)
    return {"grounding_score": r["score"], "grounding_coverage": r["coverage"], "n_content_words": r["n_content"],
            "n_grounded": len(r["grounded"]), "n_unknown": len(r["unknown"]),
            "n_unsupported_strong": len(r["unsupported_strong"]), "n_unsupported_weak": len(r["unsupported_weak"]),
            "schema_match": int(r["schema_match"]), "product_match": int(r["product_match"]), "product_name_match": int(r["product_name_match"])}


def explain(question):
    """A readable breakdown, for learning and debugging."""
    r = analyse(question)
    lines = [f"Question: {question}",
             f"  grounded     : {', '.join(f'{t} ({w})' for t, w in r['grounded']) or '-'}",
             f"  unknown      : {', '.join(r['unknown']) or '-'}",
             f"  UNSUPPORTED  : {', '.join(f'{t} ({c})' for t, c in r['unsupported_strong']) or '-'}",
             f"  weak hints   : {', '.join(f'{t} ({c})' for t, c in r['unsupported_weak']) or '-'}",
             f"  coverage {r['coverage']:.2f}  ->  grounding score {r['score']:.2f}"
             + ("   (halved: a strongly unsupported concept is present)" if r["unsupported_strong"] else "")]
    return "\n".join(lines)


if __name__ == "__main__":
    for text in (sys.argv[1:] or ["Who sold the most?", "How much stock is left?", "How many packets of sugar are left?"]):
        print(explain(text), "\n")
