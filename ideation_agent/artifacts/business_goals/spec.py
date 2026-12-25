"""Business Goals artifact: the measurable business outcomes the initiative must achieve.

Business-level only. Goals, metrics, timelines and audiences come only from the user's answers or the
approved earlier artifacts; anything else is marked [TBD]. A number in a goal that the user never
supplied is marked [UNVERIFIED].

Inputs: the pipeline gives this stage every approved earlier artifact (Problem Statement and Market
Research) as read-only background, so it runs after Market Research.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...core.rendering import TBD, approved_document, checked_bullets, checked_line, flat, user_input
from ...core.spec import ArtifactSpec, QuestionSpec, State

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


def _value(value: object, said: str) -> str:
    if isinstance(value, list):
        items = [checked_line(str(v), said) for v in value if flat(str(v))]
        return ", ".join(items) if items else TBD
    text = flat(str(value)) if value not in (None, "") else ""
    return checked_line(text, said) if text else TBD


def _is_primary(goal: State) -> bool:
    return flat(goal.get("priority")).lower() in _PRIMARY_PRIORITIES


def _goal_list(goals: list[State], said: str) -> list[str]:
    return [f"- **{g['name']}** - {_value(g.get('description'), said)}" for g in goals]


def render_body(state: State) -> str:
    draft = state.get("draft")
    if not draft or not draft.get("goals"):
        raise ValueError("cannot render business-goals.md: no goals identified")
    said = user_input(state)
    goals = draft["goals"]
    primary = [g for g in goals if _is_primary(g)] or goals
    secondary = [g for g in goals if g not in primary]

    overview = flat(draft.get("overview"))
    body = [
        "## Overview",
        "",
        checked_line(overview, said) if overview else f"{TBD} The user did not describe the business outcomes.",
        "",
        "## Primary Business Goals",
        "",
        *_goal_list(primary, said),
    ]
    if secondary:
        body += ["", "## Secondary Business Goals", "", *_goal_list(secondary, said)]

    body += ["", "## Goal Details", ""]
    for goal in goals:
        body += [
            f"### {goal['name']}",
            "",
            f"- **Description:** {_value(goal.get('description'), said)}",
            f"- **Business justification:** {_value(goal.get('business_justification'), said)}",
            f"- **Expected business outcome:** {_value(goal.get('expected_outcome'), said)}",
            f"- **Target audience / stakeholders:** {_value(goal.get('target_audience'), said)}",
            f"- **Priority:** {_value(goal.get('priority'), said)}",
            f"- **Success metrics / KPIs:** {_value(goal.get('success_metrics'), said)}",
            f"- **Target timeline:** {_value(goal.get('target_timeline'), said)}",
            f"- **Dependencies:** {_value(goal.get('dependencies'), said)}",
            "",
        ]

    metrics: list[str] = []
    for goal in goals:
        metrics.extend(flat(m) for m in goal.get("success_metrics") or [] if flat(m))
    body += [
        "## Business Success Metrics",
        "",
        *checked_bullets(list(dict.fromkeys(metrics)), said, f"{TBD} No success metrics were provided by the user."),
        "",
        "## Business Constraints and Assumptions",
        "",
        "### Constraints",
        "",
        *checked_bullets(draft.get("constraints") or [], said, "None identified"),
        "",
        "### Assumptions",
        "",
        *checked_bullets(draft.get("assumptions") or [], said, "None identified"),
    ]
    return "\n".join(body) + "\n"


def render_preview(state: State) -> str:
    return render_body(state).strip()


def render_artifact(state: State) -> str:
    return approved_document("Business Goals", render_body(state))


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
