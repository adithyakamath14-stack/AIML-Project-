"""
ambiguity_cues.py
-----------------
Ambiguity cues for the deferral model (PROJECT_PLAN_v2, section 4): signs that a question is too vague to answer, whatever
the classifier thinks. They follow the labelling rules in docs/annotation_guidelines.md (rules 6 and 7).

  ambig_n_vague            vague words: good, better, important, doing well, numbers, trend, summary, "best" (but NOT "best selling"),
                           and Hinglish / Kannada equivalents
  ambig_vague_time         a time word with no fixed period: recently, lately, haal mein, these days
  ambig_n_unresolved_ref   a pronoun or "the previous one" with no earlier conversation to refer to. The system has no memory
  ambig_tell_me_about      "tell me about ..." (a topic, not a question)
  ambig_very_short         three words or fewer
  ambig_bare_question      only question words ("How much?", "Kitna?", "Which one?")
  ambig_no_entity_or_metric  no database word and no product name (see src/schema_grounding.py)
  ambig_n_tokens           number of words

These are hand-written rules: the word lists were written by the same assistant that wrote the questions, and the Hinglish and
Kannada entries are unreviewed by a native speaker. A cue is evidence, not a verdict ("good" can also appear in a general question).

Usage
    from ambiguity_cues import ambiguity_features
    ambiguity_features("Show me the best one")["ambig_n_vague"]      # 1
"""

from schema_grounding import analyse, tokens_of

VAGUE_WORDS = set("""good better great nice bad worse important interesting numbers trend trends summary overview problem problems performance business
accha achha acha achhe acche behtar theek olle chennaagi vyaapaara""".split())
VAGUE_PHRASES = [("doing", "well"), ("going", "well"), ("sold", "well"), ("going", "up"), ("going", "down"), ("how", "are", "things"),
                 ("kaisa", "chal"), ("kaisi", "chal"), ("chal", "raha"), ("chal", "rahi"), ("nadeyuttide",)]
BEST_EXEMPT_NEXT = {"selling", "sellers", "seller", "sold"}                    # "best selling" means by units: answerable
VAGUE_TIME_WORDS = {"lately", "recently", "recent", "nowadays", "iteechege"}
VAGUE_TIME_PHRASES = [("haal", "mein"), ("these", "days")]
PRONOUN_WORDS = {"it", "those", "them", "wo", "woh", "adu", "uska", "uski"}    # counted only in SHORT questions (see below)
PRONOUN_PHRASES = [("previous", "one"), ("last", "time"), ("same", "one"), ("that", "one"), ("that", "item"), ("that", "product"), ("pehle", "wale")]
SHORT_QUESTION = 6                                                             # pronoun words count only up to this many words
QUESTION_WORDS = set("how much many which one what who when where why kitna kitne kitni kaun kya sa eshtu yaava yaavudu enu kab".split())


def _contains(tokens, phrase):
    n = len(phrase)
    return any(tuple(tokens[i:i + n]) == phrase for i in range(len(tokens) - n + 1))


def ambiguity_features(question):
    """Numbers describing how vague a question is. All are 0 for a clear question."""
    tokens = tokens_of(question)
    n = len(tokens)

    n_vague = sum(1 for t in tokens if t in VAGUE_WORDS)
    n_vague += sum(1 for i, t in enumerate(tokens) if t == "best" and tokens[i + 1:i + 2] and tokens[i + 1] not in BEST_EXEMPT_NEXT)
    n_vague += int(n >= 1 and tokens[-1] == "best")                              # "Which is the best?"
    n_vague += sum(1 for p in VAGUE_PHRASES if _contains(tokens, p))

    vague_time = int(any(t in VAGUE_TIME_WORDS for t in tokens) or any(_contains(tokens, p) for p in VAGUE_TIME_PHRASES))

    n_ref = sum(1 for p in PRONOUN_PHRASES if _contains(tokens, p))
    if n <= SHORT_QUESTION:
        n_ref += sum(1 for t in tokens if t in PRONOUN_WORDS)

    tell_me_about = int(tokens[:3] == ["tell", "me", "about"] or "bagge" in tokens or _contains(tokens, ("baare", "mein")))
    grounding = analyse(question)
    return {"ambig_n_vague": n_vague, "ambig_vague_time": vague_time, "ambig_n_unresolved_ref": n_ref,
            "ambig_tell_me_about": tell_me_about, "ambig_very_short": int(n <= 3),
            "ambig_bare_question": int(0 < n <= 3 and all(t in QUESTION_WORDS for t in tokens)),
            "ambig_no_entity_or_metric": int(not (grounding["schema_match"] or grounding["product_name_match"])),
            "ambig_n_tokens": n}


if __name__ == "__main__":
    import sys
    for text in sys.argv[1:] or ["Show me the best one", "What are my best selling items?", "How many did it sell?"]:
        print(text, "->", ambiguity_features(text))
