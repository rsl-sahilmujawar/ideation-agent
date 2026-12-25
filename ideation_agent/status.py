"""The text /status shows: the stages, then the current stage's questions and answers."""

from __future__ import annotations

from collections.abc import Collection, Sequence

from .core import state as st
from .core.spec import ArtifactSpec, State
from .core.workflow import ArtifactWorkflow

MAX_ANSWER_SHOWN = 70


def status_text(
    stages: Sequence[ArtifactSpec], done: Collection[str], index: int, current: ArtifactWorkflow | None
) -> str:
    """`done` holds the names of approved stages; `index` is the current stage, or len(stages) when all are done."""
    lines = ["Stages:"]
    for i, spec in enumerate(stages):
        mark = "▸" if i == index else "✓" if spec.name in done else " "
        lines.append(f"  {mark} {i + 1}. {spec.title}")
    if current is not None and current.state is not None and index < len(stages):
        lines += ["", *_question_lines(stages[index].title, current.state, current.current_question)]
    return "\n".join(lines)


def _question_lines(title: str, state: State, current_question: str | None) -> list[str]:
    questions = state["questions"]
    answered = sum(q["status"] == st.ANSWERED for q in questions)
    unknown = sum(q["status"] == st.UNKNOWN for q in questions)
    lines = [f"{title}: {answered} answered, {unknown} unknown, {len(questions) - answered - unknown} to go"]
    for q in questions:
        if q["status"] == st.ANSWERED:
            lines.append(f"  ✓ {q['question']}\n      {_shorten(q['answer'])}")
        elif q["status"] == st.UNKNOWN:
            lines.append(f"  ? {q['question']}\n      Unknown")
        else:
            lines.append(f"  {'▸' if q['id'] == current_question else '○'} {q['question']}")
    return lines


def _shorten(answer: str) -> str:
    text = " ".join(answer.split())
    return text if len(text) <= MAX_ANSWER_SHOWN else text[: MAX_ANSWER_SHOWN - 1] + "…"
