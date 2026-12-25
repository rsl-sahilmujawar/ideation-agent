"""Checks that an answer the model wrote rests on text the user actually gave.

The model may reword, but it may not add. An answer is grounded when every number in it appears in the source,
and nearly all of the content words it adds beyond the question's own wording appear in the source. An answer
made only of the question's words ("High" for "high, medium or low?") is not grounded. Words are compared by
stem, so "shows" matches "show".

A failed check is safe: the answer is dropped and the question is asked as usual.
"""

from __future__ import annotations

import re

# Share of the answer's added content words that must come from the source. Below 1.0 so a long, fair rewording
# may add a joining word; a short answer (four added words or fewer) must take every word from the source.
MIN_GROUNDED_SHARE = 0.8

# Replies that mean "no answer". An extracted answer like this is not an answer: the question stays pending.
NON_ANSWERS = {
    "unknown",
    "not known",
    "not yet known",
    "n a",
    "na",
    "none",
    "not provided",
    "not specified",
    "not stated",
    "not mentioned",
    "not applicable",
    "no answer",
    "tbd",
    "not given",
    "not available",
}

STOPWORDS = set(
    """a an and are as at be been being but by can could did do does for from had has have how i if in into is it
    its it's may might must of on or our over should so such than that the their them then there these they this
    those through to too under up us very was we were what when where which while who whom why will with would you
    your about also any each other more most some only own same both just yet all because before after during
    out off again further once here many much per via""".split()  # noqa: SIM905  (a list of 130 literals reads worse)
)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", text.lower())


def _stem(word: str) -> str:
    for suffix in ("ies", "ing", "es", "ed", "ly", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _content(words: list[str]) -> list[str]:
    return [w for w in words if not w.isdigit() and w not in STOPWORDS and len(w) > 2]


def is_non_answer(answer: str) -> bool:
    return " ".join(_words(answer)) in NON_ANSWERS


def is_grounded(answer: str, source: str, question: str = "") -> bool:
    """True if `answer` adds nothing that is not in `source` (or in the wording of `question`)."""
    source_words = _words(source)
    numbers = {w for w in source_words if any(c.isdigit() for c in w)}
    if any(any(c.isdigit() for c in w) and w not in numbers for w in _words(answer)):
        return False

    from_source = {_stem(w) for w in source_words}
    from_question = {_stem(w) for w in _words(question)}
    # Only the words the answer adds beyond the question's own wording are checked against the source, so
    # borrowed words ("Explicitly not try to do: ...") cannot pad the share.
    added = [w for w in (_stem(w) for w in _content(_words(answer))) if w not in from_question]
    if not added:
        # Nothing but the question's words: "High" for "high, medium or low?" says nothing the user said.
        return not _content(_words(answer))
    return sum(w in from_source for w in added) / len(added) >= MIN_GROUNDED_SHARE
