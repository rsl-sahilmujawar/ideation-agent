"""Artifact state: the StateGraph state for problem-statement.md, plus JSON persistence.

Shape (the spec's schema, plus a `workflow` block that records where to resume):

    {
      "name": "problem-statement",
      "status": "in_progress" | "done",
      "detail": "<consolidated problem statement>",
      "questions": [{"id", "question", "answer", "status"}, ...],
      "workflow": {"resume_at", "current_question", "approved", "prompt"}
    }

Question status is one of: pending, answered, unknown.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .questions import QUESTION_BANK

ARTIFACT_NAME = "problem-statement"
PENDING, ANSWERED, UNKNOWN = "pending", "answered", "unknown"
IN_PROGRESS, DONE = "in_progress", "done"
UNKNOWN_ANSWER = "Unknown"

State = dict[str, Any]


def new_state() -> State:
    return {
        "name": ARTIFACT_NAME,
        "status": IN_PROGRESS,
        "detail": "",
        "questions": [
            {"id": q.id, "question": q.question, "answer": None, "status": PENDING}
            for q in QUESTION_BANK
        ],
        "workflow": {
            "resume_at": "extract_problem_context",
            "current_question": None,
            "approved": False,
            "prompt": "Describe the business problem you want to address.",
        },
    }


def question_entry(state: State, qid: str) -> dict[str, Any]:
    for entry in state["questions"]:
        if entry["id"] == qid:
            return entry
    raise KeyError(f"unknown question id: {qid}")


def set_answer(state: State, qid: str, answer: str | None, status: str) -> None:
    """Store an answer and its status. Callers decide whether overwriting is allowed."""
    if status not in (PENDING, ANSWERED, UNKNOWN):
        raise ValueError(f"invalid question status: {status}")
    entry = question_entry(state, qid)
    entry["answer"] = answer
    entry["status"] = status


def pending_question_ids(state: State) -> list[str]:
    return [q["id"] for q in state["questions"] if q["status"] == PENDING]


def is_complete(state: State) -> bool:
    return not pending_question_ids(state)


def answer_summary(state: State) -> list[dict[str, Any]]:
    """Compact view of the questions, for prompts and rendering."""
    return [
        {"id": q["id"], "question": q["question"], "answer": q["answer"], "status": q["status"]}
        for q in state["questions"]
    ]


def save_state(path: Path, state: State) -> None:
    """Write state atomically so an interrupted save cannot leave half-written JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_state(path: Path) -> State | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
