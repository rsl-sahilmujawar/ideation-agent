from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

PENDING = "pending"
ANSWERED = "answered"
UNKNOWN = "unknown"
IN_PROGRESS = "in_progress"
DONE = "done"

GOAL_FIELDS = (
    "description",
    "business_justification",
    "expected_outcome",
    "target_audience",
    "priority",
    "success_metrics",
    "target_timeline",
    "dependencies",
)


def new_state(problem_statement: str = "", market_research: str = "") -> dict[str, Any]:
    return {
        "name": "business-goals",
        "status": IN_PROGRESS,
        "context": {
            "problem_statement": problem_statement,
            "market_research": market_research,
        },
        "goals": [],
        "constraints": [],
        "assumptions": [],
        "workflow": {
            "resume_at": "load_inception_context",
            "current_question": None,
            "approved": False,
            "prompt": "Loading the approved problem statement and market research.",
        },
    }


def save_state(path: Path, state: dict[str, Any]) -> None:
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


def load_state(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def goal_by_id(state: dict[str, Any], goal_id: str) -> dict[str, Any]:
    for goal in state["goals"]:
        if goal["goal_id"] == goal_id:
            return goal
    raise KeyError(f"unknown goal id: {goal_id}")


def next_incomplete_goal(state: dict[str, Any]) -> dict[str, Any] | None:
    for goal in state["goals"]:
        for field in GOAL_FIELDS:
            value = goal.get(field)
            if value in (None, "", []):
                return goal
    return None
