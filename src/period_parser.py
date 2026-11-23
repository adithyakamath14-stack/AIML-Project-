"""
period_parser.py
----------------
Turns the time phrase in a question into a date window, with rules only (no learning).

    parse_period("What were yesterday's total sales?")
    -> PeriodResult(period="2011-12-08|2011-12-09", status="found", evidence="yesterday", spans=[(15, 24)])

The window is "start|end" in ISO dates, start INCLUDED and end EXCLUDED (the same format as the `period` column in
data/questions.csv, see docs/annotation_guidelines.md section 3).

Reference date: all relative words ("today", "last month") are resolved against 2011-12-09, the last day of the data
(docs/query_types.md section 2).

Status
  found        a window was read from the question
  none         no time phrase: the caller applies the default (all data; the last 90 days for slow/unsold products)
  unsupported  the question has a time phrase we have no parser for (quarter, season, weekend, festival, financial year).
               The pipeline routes this to CLARIFY.

Post-hoc additions (made AFTER the first validation run, which flagged none of 4 unsupported phrases): weekdays, "am/pm",
"o'clock", weather-season words, and clipping an explicit year to the reference date when the question says "so far". The
first-run numbers are recorded in docs/results_slots.md and docs/decisions.md. The caller (src/slots.py) blanks a matched
product name before parsing, so a product called "SUMMER BOUQUET" or "WRAP WINTER FOREST" is not mistaken for a season.

Languages: English, Hinglish and Kannada, all in Latin letters. The word lists below were written from the documented
rules and from the TRAIN split only. Validation was used once to measure them (see docs/results_slots.md); the test split
was not used.
"""

import re
from calendar import monthrange
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import List, Optional, Tuple

REF = date(2011, 12, 9)                      # "today": the last day in the data
DATA_START = date(2009, 12, 1)
_REFERENCE = ContextVar("period_reference_date", default=REF)


@contextmanager
def reference_date(day: date):
    """Inside this block, "today" and "last month" are counted from `day` (the owner app: the last day of that owner's data).
    Outside it nothing changes: the research pipeline always uses REF."""
    token = _REFERENCE.set(day)
    try:
        yield
    finally:
        _REFERENCE.reset(token)


# ----------------------------------------------------------------------------- vocabulary
MONTH_WORDS = {
    1: ["january", "jan", "janavari", "janvari"],
    2: ["february", "feb", "pharavari", "farvari", "februari"],
    3: ["march", "maarch"],
    4: ["april", "apr", "epril"],
    5: ["may"],
    6: ["june", "jun"],
    7: ["july", "jul"],
    8: ["august", "aug", "agast"],
    9: ["september", "sept", "sep", "septembar", "sepetmbar"],
    10: ["october", "oct", "aktobar", "aktubar"],
    11: ["november", "nov", "navembar", "navambar"],
    12: ["december", "dec", "disembar", "disambar"],
}
MONTH_OF = {word: number for number, words in MONTH_WORDS.items() for word in words}
MONTH = "(" + "|".join(sorted(MONTH_OF, key=len, reverse=True)) + ")"          # longest alias first
DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
YEAR = r"(199\d|20[0-3]\d)"                                                    # any plausible year; one outside the data is a valid question with a zero answer (found on Day 21: 2015 was ignored)
JOIN = r"(?:to|and|se|till|until|through|-)"                                      # "1 to 15", "1 se 15", "1-15"
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "fifteen": 15, "twenty": 20, "thirty": 30}
NUMBER = r"(\d{1,3}|" + "|".join(NUMBER_WORDS) + r")"
UNIT_DAY = r"(?:days?|din|dino|dinagal\w*|dina)"
UNIT_WEEK = r"(?:weeks?|hafte|haphte|hafto|vaara\w*|vara)"
UNIT_MONTH = r"(?:months?|mahine|mahino|tingal\w*)"
LAST = r"(?:last|past|previous|pichle|pichhle|pichli|kaleda|hindina)"

