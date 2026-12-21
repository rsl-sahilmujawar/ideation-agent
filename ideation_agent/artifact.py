"""Renders and writes problem-statement.md from an approved state."""

from __future__ import annotations

from pathlib import Path

from .state import UNKNOWN, answer_summary


def _cell(text: str | None) -> str:
    if text is None:
        return "Unknown"
    return " ".join(text.split()).replace("|", "\\|")


def render_markdown(state: dict) -> str:
    """Approved statement plus the collected business context. Nothing else."""
    if not state.get("detail", "").strip():
        raise ValueError("cannot render problem-statement.md: detail is empty")

    rows = []
    for q in answer_summary(state):
        answer = "Unknown" if q["status"] == UNKNOWN else q["answer"]
        rows.append(f"| {_cell(q['question'])} | {_cell(answer)} |")

    return "\n".join(
        [
            "# Problem Statement",
            "",
            "Status: Approved",
            "",
            state["detail"].strip(),
            "",
            "## Business Context",
            "",
            "| Question | Answer |",
            "|---|---|",
            *rows,
            "",
        ]
    )


def write_artifact(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
