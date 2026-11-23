"""
keyword_router.py
-----------------
Model A of the Stage 1 router: keyword rules (no training). It decides a question's ROUTE
(SQL / GENERAL / CLARIFY) with 7 ordered rules. The keyword lists come from src/synonyms.json.

The rules were refined by looking at mistakes on the TRAIN split only (74.1% -> 85.0% accuracy on train)
and were frozen before the first validation run. Do not tune them on validation or test data.

Used by src/baselines.py and src/cross_validation.py:
    from keyword_router import keyword_router
    route = keyword_router("What are my top 5 selling products last month?")
Run from the project root (the file src/synonyms.json is read from there).
"""

import json
import re

ROUTES = ["SQL", "GENERAL", "CLARIFY"]

synonyms = json.load(open("src/synonyms.json", encoding="utf-8"))


def normalise(text):
    """Lowercase, keep letters and digits, pad with spaces so whole words can be matched."""
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split()) + " "


def phrases(sections, languages):
    found = set()
    for section in sections:
        for key, concept in section.items():
            for language in languages:
                found.update(concept.get(language, []))
    return found


# 1. topics the database cannot answer (strong phrases only; weak hint words are not used)
UNSUPPORTED = phrases([synonyms["unsupported_concepts"]], ["en", "hinglish", "kannada"])
# phrases that contain the word "stock" but ARE answerable (dead stock, slow moving stock, ...)
SUPPORTED_STOCK = {p for k, v in synonyms["supported_stock_phrases"].items() if k != "note" for p in v}
# 2. words that name the data (tables and columns)
SCHEMA_WORDS = phrases([synonyms["schema_concepts"]], ["en", "hinglish", "kannada"])
# words that are too generic to show the question is about the shop's data
GENERIC = {"date", "dates", "day", "days", "time", "when", "name", "names", "code", "order", "orders", "bill", "bills", "price", "prices",
           "rate", "rates", "amount", "money", "item", "items", "product", "products", "article", "goods", "customer", "customers",
           "week", "weeks", "month", "months", "year", "years", "return", "returns", "sale", "sell", "sold", "sells", "selling", "units",
           "unit", "pieces", "piece", "description", "descriptions", "desh", "dina", "hana", "kitna", "kitne", "kitni", "eshtu",
           "aaj", "indu", "ninne", "roz", "rozana", "pratidina", "tarikh", "tareekh", "hafta", "hafte", "mahina", "mahine", "saal"}
STRONG_SCHEMA = SCHEMA_WORDS - GENERIC

GREETING_HELP = ["hello", "hi", "hey", "hey there", "namaste", "namaskara", "good morning", "good evening", "good afternoon", "goodbye",
                 "bye", "see you later", "thank", "thanks", "thank you", "shukriya", "dhanyavaad", "dhanyavaadagalu", "dhanyavaada",
                 "shubhodaya", "suprabhat", "help", "i need help", "what can you do", "what can t you answer", "how do i use this",
                 "how does this work", "what kind of questions", "tum kya kar sakte ho", "neenu enu maadabahudu", "naanu enu kelabahudu",
                 "are you a robot", "your limits", "many thanks", "much appreciated", "perfect thanks", "great thank you", "how are you",
                 "main kya kya pooch", "madad", "explain how to use"]
# a question that starts like this is a definition or general advice, unless it is clearly about the shop's own data
GENERAL_STARTS = re.compile(r"^ (what is|what are|what does|what do|who is|who are|explain|how is|how are|how do i|how can i|how should i|how do you|how to|"
                            r"why|tips|ways to|should i|is it|can you|tell me a|write me|sing me|play|open|recommend|where can i|which is the largest|"
                            r"which team|which laptop|will it rain|calculate|translate|how tall|how far|how much does|aaj ka|mera lucky|koi |abhi kitne)")
SHOP_DATA_START = re.compile(r"^ (what is|what are|what was|what were) (my|our|the total|the revenue|the top|the best|the average)|"
                             r"^ (what sold|what did we|what did i|what moved|what is flying|what is not moving|what is just gathering|what came back)")
FOREIGN_GENERAL = ["kya hota hai", "kya hai", "ka matlab", "endare enu", "kaise", "kyun", "hege ", "fark", "vyatyaasa", "kise kehte",
                   "kya kya", "kab ", "kaun sa better", "kya fark"]
