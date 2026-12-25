"""Risk Assessment artifact: what could stop or delay the initiative, how likely and how serious it is,
and who watches it.

Only risks the user names, or clearly implies, are recorded. Likelihood and impact are taken from the
user's answers; when they are not stated they are rated Unknown, and no rating is invented. The overall
rating is computed from likelihood and impact, not written by the model.

Inputs: the pipeline gives this stage every approved earlier artifact as read-only background, so it
runs after Feasibility Study and can use the risks and constraints found there.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ...core import state as st
from ...core.spec import ArtifactSpec, QuestionSpec

LEVEL = Literal["High", "Medium", "Low", "Unknown"]
CATEGORY = Literal[
    "Business", "Market", "Technical", "Operational", "Financial", "Legal and Regulatory", "Schedule", "Other"
]

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("risk-threats", "What could stop, delay or weaken this initiative? List each risk you are aware of."),
    QuestionSpec(
        "risk-likelihood", "How likely is each risk to happen: high, medium or low? Say unknown if you do not know."
    ),
    QuestionSpec(
        "risk-impact", "If each risk happened, how serious would the effect be on the business, users or the schedule?"
    ),
    QuestionSpec("risk-mitigation", "What is already being done, or could be done, to reduce each risk?"),
    QuestionSpec("risk-owner", "Who should monitor and act on each risk?"),
    QuestionSpec("risk-triggers", "What early warning signs would show that a risk is starting to happen?"),
    QuestionSpec(
        "risk-assumptions", "Which assumptions, if they turned out to be wrong, would create the biggest risks?"
    ),
)

SYSTEM_PROMPT = """\
You are a risk manager in the AIDLC Inception phase, preparing a risk assessment for a proposed initiative.

Identify the risks the user describes, and group them by category. For each risk, record what the user
says about likelihood, impact, mitigation, owner and early warning signs. Use the approved earlier
artifacts as read-only context, and only to recognise risks the user has already mentioned or confirmed.

Do not invent risks, probabilities, costs, owners or mitigations. Do not propose technologies or
architectures. Mark anything the user did not state as Unknown or TBD. Ask one focused question at a
time, and never ask again for an answer already given.
"""

REFINE_INSTRUCTIONS = (
    "Fill every RiskAssessmentDraft field using only the answers and the earlier approved context.\n"
    "- summary: one or two sentences on the overall risk picture the answers describe.\n"
    "- risks: one entry per risk the answers name or clearly imply. Give each a short description, its "
    "category, and its likelihood and impact as High, Medium, Low or Unknown. Copy mitigation, owner and "
    "trigger from the answers, or leave them empty. Do not add a risk the answers do not mention.\n"
    "- assumptions: assumptions the answers state that the risks depend on. Do not add new ones.\n"
    "- open_items: information the answers did not provide that is needed to rate or manage the risks.\n"
    "Rules: copy any numbers exactly; do not add figures. Use Unknown when likelihood or impact was not stated."
)

APPROVAL_QUESTION = "Do these risks accurately describe what could go wrong with this initiative?"


class RiskItem(BaseModel):
    description: str = Field(description="The risk, in one sentence.")
    category: CATEGORY = "Other"
    likelihood: LEVEL = "Unknown"
    impact: LEVEL = "Unknown"
    mitigation: str = ""
    owner: str = ""
    trigger: str = ""


class RiskAssessmentDraft(BaseModel):
    summary: str = ""
    risks: list[RiskItem] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering

_SCORE = {"High": 3, "Medium": 2, "Low": 1}


def rating(likelihood: str | None, impact: str | None) -> str:
    """Overall rating from likelihood and impact. Unknown on either side means the risk is unrated."""
    if likelihood not in _SCORE or impact not in _SCORE:
        return "Unrated"
    score = _SCORE[likelihood] * _SCORE[impact]
    if score >= 6:
        return "High"
    if score >= 3:
        return "Medium"
    return "Low"


def _flat(text: object) -> str:
    return " ".join(str(text or "").split())


def _cell(text: object) -> str:
    return _flat(text).replace("|", "\\|") or "TBD"


def _bullets(values: list[str], empty: str) -> list[str]:
    lines = [f"- {_flat(v)}" for v in values if _flat(v)]
    return lines or [f"- {empty}"]


def render_body(state: dict) -> str:
    draft = state.get("draft")
    if not draft or not draft.get("risks"):
        raise ValueError("cannot render risk-assessment.md: no risks identified")
    risks = draft["risks"]

    body = [
        "## Summary",
        "",
        _flat(draft.get("summary")) or "TBD. The user did not describe the overall risk picture.",
        "",
        "## Risk Register",
        "",
        "| ID | Category | Risk | Likelihood | Impact | Rating |",
        "|---|---|---|---|---|---|",
    ]
    for n, risk in enumerate(risks, start=1):
        body.append(
            f"| R{n:02d} | {_cell(risk.get('category'))} | {_cell(risk.get('description'))} | "
            f"{_cell(risk.get('likelihood'))} | {_cell(risk.get('impact'))} | "
            f"{rating(risk.get('likelihood'), risk.get('impact'))} |"
        )

    body += ["", "## Risk Details", ""]
    for n, risk in enumerate(risks, start=1):
        body += [
            f"### R{n:02d}: {_flat(risk.get('description')) or 'TBD'}",
            "",
            f"- **Mitigation:** {_flat(risk.get('mitigation')) or 'TBD'}",
            f"- **Owner:** {_flat(risk.get('owner')) or 'TBD'}",
            f"- **Early warning signs:** {_flat(risk.get('trigger')) or 'TBD'}",
            "",
        ]

    body += ["## Assumptions the Risks Depend On", "", *_bullets(draft.get("assumptions") or [], "None identified"), ""]
    body += ["## Open Items", "", *_bullets(draft.get("open_items") or [], "None identified"), ""]
    return "\n".join(body) + "\n"


def render_preview(state: dict) -> str:
    return render_body(state).strip()


def render_artifact(state: dict) -> str:
    return "\n".join(["# Risk Assessment", "", "Status: Approved", "", render_body(state)])


SPEC = ArtifactSpec(
    name="risk-assessment",
    title="Risk Assessment",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=RiskAssessmentDraft,
    first_prompt="Describe what could go wrong with this initiative, or what you are most worried about.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
