"""
engine.py
---------
Joins the steps. The result is always one of three kinds:

  answer    a query ran
  clarify   the question can mean more than one thing; `clarification` holds the follow-up question and its options
  abstain   we will not answer, and `message` says why

Order of a first question:
  1. rules: is it about data we do not have?                       -> abstain, no AI call
  2. K sampled runs of schema linking: can it be answered at all?  -> abstain
  3. does a glossary word fire?                                    -> clarify
  4. do the model detectors (vote) flag a doubt?                   -> surrogate check -> clarify, or answer
  5. write SQL, check it, run it                                   -> answer

After the owner picks an option the engine is called again with `choices`. It asks at most two questions, then answers
and states what it assumed. If the AI service cannot be used, offline.py answers with the StockQL system.

`Settings` switches parts off so the benchmark can compare: plain, clarify, conformal, surrogate.
"""

import os
from dataclasses import dataclass
from typing import List, Literal, Optional

from pydantic import BaseModel

from nlq import answer as plain
from nlq import clarify, config, generate, linking, offline, schema_catalog, sql_guard, uncertainty
from nlq.llm_client import GeminiClient, LLMBadReply, LLMRateLimited, LLMUnavailable
from nlq.schemas import AmbiguousTerm, Choice, Clarification, Option, SchemaLink


@dataclass(frozen=True)
class Settings:
    clarify: bool = True                      # glossary and self-report may ask follow-up questions
    conformal: bool = True                    # self-consistency with a conformal threshold
    surrogate: bool = config.USE_SURROGATE
    vote: str = config.VOTE


MODES = {"plain": Settings(False, False, False), "clarify": Settings(True, False, False),
         "conformal": Settings(True, True, False), "surrogate": Settings(True, True, True)}


class Response(BaseModel):
    kind: Literal["answer", "clarify", "abstain"]
    question: str
    message: str
    clarification: Optional[Clarification] = None
    offline: bool = False
    sql: str = ""
    assumptions: List[str] = []
    date_range: str = ""                  # as the query was described
    data_range: str = ""                  # the dates the data really covers, read from the database
    result_kind: str = ""
    columns: List[str] = []
    rows: List[list] = []
    tables: List[str] = []
    linked_columns: List[str] = []
    ambiguous_terms: List[AmbiguousTerm] = []
    detectors: List[str] = []             # which detectors flagged a doubt
    calibrated: bool = False              # was the conformal threshold calibrated, or the default?
    saved_by_surrogate: bool = False
    detail: str = ""                      # technical reason, for logs and the admin view


def ask(question: str, db_path: str, currency: str = "£", client=None, choices: Optional[List[Choice]] = None,
        settings: Settings = Settings(), dataset: Optional[dict] = None, offline_assistant=None) -> Response:
    question = " ".join((question or "").split())
    choices = list(choices or [])
    if not question or len(question) > config.MAX_QUESTION_LENGTH:
        return Response(kind="abstain", question=question[:config.MAX_QUESTION_LENGTH], message=f"Please type a question of up to {config.MAX_QUESTION_LENGTH} characters.")
    facts = schema_catalog.data_facts(os.path.abspath(db_path))
    if settings.clarify:
        reason = clarify.missing_data(question, facts["first_date"], facts["last_date"])
        if reason:
            return Response(kind="abstain", question=question, message=reason, detail="missing data rule")
    client = client or GeminiClient()
    try:
        return _online(question, db_path, currency, client, choices, settings, facts)
    except LLMUnavailable as error:
        note = ("The free AI limit was reached, so I used offline mode. Wait a minute to use the AI again."
                if isinstance(error, LLMRateLimited) else "The AI service cannot be reached, so I used offline mode.")
        try:
            fields = offline.answer(question, db_path, currency, choices, dataset, offline_assistant)
        except Exception as problem:                                       # offline mode must never crash the demo
            return Response(kind="abstain", question=question, offline=True, message="I could not answer that in offline mode.",
                            detail=f"{error} | offline: {type(problem).__name__}: {problem}")
        fields["assumptions"] = fields.get("assumptions", []) + [note]
        return Response(question=question, offline=True, detail=str(error), **fields)
    except LLMBadReply as error:
        return Response(kind="abstain", question=question, message="I could not understand that reliably. Please say it another way.", detail=str(error))
    except sql_guard.QueryTimeout as error:
        return Response(kind="abstain", question=question, message="That question takes too long to work out. Try a shorter date range.", detail=str(error))
    except sql_guard.UnsafeSQL as error:
        return Response(kind="abstain", question=question, message="I could not write a safe query for that, so nothing was run. Please say it another way.", detail=str(error))


