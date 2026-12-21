"""What defines one artifact. Everything artifact-specific lives in an ArtifactSpec;
the shared engine in `core` runs any spec the same way.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

State = dict[str, Any]


@dataclass(frozen=True)
class QuestionSpec:
    id: str
    question: str


@dataclass(frozen=True)
class ArtifactSpec:
    name: str  # stable slug, also the state file name and the artifact file stem, e.g. "problem-statement"
    title: str  # heading shown to the user, e.g. "Problem Statement"
    questions: tuple[QuestionSpec, ...]
    system_prompt: str
    refine_instructions: str  # rules for drafting the artifact body from the answers
    draft_model: type[BaseModel]  # structured shape the agent returns when drafting
    first_prompt: str
    approval_question: str
    render_preview: Callable[[State], str]  # text shown for approval, from state["draft"]
    render_artifact: Callable[[State], str]  # final Markdown, written on approval

    @property
    def filename(self) -> str:
        return f"{self.name}.md"

    @property
    def question_ids(self) -> tuple[str, ...]:
        return tuple(q.id for q in self.questions)
