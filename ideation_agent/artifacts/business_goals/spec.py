"""Business Goals artifact: the measurable outcomes the initiative should achieve, their priority, timing and dependencies.

Business-level only. Goals, metrics and timelines come from the user's answers. Anything the user did not give
is shown as TBD, and no metric or date is invented.

Inputs: the pipeline gives this stage every approved earlier artifact (Problem Statement and Market Research)
as read-only background, so it runs after both.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...core.spec import ArtifactSpec, QuestionSpec

TBD = "TBD"

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("goals-outcomes", "Which business outcomes should this initiative achieve? List each one with a short name."),
    QuestionSpec("goals-audience", "Who benefits from each outcome?"),
    QuestionSpec("goals-priority", "Which outcome matters most, and how do the others rank?"),
    QuestionSpec("goals-success", "How would you measure success for each outcome? Give measures you have, or say unknown."),
    QuestionSpec("goals-timeline", "When should each outcome be achieved, if you know?"),
    QuestionSpec("goals-dependencies", "What must happen first, or what does each outcome depend on?"),
    QuestionSpec("goals-constraints", "What constraints limit these outcomes, such as budget, time, policy or staffing?"),
    QuestionSpec("goals-assumptions", "What assumptions are these outcomes based on?"),
)

SYSTEM_PROMPT = """\
You are a senior business analyst in the AIDLC Inception phase.

Identify and clarify measurable business goals based only on the user's answers and the approved problem
statement and market research. Focus on business outcomes, users, priorities, success measures, timelines,
constraints and dependencies.

Do not propose technologies, architectures, implementation details or unsupported targets. Do not repeat
information already established in the source documents. Mark unknown values as unknown; never invent metrics,
timelines, audiences or assumptions.

Ask one short, context-aware question at a time, and never ask again for an answer already given.
"""

REFINE_INSTRUCTIONS = (
    "Fill the draft fields:\n"
    "- goals: one entry per outcome the answers name. For each, give the name, a description, the audience, "
    "the priority, the success measures, the timeline and the dependencies, using only what the answers state. "
    "Leave a field empty if the answers do not give it.\n"
    "- constraints: the constraints the answers name.\n"
    "- assumptions: the assumptions the answers name.\n"
    "Rules: use only the answers. Copy numbers and dates exactly; do not add any. Do not add goals, audiences or "
    "metrics the answers do not state."
)

APPROVAL_QUESTION = "Do these business goals accurately represent the outcomes you want to achieve?"


class BusinessGoal(BaseModel):
    name: str
    description: str = ""
    audience: str = ""
    priority: str = ""
    success_metrics: list[str] = Field(default_factory=list)
    timeline: str = ""
    dependencies: list[str] = Field(default_factory=list)


class BusinessGoalsDraft(BaseModel):
    goals: list[BusinessGoal] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering

def _display(value: object) -> str:
    if value in (None, "", []):
        return TBD
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value).replace("|", "\\|")


def _goals(state: dict) -> list[dict]:
    draft = state.get("draft") or {}
    goals = [g for g in draft.get("goals") or [] if (g.get("name") or "").strip()]
    if not goals:
        raise ValueError("cannot render business-goals.md: no goals identified")
    return goals


def render_body(state: dict) -> str:
    goals = _goals(state)
    draft = state["draft"]
    ids = [f"goal-{i}" for i in range(1, len(goals) + 1)]

    def is_primary(goal: dict) -> bool:
        return str(goal.get("priority", "")).lower() in ("high", "primary", "1")

    primary = [(i, g) for i, g in zip(ids, goals) if is_primary(g)] or list(zip(ids, goals))
    secondary = [(i, g) for i, g in zip(ids, goals) if (i, g) not in primary]

    lines = [
        "## 1. Overview",
        "",
        "These goals are derived from the approved problem statement and market research, and from the user's answers.",
        "",
        "## 2. Primary Business Goals",
        "",
    ]
    lines += [f"- **{i}: {g['name']}** - {_display(g.get('description'))}" for i, g in primary]
    if secondary:
        lines += ["", "## 3. Secondary Business Goals", ""]
        lines += [f"- **{i}: {g['name']}** - {_display(g.get('description'))}" for i, g in secondary]

    lines += ["", "## 4. Goal Details", ""]
    for i, g in zip(ids, goals):
        lines += [
            f"### {i}: {g['name']}",
            "",
            f"- **Description:** {_display(g.get('description'))}",
            f"- **Target audience / stakeholders:** {_display(g.get('audience'))}",
            f"- **Priority:** {_display(g.get('priority'))}",
            f"- **Success metrics / KPIs:** {_display(g.get('success_metrics'))}",
            f"- **Target timeline:** {_display(g.get('timeline'))}",
            f"- **Dependencies:** {_display(g.get('dependencies'))}",
            "",
        ]

    lines += ["## 5. Business Success Metrics", ""]
    metrics = [str(m) for g in goals for m in (g.get("success_metrics") or [])]
    lines += [f"- {m}" for m in dict.fromkeys(metrics)] or [f"- {TBD}"]

    lines += ["", "## 6. Business Constraints and Assumptions", "", "### Constraints", ""]
    lines += [f"- {item}" for item in draft.get("constraints") or []] or ["- None identified"]
    lines += ["", "### Assumptions", ""]
    lines += [f"- {item}" for item in draft.get("assumptions") or []] or ["- None identified"]
    lines += ["", "## 7. Summary", "", "These goals summarize the business outcomes for the approved initiative.", ""]
    return "\n".join(lines)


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
    first_prompt="Describe the outcomes you want this initiative to achieve.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
