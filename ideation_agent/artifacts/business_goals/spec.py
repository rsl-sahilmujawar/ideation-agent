"""Business Goals artifact: the measurable business outcomes the initiative must achieve.

Business-level only. Goals, metrics, timelines and audiences come only from the user's answers or the
approved earlier artifacts; anything else is marked [TBD]. A number in a goal that the user never
supplied is marked [UNVERIFIED].

Inputs: the pipeline gives this stage every approved earlier artifact (Problem Statement and Market
Research) as read-only background, so it runs after Market Research.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from ...core import state as st
from ...core.spec import ArtifactSpec, QuestionSpec

UNVERIFIED = "[UNVERIFIED]"
TBD = "[TBD]"
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
_NO_ANSWER = re.compile(
    r"^\s*(not yet known|not known|unknown|not sure|no idea|don'?t know|i don'?t know|n/?a|none|"
    r"not provided|not applicable|tbd)\.?\s*$",
    re.IGNORECASE,
)

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec(
        "goals-outcomes", "Which business outcomes must this initiative achieve? Name each one in a sentence."
    ),
    QuestionSpec("goals-justification", "Why does each outcome matter to the business?"),
    QuestionSpec("goals-audience", "Who benefits from each outcome: which users, customers or stakeholders?"),
    QuestionSpec("goals-priority", "How important is each outcome: high, medium or low?"),
    QuestionSpec(
        "goals-metrics", "How will you know each outcome has been achieved? Include numbers only if you know them."
    ),
    QuestionSpec("goals-timeline", "By when should each outcome be achieved?"),
    QuestionSpec("goals-dependencies", "What must be in place first for each outcome to happen?"),
    QuestionSpec(
        "goals-constraints", "What business constraints must the goals respect, such as budget, policy or regulation?"
    ),
)

SYSTEM_PROMPT = """\
You are a Senior Business Analyst in the AIDLC Inception phase.

Identify and clarify measurable business goals based only on the user's answers and the approved
problem statement and market research. Focus on business outcomes, users, market opportunities,
priorities, success measures, timelines, constraints, and dependencies.

Do not propose technologies, architectures, implementation details, or unsupported targets.
Do not repeat information already established in the source documents or in the answers.
Mark unknown values as unknown; never invent metrics, timelines, audiences, or assumptions.
Ask one short, context-aware question at a time, and never ask again for an answer already given.
"""

REFINE_INSTRUCTIONS = (
    "Fill the draft fields:\n"
    "- overview: one or two sentences on the business outcomes the initiative must achieve.\n"
    "- goals: one entry per outcome the answers name. Copy the name, description, justification, expected "
    "outcome, audience, priority, metrics, timeline and dependencies from the answers. Leave a field empty "
    "when the answers do not state it. Priority is one of High, Medium, Low.\n"
    "- constraints: the business constraints the answers name.\n"
    "- assumptions: assumptions the answers state explicitly. Do not add new ones.\n"
    "Rules: use only the answers and earlier approved context. Copy any numbers exactly; do not add figures. "
    "Unknown answers must not appear as content. No technology or implementation detail."
)

APPROVAL_QUESTION = "Do these business goals accurately represent the outcomes you want to achieve?"

_PRIMARY_PRIORITIES = {"high", "primary", "1"}


class BusinessGoalItem(BaseModel):
    name: str = Field(description="Short name for the outcome.")
    description: str = Field(default="", description="What the outcome is.")
    business_justification: str = Field(default="", description="Why it matters to the business.")
    expected_outcome: str = Field(default="", description="The expected business result.")
    target_audience: str = Field(default="", description="Users, customers or stakeholders who benefit.")
    priority: str = Field(default="", description="High, Medium or Low, as the answers state it.")
    success_metrics: list[str] = Field(default_factory=list)
    target_timeline: str = Field(default="")
    dependencies: list[str] = Field(default_factory=list)


class BusinessGoalsDraft(BaseModel):
    overview: str = Field(default="", description="One or two sentences on the outcomes the initiative must achieve.")
    goals: list[BusinessGoalItem] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering


def _flat(text: str | None) -> str:
    return " ".join((text or "").split())


def _user_input(state: dict) -> str:
    parts = [state["workflow"].get("initial_description") or ""]
    parts += [q["answer"] or "" for q in state["questions"] if q["status"] == st.ANSWERED]
    return " ".join(parts)


def _line(text: str, user_input: str) -> str:
    """A model line is kept only if every number in it appears in the user's input; otherwise it is marked."""
    text = _flat(text)
    supplied = set(_NUMBER.findall(user_input))
    if any(tok not in supplied for tok in _NUMBER.findall(text)):
        return f"{text} {UNVERIFIED}"
    return text


