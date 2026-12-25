"""Rendering helpers shared by the artifact specs: Markdown pieces, and the rules that mark unsupported text."""

from __future__ import annotations

import re
from collections.abc import Iterable

from . import state as st
from .grounding import is_grounded, is_non_answer
from .spec import State

UNVERIFIED = "[UNVERIFIED]"
TBD = "[TBD]"
PROPOSED = "[PROPOSED]"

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


def is_stated(text: object, said: str) -> bool:
    """True if the user's own words support the text. An empty or "unknown" value claims nothing, so it passes."""
    line = flat(text)
    return not line or is_non_answer(line) or is_grounded(line, said)


def design_line(text: object, said: str) -> str:
    """Design text on one line: `[TBD]` if there is none, and labelled if the agent proposed it."""
    line = flat(text)
    if not line or is_non_answer(line):
        return TBD
    return line if is_stated(line, said) else f"{line} {PROPOSED}"


def design_bullets(values: Iterable[object], said: str, empty: str) -> list[str]:
    lines = [f"- {design_line(v, said)}" for v in values if flat(v) and not is_non_answer(flat(v))]
    return lines or [f"- {TBD} {empty}"]


def design_table(header: tuple[str, ...], rows: Iterable[tuple[object, ...]], said: str, empty: str) -> list[str]:
    """A table with a last column saying whose each row is. One proposed cell makes the whole row a proposal,
    so a technology the agent chose cannot hide in a row the user mostly described."""
    lines = []
    for row in rows:
        basis = "Stated" if all(is_stated(value, said) for value in row) else "Proposed"
        cells = [cell("" if is_non_answer(flat(value)) else value) for value in row]
        lines.append("| " + " | ".join([*cells, basis]) + " |")
    if not lines:
        return [f"- {TBD} {empty}"]
    return ["| " + " | ".join([*header, "Basis"]) + " |", "|" + "---|" * (len(header) + 1), *lines]


DESIGN_NOTE = (
    f"Items marked {PROPOSED}, or *Proposed* in a table, are the agent's suggestions: your answers in this stage do "
    f"not state them. Confirm each one before building on it. *Stated* means the words are "
    f"yours; check that they are applied to the right thing. {TBD} marks what is still open."
)


def design_body(sections: list[tuple[str, list[str]]]) -> str:
    """The numbered sections of a design document, under the note that explains its labels."""
    lines = [DESIGN_NOTE, ""]
    for heading, content in sections:
        lines += [f"## {heading}", "", *content, ""]
    return "\n".join(lines)


def approved_document(title: str, body: str) -> str:
    """The final artifact: title and status above the body the user approved."""
    return "\n".join([f"# {title}", "", "Status: Approved", "", body])
