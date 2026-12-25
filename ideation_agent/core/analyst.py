"""The port between the workflow and the language model: what may be asked, and the shape of each result.

The workflow depends on this module only. `core.agent` implements it with Strands and Ollama; tests supply a fake.
"""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

from .spec import State


class QuestionAnswer(BaseModel):
    question_id: str = Field(description="One of the question IDs given in the prompt.")
    answer: str = Field(description="The answer, in the user's meaning. Do not infer unsupported facts.")


class ExtractionResult(BaseModel):
    answers: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Only the questions the text clearly answers. Omit the rest.",
    )


class PrefillAnswer(BaseModel):
    question_id: str = Field(description="One of the question IDs given in the prompt.")
    answer: str = Field(description="The answer, stated only as far as the background supports it.")
    quote: str = Field(description="The exact words from the background that support the answer, copied verbatim.")


class PrefillResult(BaseModel):
    answers: list[PrefillAnswer] = Field(
        default_factory=list,
        description="Only questions the background answers directly. Omit the rest. Empty if none.",
    )


class ResponseInterpretation(BaseModel):
    status: Literal["answered", "unknown", "ambiguous"] = Field(
        description="answered: the reply sufficiently answers the current question. "
        "unknown: the user says they do not know. ambiguous: the reply is unclear or incomplete."
    )
    answer: str | None = Field(default=None, description="The answer to the current question, if answered.")
    clarification: str | None = Field(default=None, description="One short clarification question, if ambiguous.")
    corrections: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Changes the user made to OTHER, previously answered questions.",
    )


class Decision(BaseModel):
    decision: Literal["approve", "improve", "reject"] = Field(
        description="approve: the user accepts the draft. improve: the user asks for changes. "
        "reject: the user says the draft is wrong without saying what to change."
    )


class ImprovementInterpretation(BaseModel):
    status: Literal["clear", "ambiguous", "no_details"] = Field(
        description="clear: the changes map to question IDs. ambiguous: unclear what to change. "
        "no_details: the user rejected the draft but gave no details."
    )
    updates: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Replacement answers for affected existing question IDs only.",
    )
    clarification: str | None = Field(default=None, description="One clarification question, if ambiguous.")


class ArtifactAnalyst(Protocol):
    """What the workflow needs from the language model. Tests supply a fake."""

    def extract_context(self, description: str, questions: list[State], background: str | None) -> ExtractionResult: ...

    def prefill(self, questions: list[State], background: str) -> PrefillResult: ...

    def interpret_response(
        self, question: State, user_text: str, questions: list[State], background: str | None
    ) -> ResponseInterpretation: ...

    def refine(self, questions: list[State], background: str | None) -> BaseModel: ...

    def decide(self, preview: str, user_text: str) -> Decision: ...

    def interpret_improvement(
        self, questions: list[State], preview: str, user_text: str, background: str | None
    ) -> ImprovementInterpretation: ...