def _online(question, db_path, currency, client, choices, settings, facts) -> Response:
    schema_text = schema_catalog.render_for_llm(db_path, currency)
    abstain = lambda reason, detail: Response(kind="abstain", question=question, message=f"I cannot answer that from this shop's data. {reason}", detail=detail)
    detectors: List[str] = []
    calibrated = saved = False
    pending: List[Clarification] = []
    if settings.clarify:
        pending = clarify.glossary_hits(question, facts["last_date"], db_path, tuple(c.term for c in choices))

    if choices:                                       # the owner has answered: ask the next rule question, or write the query
        if pending and len(choices) < config.MAX_CLARIFICATIONS:
            return Response(kind="clarify", question=question, message=pending[0].question, clarification=pending[0], detectors=["glossary"])
        full = question + "\nThe shop owner clarified:\n" + "\n".join(f"- {c.option.constraint}" for c in choices)
        linked = linking.link(full, schema_text, client)
        if not linked.answerable:
            return abstain(linked.reason, "not answerable")
        extra = [f"You chose: {c.option.label}" for c in choices] + [f"Not asked (limit of {config.MAX_CLARIFICATIONS} questions): {hit.term}" for hit in pending]
        return _query(question, full, db_path, currency, schema_text, linked, client, facts, extra)

    if not settings.clarify and not settings.conformal:                      # plain Text-to-SQL (the benchmark's baseline)
        linked = linking.link(question, schema_text, client)
        if not linked.answerable:
            return abstain(linked.reason, "not answerable")
        return _query(question, question, db_path, currency, schema_text, linked, client, facts, [])

    evidence = uncertainty.summarise(uncertainty.sample(question, schema_text, client))
    if not evidence.answerable:
        return abstain(evidence.reason, "not answerable")

    q_hat, calibrated = uncertainty.threshold(getattr(client, "model", "")) if settings.conformal else (0.0, False)
    extras = uncertainty.competing(evidence, q_hat) if settings.conformal else []
    if pending:
        detectors.append("glossary")
    if extras:
        detectors.append("consistency")
    if evidence.self_report:
        detectors.append("self_report")
    tables = sorted({column.split(".")[0] for column in evidence.columns})
    linked = SchemaLink(tables=tables, columns=evidence.columns, ambiguous_terms=evidence.self_report, answerable=True, reason=evidence.reason)
    shared = {"detectors": detectors, "calibrated": calibrated}

    if pending:
        return Response(kind="clarify", question=question, message=pending[0].question, clarification=pending[0], **shared)

    if not settings.conformal:
        doubt = bool(evidence.self_report)
    elif settings.vote == "any1":
        doubt = bool(extras or evidence.self_report)
    else:                                              # 2 of 3; the glossary did not fire, so both model detectors must agree
        doubt = bool(extras and evidence.self_report)
    if doubt and settings.surrogate and 0 < len(extras) <= config.SURROGATE_MAX_COLUMNS:
        if uncertainty.surrogate(question, schema_text, extras, client):
            doubt, saved = False, True
    if doubt:
        follow_up = _model_question(evidence, extras, currency)
        if follow_up:
            return Response(kind="clarify", question=question, message=follow_up.question, clarification=follow_up, **shared)
    response = _query(question, question, db_path, currency, schema_text, linked, client, facts, [])
    return response.model_copy(update={**shared, "saved_by_surrogate": saved})


def _meaning(column: str, currency: str) -> str:
    table_name, name = column.split(".", 1)
    for table in schema_catalog.TABLES:
        if table.name == table_name or (table_name == "sales" and table.name == "sales_revenue"):
            for item in table.columns:
                if item.name == name:
                    return f"{name.replace('_', ' ')} from {table_name}: {item.meaning.format(currency=currency)}"
    return column


def _model_question(evidence, extras: List[str], currency: str) -> Optional[Clarification]:
    """Options come from the competing columns if there are any, otherwise from the meanings the model listed."""
    if extras:
        options = [Option(id="understood", label="Answer the way you first understood it", constraint="Use the most direct reading of the question.")]
        options += [Option(id=column, label=f"Use {_meaning(column, currency)}", constraint=f"The answer must use the column {column}.") for column in extras[:3]]
        return Clarification(term="column", question="I am not sure which figure you mean. Which should I use?", options=options, source="model")
    if evidence.self_report:
        term = evidence.self_report[0]
        meanings = [m for m in term.meanings if m.strip()][:4]
        if len(meanings) >= 2:
            options = [Option(id=f"m{i}", label=meaning[:80], constraint=f"'{term.term[:40]}' means: {meaning[:80]}.") for i, meaning in enumerate(meanings, 1)]
            return Clarification(term=term.term[:40], question=f"What do you mean by '{term.term[:40]}'?", options=options, source="model")
    return None


def _query(question, full_question, db_path, currency, schema_text, linked, client, facts, extra_assumptions) -> Response:
    written = generate.write_sql(full_question, schema_text, linked, client)
    sql, columns, rows = sql_guard.run(written.sql, db_path)
    return Response(kind="answer", question=question, message=plain.sentence(columns, rows, currency), sql=sql, assumptions=extra_assumptions + written.assumptions,
                    date_range=written.date_range, data_range=f"{facts['first_date']} to {facts['last_date']}", result_kind=written.result_kind, columns=columns,
                    rows=[list(row) for row in rows], tables=linked.tables, linked_columns=linked.columns, ambiguous_terms=linked.ambiguous_terms)
