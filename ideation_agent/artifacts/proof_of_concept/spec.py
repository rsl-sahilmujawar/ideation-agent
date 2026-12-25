"""Proof of Concept artifact: focused experiments that validate critical uncertainties."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ...core.spec import ArtifactSpec, QuestionSpec, State

AssumptionStatus = Literal[
    "Proposed",
    "Requires Validation",
    "Validated",
    "Rejected",
    "TBD",
]

ExperimentStatus = Literal[
    "Proposed",
    "Approved",
    "Planned",
    "In Progress",
    "Completed",
    "Passed",
    "Failed",
    "Blocked",
    "Inconclusive",
]

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("poc-objective", "What must this Proof of Concept demonstrate or decide?"),
    QuestionSpec("technical-validation", "Which technical assumption or component has the highest uncertainty?"),
    QuestionSpec("functional-validation", "Which core user workflow or product functionality must be demonstrated?"),
    QuestionSpec(
        "business-assumptions",
        "Which business assumptions could a focused PoC validate, and which require separate market or customer research?",
    ),
    QuestionSpec(
        "integration-validation",
        "Which integrations, APIs, third-party services, or existing systems are critical to validate?",
    ),
    QuestionSpec(
        "performance-validation",
        "Are response time, throughput, concurrency, capacity, or resource limits critical enough to test?",
    ),
    QuestionSpec("experiment-priority", "Which uncertainties should be tested first, and why?"),
    QuestionSpec("poc-scope", "Which components and experiments are in scope for the smallest useful PoC?"),
    QuestionSpec("poc-out-of-scope", "What production features or work are intentionally out of scope?"),
    QuestionSpec("success-criteria", "What observable evidence would prove each critical assumption is valid?"),
    QuestionSpec("failure-criteria", "What outcome would show that an assumption or experiment is invalid?"),
    QuestionSpec("required-resources", "What people, infrastructure, tools, data, access, or budget are required?"),
    QuestionSpec("estimated-effort", "What effort or time window is expected for the PoC?"),
    QuestionSpec("dependencies", "What dependencies, approvals, integrations, or prerequisites could block the PoC?"),
    QuestionSpec(
        "execution-status", "Which experiments have actually been executed, and what were their observed results?"
    ),
    QuestionSpec(
        "open-questions", "What remains unknown or requires separate validation before the next development decision?"
    ),
)

SYSTEM_PROMPT = """\
You are a Senior AI Engineer, Solution Architect, and Business Analyst designing a
focused Proof of Concept for an AIDLC Inception phase.

Identify the smallest set of experiments that can eliminate significant technical,
functional, integration, performance, or business uncertainty before further development.

Use only project context and user answers. Do not invent assumptions, experiments,
technology decisions, test results, benchmark values, evidence, or dates.

Clearly distinguish:
- proposed experiments from planned or approved experiments
- planned experiments from executed experiments
- expected outcomes from observed results
- evidence from assumptions

Mark missing values as TBD or Pending. Do not mark an experiment Passed unless actual
execution evidence is supplied. Do not convert a successful plan into a successful test.

