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
    tools: tuple[Any, ...] = ()  # callable tools the agent may use in a research step before drafting; empty means none
    # Whether the research step can do anything useful right now, e.g. a search key is set. When False, the
    # draft is written without research instead of handing the model tools that can only fail.
    research_ready: Callable[[], bool] = lambda: True
    # Whether pending questions may be pre-filled from earlier approved artifacts, for the user to confirm.
    # Off for a stage whose rules forbid using that background as a source of facts.
    prefill_from_background: bool = True
    # Whether a draft may propose design choices the user left open. The renderer must label them as proposals.
    # Off for the ideation stages, which describe the problem and never the solution.
    may_propose_design: bool = False

    @property
    def filename(self) -> str:
        return f"{self.name}.md"

    @property
    def question_ids(self) -> tuple[str, ...]:
        return tuple(q.id for q in self.questions)
