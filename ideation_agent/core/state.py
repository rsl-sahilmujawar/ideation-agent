"""Artifact state and JSON persistence, shared by every artifact.

Shape:

    {
      "name": "<artifact name>",
      "status": "in_progress" | "done",
      "detail": "<preview text shown at approval>",
      "draft": {...} | null,          # the agent's structured draft
      "questions": [{"id", "question", "answer", "status"}, ...],
      "workflow": {"resume_at", "current_question", "approved", "prompt", "initial_description"}
    }

Question status is one of: pending, answered, unknown.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .spec import ArtifactSpec

PENDING, ANSWERED, UNKNOWN = "pending", "answered", "unknown"
IN_PROGRESS, DONE = "in_progress", "done"
UNKNOWN_ANSWER = "Unknown"
RESUME_AT_START = "extract_problem_context"

State = dict[str, Any]


def new_state(spec: ArtifactSpec) -> State:
    return {
        "name": spec.name,
        "status": IN_PROGRESS,
        "detail": "",
        "draft": None,
        "questions": [
            {"id": q.id, "question": q.question, "answer": None, "status": PENDING} for q in spec.questions
        ],
        "workflow": {
            "resume_at": RESUME_AT_START,
            "current_question": None,
            "approved": False,
            "prompt": spec.first_prompt,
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


def answer_summary(state: State) -> list[dict[str, Any]]:
    """Compact view of the questions, for prompts and rendering."""
    return [
        {"id": q["id"], "question": q["question"], "answer": q["answer"], "status": q["status"]}
        for q in state["questions"]
    ]


def save_state(path: Path, state: Any) -> None:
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


def load_state(path: Path) -> Any:
    """Load JSON written by save_state (a state dict, or a list of them for undo history). None if absent."""
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