UNSUPPORTED = [                                                                    # no parser for these (docs/query_types.md section 3)
    r"\bq[1-4]\b", r"\bquarters?\b", r"\b(?:first|second|third|fourth)\s+quarter\b", r"\btimahi\b",
    r"\bseasons?\b", r"\bseason\b", r"\bfestiv\w*\b", r"\bdiwali\b", r"\bdeepavali\b", r"\bdussehra\b", r"\btyohaar\b", r"\bhabba\b",
    r"\bweekends?\b", r"\bsaptahant\b",
    r"\b(?:mornings?|evenings?|afternoons?|subah|shaam)\b", r"\b\d{1,2}\s?(?:am|pm)\b", r"\bo\s?clock\b",             # times of day
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b",                                       # weekdays
    r"\b(?:monsoon|winter|summer|spring|autumn|mausam|barsaat|baarish|sardi|garmi)\b",                          # weather seasons
    r"\b(?:holiday|holidays|vacation)\b",
    r"\b(?:since|after|prior to|earlier than|ago|pehle|munche)\b", r"\bbefore\b(?!\s+yesterday)",       # open-ended or counted-back periods: ask, do not guess
    r"\b(?:financial|fiscal)\s+year\b", r"\bfy\s?\d{2,4}\b",
]


@dataclass
class PeriodResult:
    period: Optional[str]                  # "start|end" or None
    status: str                            # found | none | unsupported
    evidence: str = ""                     # the words that were read
    spans: List[Tuple[int, int]] = field(default_factory=list)      # character ranges used (in the cleaned text)


def _fmt(start, end):
    return f"{start.isoformat()}|{end.isoformat()}"


def _month_window(year, month):
    return date(year, month, 1), date(year, month, monthrange(year, month)[1]) + timedelta(days=1)


def _year_for_month(month, year):
    """An explicit year wins. With no year, the most recent occurrence on or before the reference date."""
    if year:
        return int(year)
    REF = _REFERENCE.get()
    return REF.year if month <= REF.month else REF.year - 1


def _date_for(day, month, year):
    year = _year_for_month(month, year)
    try:
        return date(year, month, int(day))
    except ValueError:
        return None


def clean(question):
    """Lower case; punctuation to spaces (keeping the hyphen, which joins ranges and words like 'hafte-wari')."""
    text = question.lower().replace("–", "-").replace("—", "-")
    return re.sub(r"[^\w\s\-]", " ", text)


def _n(token):
    return int(token) if token.isdigit() else NUMBER_WORDS[token]


