"""Rendering helpers shared by the artifact specs: Markdown pieces, and the rules that mark unsupported text."""

from __future__ import annotations

import re
from collections.abc import Iterable

from . import state as st
from .spec import State

UNVERIFIED = "[UNVERIFIED]"
TBD = "[TBD]"

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
# Replies that mean "no answer", whether or not the user chose the unknown path.
_NO_ANSWER = re.compile(
    r"^\s*(not yet known|not known|unknown|not sure|no idea|don'?t know|i don'?t know|n/?a|none|"
    r"not provided|not applicable|tbd)\.?\s*$",
    re.IGNORECASE,
)


def flat(text: object) -> str:
    """The text on one line, with runs of whitespace collapsed. Empty for None."""
    return " ".join(str(text or "").split())


def cell(text: object, empty: str = "TBD") -> str:
    """Text made safe for a Markdown table cell."""
    return flat(text).replace("|", "\\|") or empty


def bullets(values: Iterable[object], empty: str) -> list[str]:
    """One bullet per non-blank value, or a single bullet saying `empty`."""
    return [f"- {flat(v)}" for v in values if flat(v)] or [f"- {empty}"]


def user_answer(state: State, qid: str) -> str | None:
    """The user's answer, or None when there is no real answer (unknown, or a 'not known' reply)."""
    entry = st.question_entry(state, qid)
    if entry["status"] != st.ANSWERED or not entry["answer"]:
        return None
    text = flat(entry["answer"])
    return None if _NO_ANSWER.match(text) else text


def user_input(state: State) -> str:
    """Everything the user actually said: the first description and every answer. Never the background."""
    parts = [state["workflow"].get("initial_description") or ""]
    parts += [q["answer"] or "" for q in state["questions"] if q["status"] == st.ANSWERED]
    return " ".join(parts)


def checked_line(text: object, source: str) -> str:
    """Model-written text on one line, marked as unverified if it holds a number that is not in `source`."""
    line = flat(text)
    supplied = set(_NUMBER.findall(source))
    if any(number not in supplied for number in _NUMBER.findall(line)):
        return f"{line} {UNVERIFIED}"
    return line


def checked_bullets(values: Iterable[object], source: str, empty: str) -> list[str]:
    return [f"- {checked_line(v, source)}" for v in values if flat(v)] or [f"- {empty}"]


def approved_document(title: str, body: str) -> str:
    """The final artifact: title and status above the body the user approved."""
    return "\n".join([f"# {title}", "", "Status: Approved", "", body])
