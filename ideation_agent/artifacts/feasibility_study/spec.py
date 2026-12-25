"""Feasibility Study artifact for the AIDLC Inception pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ...core import state as st
from ...core.spec import ArtifactSpec, QuestionSpec

ASSESSMENT = Literal[
    "Feasible",
    "Feasible with Conditions",
    "Not Feasible",
    "Insufficient Information",
]
RECOMMENDATION = Literal[
    "Proceed",
    "Proceed with Conditions",
    "Reconsider",
    "Insufficient Information",
]

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec(
        "technical-integration",
        "Are there existing systems or services that the proposed solution must integrate with?",
    ),
    QuestionSpec(
        "technical-capabilities",
        "What technology constraints, performance, security, data, scalability, or expertise requirements are known?",
    ),
    QuestionSpec(
        "operational-processes",
        "What existing business processes, workflow changes, training, or user adoption activities would the solution require?",
    ),
    QuestionSpec(
        "operational-resources",
        "Who would operate and maintain the solution, and what operational resources or team capabilities are available?",
    ),
    QuestionSpec(
        "financial-budget",
        "What development, infrastructure, licensing, maintenance, and operating budget constraints are known?",
    ),
    QuestionSpec(
        "financial-benefits",
        "What financial benefits, cost savings, revenue opportunities, or expected return are documented?",
    ),
    QuestionSpec(
        "legal-regulatory",
        "What laws, regulations, industry requirements, third-party agreements, or compliance reviews apply?",
    ),
    QuestionSpec(
        "legal-data",
        "Does the solution process personal or sensitive data, and are there storage or retention restrictions?",
    ),
    QuestionSpec(
        "schedule-timeline",
        "What target delivery date, fixed deadline, or critical milestone applies to the initiative?",
    ),
    QuestionSpec(
        "schedule-dependencies",
        "What external dependencies, resource constraints, testing, or deployment requirements could affect delivery?",
    ),
    QuestionSpec(
        "market-demand",
        "What evidence supports market demand, target customer adoption, and competitive differentiation?",
    ),
    QuestionSpec(
        "market-alignment",
        "How does the proposed solution align with the approved business goals and identified market opportunities or risks?",
    ),
)

SYSTEM_PROMPT = """\
You are a Senior Solution Architect and Business Analyst conducting a Feasibility Study.

Evaluate technical, operational, financial, legal and regulatory, schedule, and market
and business feasibility. Use only the answers and approved earlier artifact context.

Do not invent technologies, costs, legal conclusions, timelines, market statistics,
resources, or capabilities. Mark unavailable values as TBD or Unknown.
Do not provide unsupported legal conclusions. Distinguish confirmed findings from assumptions.
Ask one focused question at a time and avoid repeating answered information.