Background context is read-only. It provides project context but may contain
unvalidated assumptions and must not be presented as PoC evidence.
"""

REFINE_INSTRUCTIONS = (
    "Fill the ProofOfConceptDraft fields using only the collected answers and approved earlier context.\n"
    "Create the smallest practical set of experiments. Identify assumptions with a stable assumption ID, "
    "business or technical impact, validation priority, and current status.\n"
    "For each experiment, include experiment ID, name, objective, related assumption, description, "
    "validation approach, expected outcome, success criteria, failure criteria, required resources, "
    "dependencies, estimated effort, and execution status.\n"
    "Execution status must be Proposed until actual execution is documented. Observed results, evidence, "
    "deviations, issues, and final conclusions must use the user's supplied evidence only.\n"
    "Define explicit in-scope and out-of-scope items. Do not treat every product feature as PoC scope.\n"
    "Overall recommendation may be Proceed, Proceed after addressing gaps, Conduct additional experiments, "
    "Reconsider, or Insufficient evidence. Use the evidence level conservatively."
)

APPROVAL_QUESTION = "Does this Proof of Concept plan accurately cover the uncertainties that should be validated?"


class PoCAssumption(BaseModel):
    assumption_id: str = Field(description="Stable ID such as assumption-1.")
    description: str
    related_business_goal: str = "TBD"
    related_product_capability: str = "TBD"
    business_or_technical_impact: str = "TBD"
    validation_priority: Literal["Critical", "High", "Medium", "Low", "TBD"] = "TBD"
    status: AssumptionStatus = "Requires Validation"


class PoCExperiment(BaseModel):
    experiment_id: str = Field(description="Stable ID such as experiment-1.")
    name: str
    objective: str = "TBD"
    related_assumption: str = "TBD"
    description: str = "TBD"
    validation_approach: str = "TBD"
    expected_outcome: str = "TBD"
    success_criteria: list[str] = Field(default_factory=list)
    failure_criteria: list[str] = Field(default_factory=list)
    required_resources: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    estimated_effort: str = "TBD"
    execution_status: ExperimentStatus = "Proposed"
    observed_results: str = "Pending"
    evidence: list[str] = Field(default_factory=list)
    deviations: str = "Pending"
    issues: list[str] = Field(default_factory=list)
    final_conclusion: str = "Pending"


class ProofOfConceptDraft(BaseModel):
    executive_summary: str = ""
    poc_objectives: list[str] = Field(default_factory=list)
    assumptions: list[PoCAssumption] = Field(default_factory=list)
    in_scope: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    experiments: list[PoCExperiment] = Field(default_factory=list)
    technical_approach: list[str] = Field(default_factory=list)
    resource_requirements: list[str] = Field(default_factory=list)
    validation_criteria: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    overall_recommendation: Literal[
        "Proceed",
        "Proceed after addressing gaps",
        "Conduct additional experiments",
        "Reconsider",
        "Insufficient evidence",
    ] = "Insufficient evidence"
    overall_summary: str = ""
    conclusion: str = ""


def _lines(items: list[str] | None, fallback: str = "TBD") -> list[str]:
    values = [item for item in (items or []) if item and item.strip()]
    return [f"- {item}" for item in values] if values else [f"- {fallback}"]


def render_preview(state: State) -> str:
    draft = state.get("draft") or {}
    return (
        draft.get("executive_summary") or "TBD. The PoC objectives and experiments are awaiting sufficient evidence."
    ).strip()


def render_artifact(state: State) -> str:
    draft = state.get("draft")
    if not draft:
        raise ValueError("cannot render proof-of-concept.md: no draft yet")

    lines = [
        "# Proof of Concept",
        "",
        "Status: Approved",
        "",
        "## 1. Executive Summary",
        "",
        draft.get("executive_summary") or "TBD",
        "",
        "## 2. Project Context",
        "",
        "- The approved project artifacts are used as read-only background.",
        "- The PoC does not infer experiment results from prior documents.",
        "",
        "## 3. PoC Objectives",
        "",
        *_lines(draft.get("poc_objectives")),
        "",
        "## 4. Key Assumptions and Hypotheses",
        "",
    ]

    assumptions = draft.get("assumptions") or []
    if assumptions:
        for assumption in assumptions:
            lines.extend(
                [
                    f"### {assumption.get('assumption_id', 'TBD')}",
                    "",
                    f"- **Description:** {assumption.get('description') or 'TBD'}",
                    f"- **Related business goal:** {assumption.get('related_business_goal') or 'TBD'}",
                    f"- **Related product capability:** {assumption.get('related_product_capability') or 'TBD'}",
                    f"- **Business or technical impact:** {assumption.get('business_or_technical_impact') or 'TBD'}",
                    f"- **Validation priority:** {assumption.get('validation_priority') or 'TBD'}",
                    f"- **Current status:** {assumption.get('status') or 'TBD'}",
                    "",
                ]
            )
    else:
        lines.extend(["- No assumptions identified.", ""])

    lines.extend(
        [
            "## 5. PoC Scope",
            "",
            "### In Scope",
            "",
            *_lines(draft.get("in_scope")),
            "",
            "### Out of Scope",
            "",
            *_lines(draft.get("out_of_scope")),
            "",
            "## 6. Proposed Experiments",
            "",
        ]
    )

    experiments = draft.get("experiments") or []
    if experiments:
        for experiment in experiments:
            lines.extend(
                [
                    f"### {experiment.get('experiment_id', 'TBD')}: {experiment.get('name') or 'TBD'}",
                    "",
                    f"- **Objective:** {experiment.get('objective') or 'TBD'}",
                    f"- **Related assumption:** {experiment.get('related_assumption') or 'TBD'}",
                    f"- **Description:** {experiment.get('description') or 'TBD'}",
                    f"- **Validation approach:** {experiment.get('validation_approach') or 'TBD'}",
                    f"- **Expected outcome:** {experiment.get('expected_outcome') or 'TBD'}",
                    f"- **Success criteria:** {', '.join(experiment.get('success_criteria') or []) or 'TBD'}",
                    f"- **Failure criteria:** {', '.join(experiment.get('failure_criteria') or []) or 'TBD'}",
                    f"- **Required resources:** {', '.join(experiment.get('required_resources') or []) or 'TBD'}",
                    f"- **Dependencies:** {', '.join(experiment.get('dependencies') or []) or 'TBD'}",
                    f"- **Estimated effort:** {experiment.get('estimated_effort') or 'TBD'}",
                    f"- **Execution status:** {experiment.get('execution_status') or 'Proposed'}",
                    "",
                ]
            )
    else:
        lines.extend(["- No focused experiments identified.", ""])

    lines.extend(
        [
            "## 7. Technical Approach",
            "",
            *_lines(draft.get("technical_approach")),
            "",
            "## 8. Resource Requirements",
            "",
            *_lines(draft.get("resource_requirements")),
            "",
            "## 9. Validation Criteria",
            "",
            *_lines(draft.get("validation_criteria")),
            "",
            "## 10. Execution Results",
            "",
        ]
    )

    if experiments:
        for experiment in experiments:
            lines.extend(
                [
                    f"### {experiment.get('experiment_id', 'TBD')}: {experiment.get('name') or 'TBD'}",
                    "",
                    f"- **Execution status:** {experiment.get('execution_status') or 'Proposed'}",
                    f"- **Observed results:** {experiment.get('observed_results') or 'Pending'}",
                    f"- **Evidence:** {', '.join(experiment.get('evidence') or []) or 'Pending'}",
                    f"- **Deviations:** {experiment.get('deviations') or 'Pending'}",
                    f"- **Issues:** {', '.join(experiment.get('issues') or []) or 'Pending'}",
                    f"- **Final conclusion:** {experiment.get('final_conclusion') or 'Pending'}",
                    "",
                ]
            )
    else:
        lines.extend(["- No experiment results. Execution status is Pending.", ""])

    lines.extend(
        [
            "## 11. Risks and Dependencies",
            "",
            "### Risks",
            "",
            *_lines(draft.get("risks")),
            "",
            "### Dependencies",
            "",
            *_lines(draft.get("dependencies")),
            "",
            "## 12. Open Questions and Information Gaps",
            "",
            *_lines(draft.get("open_questions")),
            "",
            "## 13. Overall PoC Assessment",
            "",
            f"- **Recommendation:** {draft.get('overall_recommendation') or 'Insufficient evidence'}",
            f"- **Summary:** {draft.get('overall_summary') or 'TBD'}",
            "",
            "## 14. Conclusion",
            "",
            draft.get("conclusion") or "TBD",
            "",
        ]
    )
    return "\n".join(lines)


SPEC = ArtifactSpec(
    name="proof-of-concept",
    title="Proof of Concept",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=ProofOfConceptDraft,
    first_prompt=(
        "What is the proposed solution or initiative, and what is the most important "
        "uncertainty that must be validated before further development?"
    ),
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