def _value(value: object, user_input: str) -> str:
    if isinstance(value, list):
        items = [_line(str(v), user_input) for v in value if _flat(str(v))]
        return ", ".join(items) if items else TBD
    text = _flat(str(value)) if value not in (None, "") else ""
    return _line(text, user_input) if text else TBD


def _bullets(values: list[str], user_input: str, empty: str) -> list[str]:
    lines = [f"- {_line(v, user_input)}" for v in values if _flat(v)]
    return lines or [f"- {empty}"]


def _is_primary(goal: dict) -> bool:
    return _flat(goal.get("priority")).lower() in _PRIMARY_PRIORITIES


def _goal_list(goals: list[dict], user_input: str) -> list[str]:
    return [f"- **{g['name']}** - {_value(g.get('description'), user_input)}" for g in goals]


def render_body(state: dict) -> str:
    draft = state.get("draft")
    if not draft or not draft.get("goals"):
        raise ValueError("cannot render business-goals.md: no goals identified")
    user_input = _user_input(state)
    goals = draft["goals"]
    primary = [g for g in goals if _is_primary(g)] or goals
    secondary = [g for g in goals if g not in primary]

    overview = _flat(draft.get("overview"))
    body = [
        "## Overview",
        "",
        _line(overview, user_input) if overview else f"{TBD} The user did not describe the business outcomes.",
        "",
        "## Primary Business Goals",
        "",
        *_goal_list(primary, user_input),
    ]
    if secondary:
        body += ["", "## Secondary Business Goals", "", *_goal_list(secondary, user_input)]

    body += ["", "## Goal Details", ""]
    for goal in goals:
        body += [
            f"### {goal['name']}",
            "",
            f"- **Description:** {_value(goal.get('description'), user_input)}",
            f"- **Business justification:** {_value(goal.get('business_justification'), user_input)}",
            f"- **Expected business outcome:** {_value(goal.get('expected_outcome'), user_input)}",
            f"- **Target audience / stakeholders:** {_value(goal.get('target_audience'), user_input)}",
            f"- **Priority:** {_value(goal.get('priority'), user_input)}",
            f"- **Success metrics / KPIs:** {_value(goal.get('success_metrics'), user_input)}",
            f"- **Target timeline:** {_value(goal.get('target_timeline'), user_input)}",
            f"- **Dependencies:** {_value(goal.get('dependencies'), user_input)}",
            "",
        ]

    metrics = []
    for goal in goals:
        metrics.extend(_flat(m) for m in goal.get("success_metrics") or [] if _flat(m))
    body += [
        "## Business Success Metrics",
        "",
        *_bullets(list(dict.fromkeys(metrics)), user_input, f"{TBD} No success metrics were provided by the user."),
        "",
        "## Business Constraints and Assumptions",
        "",
        "### Constraints",
        "",
        *_bullets(draft.get("constraints") or [], user_input, "None identified"),
        "",
        "### Assumptions",
        "",
        *_bullets(draft.get("assumptions") or [], user_input, "None identified"),
    ]
    return "\n".join(body) + "\n"


def render_preview(state: dict) -> str:
    return render_body(state).strip()


def render_artifact(state: dict) -> str:
    return "\n".join(["# Business Goals", "", "Status: Approved", "", render_body(state)])


SPEC = ArtifactSpec(
    name="business-goals",
    title="Business Goals",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=BusinessGoalsDraft,
    first_prompt="Describe the business outcomes you want this initiative to achieve.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