Background context is read-only context from earlier approved artifacts. Do not treat it
as evidence for details that the user has not confirmed.
"""

REFINE_INSTRUCTIONS = (
    "Fill every FeasibilityDraft field using only the collected answers and earlier approved context.\n"
    "For each feasibility dimension, provide an assessment, summary, requirements, risks, dependencies, "
    "constraints, missing information, and recommended actions.\n"
    "Use 'Insufficient Information' when evidence is not sufficient; do not infer infeasibility from unknown answers.\n"
    "Use TBD or Unknown for unavailable values. Do not create financial estimates, legal conclusions, "
    "technology selections, schedules, or market statistics that the user did not provide.\n"
    "Set the overall recommendation only from the dimension assessments."
)

APPROVAL_QUESTION = "Do these feasibility findings accurately represent the proposed initiative?"


class DimensionFinding(BaseModel):
    assessment: ASSESSMENT = "Insufficient Information"
    summary: str = ""
    requirements: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)


class FeasibilityDraft(BaseModel):
    executive_summary: str = ""
    technical: DimensionFinding = Field(default_factory=DimensionFinding)
    operational: DimensionFinding = Field(default_factory=DimensionFinding)
    financial: DimensionFinding = Field(default_factory=DimensionFinding)
    legal: DimensionFinding = Field(default_factory=DimensionFinding)
    schedule: DimensionFinding = Field(default_factory=DimensionFinding)
    market: DimensionFinding = Field(default_factory=DimensionFinding)
    overall_recommendation: RECOMMENDATION = "Insufficient Information"
    overall_summary: str = ""
    critical_blockers: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)


def _answer(state: dict, qid: str) -> str | None:
    entry = st.question_entry(state, qid)
    if entry["status"] != st.ANSWERED:
        return None
    text = " ".join((entry["answer"] or "").split())
    if text.lower() in ("unknown", "not known", "not sure", "i don't know", "i do not know", "tbd", "n/a"):
        return None
    return text or None


def _list(items: list[str] | None) -> str:
    values = [item for item in (items or []) if item and item.strip()]
    return ", ".join(values) if values else "TBD"


def _dimension_section(title: str, finding: dict) -> list[str]:
    return [
        f"## {title}",
        "",
        f"- **Assessment:** {finding.get('assessment', 'Insufficient Information')}",
        f"- **Summary:** {finding.get('summary') or 'TBD'}",
        f"- **Requirements:** {_list(finding.get('requirements'))}",
        f"- **Risks:** {_list(finding.get('risks'))}",
        f"- **Dependencies:** {_list(finding.get('dependencies'))}",
        f"- **Constraints:** {_list(finding.get('constraints'))}",
        f"- **Missing information:** {_list(finding.get('missing_information'))}",
        f"- **Recommended actions:** {_list(finding.get('recommended_actions'))}",
        "",
    ]


def render_preview(state: dict) -> str:
    draft = state.get("draft") or {}
    return (
        draft.get("executive_summary") or "TBD. The feasibility assessment is awaiting sufficient evidence."
    ).strip()


def render_artifact(state: dict) -> str:
    draft = state.get("draft")
    if not draft:
        raise ValueError("cannot render feasibility-study.md: no draft yet")

    technical = draft.get("technical") or {}
    operational = draft.get("operational") or {}
    financial = draft.get("financial") or {}
    legal = draft.get("legal") or {}
    schedule = draft.get("schedule") or {}
    market = draft.get("market") or {}

    risk_lines: list[str] = []
    dependency_lines: list[str] = []
    constraint_lines: list[str] = []
    open_lines: list[str] = []
    for finding in (technical, operational, financial, legal, schedule, market):
        risk_lines.extend(finding.get("risks") or [])
        dependency_lines.extend(finding.get("dependencies") or [])
        constraint_lines.extend(finding.get("constraints") or [])
        open_lines.extend(finding.get("missing_information") or [])

    lines = [
        "# Feasibility Study",
        "",
        "Status: Approved",
        "",
        "## 1. Executive Summary",
        "",
        draft.get("executive_summary") or "TBD",
        "",
        "## 2. Project Context",
        "",
        "- **Problem Statement:** The approved problem statement is used as read-only background.",
        "- **Market Research:** The approved market research is used as read-only background.",
        "- **Business Goals:** The approved business goals are used as read-only background.",
        "- **Product Vision:** The approved product vision is used as read-only background.",
        "- Feasibility analysis must not infer missing predecessor documents or invent their findings.",
        "",
    ]
    lines.extend(_dimension_section("3. Technical Feasibility", technical))
    lines.extend(_dimension_section("4. Operational Feasibility", operational))
    lines.extend(_dimension_section("5. Financial Feasibility", financial))
    lines.extend(_dimension_section("6. Legal and Regulatory Feasibility", legal))
    lines.extend(_dimension_section("7. Schedule Feasibility", schedule))
    lines.extend(_dimension_section("8. Market and Business Feasibility", market))

    lines.extend(
        [
            "## 9. Risk Assessment",
            "",
            *[f"- {risk}" for risk in dict.fromkeys(risk_lines)],
            "## 10. Dependencies and Constraints",
            "",
            "### Dependencies",
            "",
            *[f"- {item}" for item in dict.fromkeys(dependency_lines)],
            "",
            "### Constraints",
            "",
            *[f"- {item}" for item in dict.fromkeys(constraint_lines)],
            "",
            "## 11. Overall Feasibility Assessment",
            "",
            f"- **Recommendation:** {draft.get('overall_recommendation', 'Insufficient Information')}",
            f"- **Justification:** {draft.get('overall_summary') or 'TBD'}",
            f"- **Critical blockers:** {_list(draft.get('critical_blockers'))}",
            f"- **Conditions:** {_list(draft.get('conditions'))}",
            "",
            "## 12. Open Questions and Information Gaps",
            "",
            *[f"- {item}" for item in dict.fromkeys(open_lines)],
            "",
            "## 13. Conclusion",
            "",
            draft.get("overall_summary") or "TBD",
            "",
        ]
    )
    if not risk_lines:
        lines.insert(lines.index("## 10. Dependencies and Constraints"), "- TBD")
    if not dependency_lines:
        pass
    if not open_lines:
        lines = [line for line in lines]
        marker = "## 12. Open Questions and Information Gaps"
        idx = lines.index(marker)
        lines.insert(idx + 2, "- None identified")
    return "\n".join(lines)


SPEC = ArtifactSpec(
    name="feasibility-study",
    title="Feasibility Study",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=FeasibilityDraft,
    first_prompt=(
        "Describe the proposed solution and the context to assess, such as target users, "
        "expected capabilities, and any known constraints."
    ),
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
