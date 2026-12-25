"""Problem Statement artifact: business-level problem, its users, context and impact.

Everything specific to this artifact lives in this file: the question bank, the agent's
prompts, the draft shape, and the rendering. The workflow engine is in `ideation_agent.core`.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...core import state as st
from ...core.spec import ArtifactSpec, QuestionSpec, State

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("problem-overview", "What problem are you trying to solve?"),
    QuestionSpec("problem-context", "In what situation or circumstances does this problem occur?"),
    QuestionSpec("affected-users", "Who experiences this problem?"),
    QuestionSpec("user-pain-points", "What difficulties or challenges do users face because of this problem?"),
    QuestionSpec("frequency", "How frequently does this problem occur?"),
    QuestionSpec(
        "business-impact", "How does this problem affect users, business operations, or organizational goals?"
    ),
    QuestionSpec("existing-practices", "How is this problem currently handled or addressed?"),
    QuestionSpec("existing-limitations", "What limitations or challenges exist in the current approach?"),
    QuestionSpec("consequences", "What happens if this problem remains unresolved?"),
)

QUESTION_IDS: tuple[str, ...] = tuple(q.id for q in QUESTION_BANK)

SYSTEM_PROMPT = """\
You are a Product Owner and Business Analyst responsible for understanding and documenting business problems.

Your responsibility is to gather information about the user's problem through structured questions, identify missing information, clarify ambiguities, and refine the problem statement.

You must focus exclusively on understanding the business problem.

Do not prematurely suggest solutions, technical implementations, architectures, or technologies. Never mention programming languages, frameworks, APIs, databases, infrastructure, or architectural decisions.

Ask one question at a time.

Use information already provided by the user. Never ask for information that has already been sufficiently answered.

Never fabricate information. If the user does not know an answer, explicitly preserve it as unknown rather than making assumptions.
"""

REFINE_INSTRUCTIONS = (
    "Write the consolidated problem statement as Markdown in the field `statement`.\n"
    "Cover: the core business problem, affected users, context, pain points, frequency and impact, "
    "existing practices and their limitations, and consequences if unresolved.\n"
    "Rules: business language only; no solutions, technologies or implementation details; no invented facts. "
    "Questions marked as unknown must not appear as content; list them once at the end under '## Open Items' "
    "as 'Not yet known: ...'. Use ATX headings only ('## Heading'), never underlines. No preamble, no closing remarks."
)

APPROVAL_QUESTION = (
    "Does this problem statement accurately represent the problem you want to address, "
    "or would you like to make any improvements?"
)


class ProblemDraft(BaseModel):
    statement: str = Field(description="The full problem statement in Markdown.")


def render_preview(state: State) -> str:
    return ((state.get("draft") or {}).get("statement") or "").strip()


def render_artifact(state: State) -> str:
    """Approved statement plus the collected business context. Nothing else."""
    detail = state.get("detail", "").strip()
    if not detail:
        raise ValueError("cannot render problem-statement.md: statement is empty")

    rows = []
    for q in state["questions"]:
        answer = "Unknown" if q["status"] == st.UNKNOWN else q["answer"]
        cells = [q["question"], answer or "Unknown"]
        rows.append("| " + " | ".join(" ".join(c.split()).replace("|", "\\|") for c in cells) + " |")

    return "\n".join(
        [
            "# Problem Statement",
            "",
            "Status: Approved",
            "",
            detail,
            "",
            "## Business Context",
            "",
            "| Question | Answer |",
            "|---|---|",
            *rows,
            "",
        ]
    )


SPEC = ArtifactSpec(
    name="problem-statement",
    title="Problem Statement",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=ProblemDraft,
    first_prompt="Describe the business problem you want to address.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