def parse_period(question: str) -> PeriodResult:
    REF = _REFERENCE.get()
    text = clean(question)

    for pattern in UNSUPPORTED:
        m = re.search(pattern, text)
        if m:
            return PeriodResult(None, "unsupported", m.group(0), [m.span()])

    clip = re.search(r"\bso far\b|\byear to date\b|\bytd\b|\bab tak\b|\btill date\b|\bto date\b|\btill now\b", text)

    def found(start, end, m):
        if clip and start <= REF < end - timedelta(days=1):                # "2011 so far" stops at the last day of data
            end = REF + timedelta(days=1)
        return PeriodResult(_fmt(start, end), "found", m.group(0).strip(), [m.span()])

    # 1. "first 15 days of November 2011"
    m = re.search(rf"\bfirst\s+{NUMBER}\s+days?\s+(?:of|in)\s+{MONTH}(?:\s+{YEAR})?\b", text)
    if m:
        year = _year_for_month(MONTH_OF[m.group(2)], m.group(3))
        start = date(year, MONTH_OF[m.group(2)], 1)
        return found(start, start + timedelta(days=_n(m.group(1))), m)

    # 2. a range of days: "between 1 October and 15 October 2011", "1 se 15 November 2011 tak", "from 1 to 15 November"
    m = re.search(rf"\b{DAY}\s*{MONTH}?\s*{YEAR}?\s*{JOIN}\s*{DAY}\s*{MONTH}\s*{YEAR}?", text)
    if m:
        d1, m1, y1, d2, m2, y2 = m.groups()
        month2 = MONTH_OF[m2]
        month1 = MONTH_OF[m1] if m1 else month2
        start, end = _date_for(d1, month1, y1 or y2), _date_for(d2, month2, y2 or y1)
        if start and end and start <= end:
            return found(start, end + timedelta(days=1), m)

    # 3. a range of months: "September to November 2011", "September se November 2011 tak"
    m = re.search(rf"\b{MONTH}\s*{YEAR}?\s*{JOIN}\s*{MONTH}\s*{YEAR}?", text)
    if m and m.group(1) != m.group(3):
        m1, y1, m2, y2 = m.groups()
        month1, month2 = MONTH_OF[m1], MONTH_OF[m2]
        end_year = _year_for_month(month2, y2 or y1)
        start_year = int(y1) if y1 else (end_year if month1 <= month2 else end_year - 1)
        return found(date(start_year, month1, 1), _month_window(end_year, month2)[1], m)

    # 4. "the week of 21 November", "week starting 21 Nov"
    m = re.search(rf"\bweek\s+(?:of|starting|from)\s+{DAY}\s*{MONTH}\s*{YEAR}?", text)
    if m:
        start = _date_for(m.group(1), MONTH_OF[m.group(2)], m.group(3))
        if start:
            return found(start, start + timedelta(days=7), m)

    # 5. one day: "on 5 December 2011", "5 Dec 2011", "December 5 2011"
    m = re.search(rf"\b{DAY}\s*(?:of\s+)?{MONTH}\s*{YEAR}?\b", text) or re.search(rf"\b{MONTH}\s+{DAY}\s*{YEAR}\b", text)
    if m:
        groups = m.groups()
        day, month, year = (groups[0], groups[1], groups[2]) if groups[0].isdigit() else (groups[1], groups[0], groups[2])
        single = _date_for(day, MONTH_OF[month], year)
        if single:
            return found(single, single + timedelta(days=1), m)

    # 6. "last 30 days", "past two weeks", "pichle 30 din", "kaleda 14 dinagala", "in 90 days"
    m = re.search(rf"\b{LAST}\s+{NUMBER}\s+({UNIT_DAY}|{UNIT_WEEK}|{UNIT_MONTH})\b", text) \
        or re.search(rf"\b{NUMBER}\s+({UNIT_DAY})\b", text)
    if m:
        count, unit = _n(m.group(1)), m.group(2)
        end = REF + timedelta(days=1)
        if re.fullmatch(UNIT_MONTH, unit):
            months = (end.year * 12 + end.month - 1) - count
            start = date(months // 12, months % 12 + 1, min(end.day, monthrange(months // 12, months % 12 + 1)[1]))
        else:
            start = end - timedelta(days=count * (7 if re.fullmatch(UNIT_WEEK, unit) else 1))
        return found(start, end, m)

    # 7. a month, with or without a year: "November 2011", "in October", "October mein", "Disembar 2010 ralli"
    m = re.search(rf"\b{MONTH}\b(?:\s+{YEAR}\b)?", text)
    if m and (m.group(1) != "may" or m.group(2) or re.search(r"\b(?:in|during|of|for|ka|ke|mein|ralli)\s+may\b", text)):
        return found(*_month_window(_year_for_month(MONTH_OF[m.group(1)], m.group(2)), MONTH_OF[m.group(1)]), m)

    # 8. relative words
    end = REF + timedelta(days=1)
    monday = REF - timedelta(days=REF.weekday())
    last_month_end = date(REF.year, REF.month, 1)
    last_month_start = date(REF.year - (REF.month == 1), 12 if REF.month == 1 else REF.month - 1, 1)
    relative = [
        (r"\bday before yesterday\b", (REF - timedelta(days=2), REF - timedelta(days=1))),
        (r"\b(?:yesterday|ninne)\b", (REF - timedelta(days=1), REF)),
        (r"\b(?:today|aaj|indu)\b", (REF, end)),
        (r"\b(?:this|current)\s+week\b|\bis\s+(?:hafte|haphte)\b|\bee\s+vaar\w*", (monday, end)),
        (r"\b(?:last|previous|past)\s+week\b|\bpich\w+\s+(?:hafte|haphte)\b|\b(?:hindina|kaleda)\s+vaar\w*", (monday - timedelta(days=7), monday)),
        (r"\b(?:this|current)\s+month\b|\bis\s+mahine\b|\bee\s+tingal\w*", (date(REF.year, REF.month, 1), end)),
        (r"\b(?:last|previous|past)\s+month\b|\bpich\w+\s+mahine\b|\b(?:hindina|kaleda)\s+tingal\w*", (last_month_start, last_month_end)),
        (r"\b(?:this|current)\s+year\b|\bis\s+(?:saal|sal|varsh)\b|\bee\s+vars\w*", (date(REF.year, 1, 1), end)),
        (r"\b(?:last|previous|past)\s+year\b|\bpich\w+\s+(?:saal|sal|varsh)\b|\b(?:hindina|kaleda)\s+vars\w*", (date(REF.year - 1, 1, 1), date(REF.year, 1, 1))),
    ]
    for pattern, (start, stop) in relative:
        m = re.search(pattern, text)
        if m:
            return found(start, stop, m)

    # 9. a year on its own: "in 2011", "2010 mein"
    m = re.search(rf"\b{YEAR}\b", text)
    if m:
        return found(date(int(m.group(1)), 1, 1), date(int(m.group(1)) + 1, 1, 1), m)

    return PeriodResult(None, "none")