DATA_CUES = ["show", "list", "which", "who ", "how many", "how much", "top ", "most", "best selling", "best sellers", "highest", "lowest", "least",
             "total", "last ", "this ", "yesterday", "today", "in 20", "between", "daily", "weekly", "monthly", "each", "sold", "did we", "did i",
             "kitne", "kitna", "dikhao", "batao", "torisi", "yaava", "yaaru", "eshtu", "sabse zyada", "hecchu", "athyadhika", "pichle", "pichla",
             "hindina", "kaleda", "ee varsha", "ee vaara", "is saal", "is hafte", "ab tak", "ittuvarege", "mukhya"]
VAGUE = ["best one", "best wala", "doing well", "chal raha", "good customers", "achhe", "olle", "important", "numbers", "trend", "summary", "overview",
         "which one", "better", "how is business", "business", "how are things", "any problems", "problem", "what happened", "kya hua",
         "tell me about", "baare mein", "bagge", "focus on", "dhyan", "lately", "recently", "haal mein", "iteechege", "last time", "previous one",
         "pehle wale", "how many did it", "wo kitna", "adu eshtu", "going up", "is business", "show me the best", "numbers dikhao", "sabse accha",
         "ek product", "ondu vastu", "one product", "specific product"]
PERIOD_NOT_PARSED = ["quarter", "q1", "q2", "q3", "q4", "weekend", "season", "festival", "diwali", "monsoon", "financial year", "fy ", "half of",
                     "six months", "mornings", "9 am", "tyohaar", "barsaat"]
NOT_IN_CATALOGUE = ["rice", "chawal", "akki", "atta", "mango", "aam", "onion", "eerulli", "shampoo", "laptop", "iphone", "shoes", "joote", "milk",
                    "doodh", "sugar", "cheeni", "tea ", "chai", "soap", "sabun", "biscuit", "mobile phone", "water bottle", "pani ki botal", "kilos", "kg "]


PERIOD_WORDS = ["last month", "this month", "last week", "this week", "yesterday", "today", "this year", "last year", "in 2010", "in 2011",
                "january", "february", "march", "april", "may ", "june", "july", "august", "september", "october", "november", "december",
                "pichle", "hindina", "kaleda", "is saal", "is hafte", "ee varsha", "ee vaara", "last 7 days", "last 30 days", "past "]
SHOP_DATA_START = re.compile(SHOP_DATA_START.pattern + r"|^ (who are my|who are our|who is my|who spends|who bought|who keeps|which (items|products|customers|stock|weekday|day))")


def keyword_router(question):
    """Model A. Rules are applied in this order; the first one that fires decides."""
    s = normalise(question)
    for phrase in SUPPORTED_STOCK:                                   # "dead stock" etc. are fine: hide them first
        s = s.replace(f" {phrase} ", " DEADSTOCK ")
    has = lambda items: any(w in s if w.endswith(" ") else f" {w} " in s for w in items)
    about_the_shop = bool(SHOP_DATA_START.search(s)) or has(PERIOD_WORDS)     # asks about THIS shop's data
    n_words = len(s.split())

    if has(GREETING_HELP):
        return "GENERAL"                                              # rule 1: greetings, thanks, help
    if (GENERAL_STARTS.search(s) or has(FOREIGN_GENERAL)) and not about_the_shop:
        return "GENERAL"                                              # rule 2: definitions and general advice
    if any(f" {p} " in s for p in UNSUPPORTED) or has(PERIOD_NOT_PARSED):
        return "CLARIFY"                                              # rule 3: asks for data we do not have, or a time we cannot parse
    if has(NOT_IN_CATALOGUE) and has(DATA_CUES):
        return "CLARIFY"                                              # rule 4: a product that is not in the catalogue
    if has(VAGUE) or (n_words <= 3 and (" how much " in s or " kitna " in s)):
        return "CLARIFY"                                              # rule 5: too vague to answer
    if any(f" {w} " in s for w in SCHEMA_WORDS) and has(DATA_CUES):
        return "SQL"                                                  # rule 6: names data and asks for it
    if any(f" {w} " in s for w in STRONG_SCHEMA):
        return "SQL"
    return "GENERAL"                                                  # rule 7: nothing recognised: treat as chit-chat
