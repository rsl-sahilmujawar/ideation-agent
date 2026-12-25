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
    tools: tuple = ()  # callable tools the agent may use in a research step before drafting; empty means none
    # Whether the research step can do anything useful right now, e.g. a search key is set. When False, the
    # draft is written without research instead of handing the model tools that can only fail.
    research_ready: Callable[[], bool] = lambda: True
    # Whether pending questions may be pre-filled from earlier approved artifacts, for the user to confirm.
    # Off for a stage whose rules forbid using that background as a source of facts.
    prefill_from_background: bool = True

    @property
    def filename(self) -> str:
        return f"{self.name}.md"

    def make_analyst(
        self, model_id: str | None = None, host: str | None = None, status=None, num_ctx: int | None = None
    ):
        """The language-model agent for this artifact. Imported lazily so the spec stays light to import.
        `status`, if given, is called with a short label (e.g. "Drafting the Problem Statement") before each model call."""
        from .agent import DEFAULT_HOST, DEFAULT_MODEL, DEFAULT_NUM_CTX, StrandsArtifactAgent

        return StrandsArtifactAgent(
            self,
            model_id=model_id or DEFAULT_MODEL,
            host=host or DEFAULT_HOST,
            status=status,
            num_ctx=num_ctx or DEFAULT_NUM_CTX,
        )

    def open(self, project_dir, analyst, background: str | None = None, digest: str | None = None):
        """A workflow for this artifact in one project. Same interface as every other stage."""
        from .workflow import ArtifactWorkflow

        return ArtifactWorkflow(self, analyst, project_dir, background=background, digest=digest)

    @property
    def question_ids(self) -> tuple[str, ...]:
        return tuple(q.id for q in self.questions)
