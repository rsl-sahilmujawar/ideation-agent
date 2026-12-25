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
from pathlib import Path
from typing import Any
from uuid import uuid4

from .errors import StateError
from .spec import ArtifactSpec, State

PENDING, ANSWERED, UNKNOWN = "pending", "answered", "unknown"
IN_PROGRESS, DONE = "in_progress", "done"
UNKNOWN_ANSWER = "Unknown"
RESUME_AT_START = "extract_problem_context"


def new_state(spec: ArtifactSpec) -> State:
    return {
        "name": spec.name,
        "status": IN_PROGRESS,
        "detail": "",
        "draft": None,
        "questions": [{"id": q.id, "question": q.question, "answer": None, "status": PENDING} for q in spec.questions],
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
            found: State = entry
            return found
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


def write_text_atomic(path: Path, text: str, mode: int = 0o666) -> None:
    """Replace the file in one step, so an interrupted write cannot leave it half-written.
    `mode` is the permission of the new file, before the umask is applied."""
    path = path.resolve()  # write through a symlink instead of replacing it
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".tmp-{uuid4().hex}{path.suffix}")
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w", encoding="utf-8") as fh:
            fh.write(text)
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def save_state(path: Path, state: State | list[State]) -> None:
    """Save progress, readable by the owner only: it holds everything the user typed."""
    write_text_atomic(path, json.dumps(state, indent=2, ensure_ascii=False) + "\n", mode=0o600)


def _load(path: Path, expected: type) -> Any:  # noqa: ANN401  (JSON; the callers narrow it)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StateError(f"Cannot read saved progress in {path}: {exc}. Repair the file, or move it away.") from exc
    if not isinstance(data, expected):
        raise StateError(f"Saved progress in {path} has an unexpected shape. Repair the file, or move it away.")
    return data


def load_state(path: Path) -> State | None:
    """Load an artifact's saved state. None if there is none; StateError if it cannot be read."""
    state: State | None = _load(path, dict)
    return state


def load_history(path: Path) -> list[State]:
    """Load the undo history, oldest first. Empty if there is none."""
    history: list[State] | None = _load(path, list)
    return history or []
