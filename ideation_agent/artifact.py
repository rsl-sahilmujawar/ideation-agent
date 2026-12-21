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


def _display(value: object) -> str:
    if value in (None, "", []):
        return "TBD"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value).replace("|", "\\|")


def render_business_goals(state: dict) -> str:
    goals = state.get("goals", [])
    if not goals:
        raise ValueError("cannot render business-goals.md: no goals identified")

    lines = [
        "# Business Goals",
        "",
        "Status: Approved",
        "",
        "## 1. Overview",
        "",
        state.get("detail", "").strip() or "Business goals derived from the approved problem statement and market research.",
        "",
        "## 2. Primary Business Goals",
        "",
    ]
    primary = [goal for goal in goals if str(goal.get("priority", "")).lower() in ("high", "primary", "1")]
    primary = primary or goals
    for goal in primary:
        lines.append(f"- **{goal['goal_id']}: {goal['name']}** - {_display(goal.get('description'))}")

    secondary = [goal for goal in goals if goal not in primary]
    if secondary:
        lines.extend(["", "## 3. Secondary Business Goals", ""])
        for goal in secondary:
            lines.append(f"- **{goal['goal_id']}: {goal['name']}** - {_display(goal.get('description'))}")

    lines.extend(["", "## 4. Goal Details", ""])
    for goal in goals:
        lines.extend([
            f"### {goal['goal_id']}: {goal['name']}",
            "",
            f"- **Description:** {_display(goal.get('description'))}",
            f"- **Business justification:** {_display(goal.get('business_justification'))}",
            f"- **Expected business outcome:** {_display(goal.get('expected_outcome'))}",
            f"- **Target audience / stakeholders:** {_display(goal.get('target_audience'))}",
            f"- **Priority:** {_display(goal.get('priority'))}",
            f"- **Success metrics / KPIs:** {_display(goal.get('success_metrics'))}",
            f"- **Target timeline:** {_display(goal.get('target_timeline'))}",
            f"- **Dependencies:** {_display(goal.get('dependencies'))}",
            "",
        ])

    lines.extend(["## 5. Business Success Metrics", ""])
    metrics = []
    for goal in goals:
        for metric in goal.get("success_metrics", []) or []:
            metrics.append(str(metric))
    lines.extend([f"- {metric}" for metric in dict.fromkeys(metrics)] or ["- TBD"])

    lines.extend(["", "## 6. Business Constraints and Assumptions", ""])
    lines.extend(["### Constraints", ""])
    lines.extend([f"- {item}" for item in state.get("constraints", [])] or ["- None identified"])
    lines.extend(["", "### Assumptions", ""])
    lines.extend([f"- {item}" for item in state.get("assumptions", [])] or ["- None identified"])

    lines.extend([
        "",
        "## 7. Summary",
        "",
        "These goals summarize the validated business outcomes for the approved initiative.",
        "",
    ])
    return "\n".join(lines)
