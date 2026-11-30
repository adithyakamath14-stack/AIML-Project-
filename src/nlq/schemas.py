"""
schemas.py
----------
The exact shapes (Pydantic models) the LLM must reply in. A reply that does not match is rejected, so the rest of the
code never has to guess what the model meant.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class AmbiguousTerm(BaseModel):
    term: str = Field(description="the word or phrase in the question that can mean more than one thing")
    meanings: List[str] = Field(description="two to four possible meanings")


class TableChoice(BaseModel):
    """Schema linking, step 1."""
    answerable: bool = Field(description="false if the question needs data this database does not have, or asks to change data")
    reason: str = Field(description="one short sentence")
    tables: List[str] = Field(description="table names needed; empty if not answerable")


class ColumnChoice(BaseModel):
    """Schema linking, step 2."""
    columns: List[str] = Field(description="needed columns, each written as table.column")
    ambiguous_terms: List[AmbiguousTerm] = Field(description="empty if the question has only one reasonable meaning")


class SchemaLink(BaseModel):
    """The result of both linking steps together."""
    tables: List[str]
    columns: List[str]
    ambiguous_terms: List[AmbiguousTerm]
    answerable: bool
    reason: str


class LinkSample(BaseModel):
    """One sampled run of schema linking (both steps in a single call, to save free-tier requests)."""
    answerable: bool = Field(description="false if the question needs data this database does not have, or asks to change data")
    reason: str = Field(description="one short sentence")
    tables: List[str] = Field(description="table names needed; empty if not answerable")
    columns: List[str] = Field(description="needed columns, each written as table.column")
    ambiguous_terms: List[AmbiguousTerm] = Field(description="empty if the question has only one reasonable meaning")


class Verdict(BaseModel):
    element: str = Field(description="the column asked about, written as table.column")
    needed: Literal["yes", "no", "unsure"]


class SurrogateCheck(BaseModel):
    verdicts: List[Verdict]


class Option(BaseModel):
    """One clickable answer to a follow-up question."""
    id: str
    label: str
    constraint: str                           # added to the question when the AI writes the query
    offline_add: str = ""                     # offline mode: words added to the question
    offline_find: str = ""                    # offline mode: words replaced ...
    offline_replace: str = ""                 # ... by these
    spec: Optional[dict] = None               # offline mode: a ready-made safe query suggested by the StockQL system


class Clarification(BaseModel):
    term: str
    question: str
    options: List[Option]
    source: Literal["glossary", "model", "offline"]


class Choice(BaseModel):
    """What the shop owner picked."""
    term: str
    option: Option


class SQLAnswer(BaseModel):
    sql: str = Field(description="one SQLite SELECT statement")
    assumptions: List[str] = Field(description="choices you made that the question did not state")
    date_range: str = Field(description="the dates the query covers, in words, for example '1 Nov 2011 to 30 Nov 2011'")
    result_kind: Literal["number", "table", "chart"]
