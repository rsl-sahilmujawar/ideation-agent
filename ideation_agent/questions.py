"""The generic question bank for the Problem Statement artifact.

Kept separate from the agent's system prompt so the questions can be changed
without touching agent behaviour. Order here is the order they are asked in.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class QuestionSpec:
    id: str
    question: str


QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("problem-overview", "What problem are you trying to solve?"),
    QuestionSpec("problem-context", "In what situation or circumstances does this problem occur?"),
    QuestionSpec("affected-users", "Who experiences this problem?"),
    QuestionSpec("user-pain-points", "What difficulties or challenges do users face because of this problem?"),
    QuestionSpec("frequency", "How frequently does this problem occur?"),
    QuestionSpec("business-impact", "How does this problem affect users, business operations, or organizational goals?"),
    QuestionSpec("existing-practices", "How is this problem currently handled or addressed?"),
    QuestionSpec("existing-limitations", "What limitations or challenges exist in the current approach?"),
    QuestionSpec("consequences", "What happens if this problem remains unresolved?"),
)

QUESTION_IDS: tuple[str, ...] = tuple(q.id for q in QUESTION_BANK)
QUESTIONS_BY_ID: dict[str, QuestionSpec] = {q.id: q for q in QUESTION_BANK}
