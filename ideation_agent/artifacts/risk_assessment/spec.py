"""Risk Assessment artifact: the business risks to the initiative, how likely and severe they are, and how to respond.

Business-level only. A risk's likelihood, impact and mitigation are shown only when the user gave them.
Anything the user did not give is [TBD]. Nothing is rated from memory.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...core import state as st
from ...core.spec import ArtifactSpec, QuestionSpec

TBD = "[TBD]"
RATINGS = {"high": "High", "medium": "Medium", "low": "Low"}

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("risk-known", "What risks to this initiative do you already know about?"),
    QuestionSpec("risk-likelihood", "How likely is each of those risks to happen: high, medium or low?"),
    QuestionSpec("risk-impact", "If a risk happened, how serious would the impact be: high, medium or low?"),
    QuestionSpec("risk-mitigation", "What have you done, or could you do, to reduce each risk?"),
    QuestionSpec("risk-owners", "Who should own or watch each risk?"),
    QuestionSpec("risk-dependencies", "What does the initiative depend on that you do not control, such as people, partners, regulation or the market?"),
    QuestionSpec("risk-tolerance", "How much risk is acceptable for this initiative, and what would make you stop or pause it?"),
)

SYSTEM_PROMPT = """\
You are a risk analyst documenting the business risks to an initiative.

Record only risks the user has described, or that follow directly from what the user said. Never invent risks,
ratings, owners, mitigations, figures or sources. Describe business risks, not technical design or implementation.

Ask one question at a time, and never ask again for an answer already given. If the user does not know an answer,
keep it unknown rather than guessing.
"""

REFINE_INSTRUCTIONS = (
    "Fill the draft:\n"
    "- risks: one entry per risk the answers describe. Give each an id (R-01, R-02, ...), a short description, "
    "the likelihood and impact ONLY if the answers state them (High, Medium or Low, otherwise leave the rating empty), "
    "the mitigation the answers describe, and the owner the answers name.\n"
    "- tolerance: the acceptable risk level and the stop or pause conditions, as the answers state them.\n"
    "- dependencies: external dependencies the answers name.\n"
    "Rules: use only the answers. Do not add risks, ratings, owners or mitigations the answers do not state. "
    "Questions marked as unknown must not appear as content."
)

APPROVAL_QUESTION = "Does this risk register describe the risks, and how you plan to respond to them, accurately?"


class Risk(BaseModel):
    id: str = Field(description="R-01, R-02, ...")
    description: str
    likelihood: str = Field(default="", description="High, Medium or Low, only if the answers state it.")
    impact: str = Field(default="", description="High, Medium or Low, only if the answers state it.")
    mitigation: str = Field(default="", description="The response the answers describe.")
    owner: str = Field(default="", description="The owner the answers name.")


class RiskRegisterDraft(BaseModel):
    risks: list[Risk] = Field(default_factory=list)
    tolerance: str = Field(default="", description="Acceptable risk level and stop or pause conditions.")
    dependencies: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering

def _flat(text: str | None) -> str:
    return " ".join((text or "").split())


def _answer(state: dict, qid: str) -> str | None:
    entry = st.question_entry(state, qid)
    if entry["status"] != st.ANSWERED or not entry["answer"]:
        return None
    text = _flat(entry["answer"])
    return None if text.lower().rstrip(".") in {"not yet known", "unknown", "not known", "none", "n/a", "not sure"} else text


def _rating(value: str, answered: str | None) -> str:
    """A rating is shown only when the user gave one. The model's rating is accepted only if it is High, Medium or Low."""
    if answered is None:
        return TBD
    return RATINGS.get(_flat(value).lower(), TBD)


def _cell(text: str | None) -> str:
    text = _flat(text)
    return text.replace("|", "\\|") if text else TBD


def render_body(state: dict) -> str:
    draft = state.get("draft")
    if not draft:
        raise ValueError("cannot render risk-assessment.md: no draft yet")

    likelihood_given = _answer(state, "risk-likelihood")
    impact_given = _answer(state, "risk-impact")
    mitigation_given = _answer(state, "risk-mitigation")
    owner_given = _answer(state, "risk-owners")

    rows = []
    for risk in draft.get("risks") or []:
        if not _flat(risk.get("description")):
            continue
        rows.append(
            "| {id} | {desc} | {lik} | {imp} | {mit} | {own} |".format(
                id=_cell(risk.get("id")) if _flat(risk.get("id")) else TBD,
                desc=_cell(risk.get("description")),
                lik=_rating(risk.get("likelihood", ""), likelihood_given),
                imp=_rating(risk.get("impact", ""), impact_given),
                mit=_cell(risk.get("mitigation")) if mitigation_given else TBD,
                own=_cell(risk.get("owner")) if owner_given else TBD,
            )
        )
    if not rows:
        rows = [f"| {TBD} | No risks were described by the user. | {TBD} | {TBD} | {TBD} | {TBD} |"]

    tolerance = _answer(state, "risk-tolerance")
    deps = [f"- {_cell(d)}" for d in draft.get("dependencies") or [] if _flat(d)] or [f"- {TBD} No dependencies were described."]

    body = [
        "## Risk Register",
        "",
        "| ID | Risk | Likelihood | Impact | Mitigation | Owner |",
        "|---|---|---|---|---|---|",
        *rows,
        "",
        "## Risk Tolerance",
        "",
        tolerance if tolerance else f"{TBD} The user did not state an acceptable risk level.",
        "",
        "## Dependencies",
        "",
        *deps,
        "",
    ]
    return "\n".join(body)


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
    draft_model=RiskRegisterDraft,
    first_prompt="Describe the initiative and the risks you already see in it.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
