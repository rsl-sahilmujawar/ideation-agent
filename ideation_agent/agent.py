"""The Problem Statement Agent: one Strands agent on a local Ollama model.

The agent does language work only: extracting answers, interpreting replies,
drafting the statement, and reading approval or improvement text. It never
decides workflow transitions and never writes to state directly; the workflow
validates everything it returns.
"""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

from .prompts import PROBLEM_STATEMENT_SYSTEM_PROMPT

DEFAULT_MODEL = "llama3.1:latest"
DEFAULT_HOST = "http://localhost:11434"


class QuestionAnswer(BaseModel):
    question_id: str = Field(description="One of the question IDs given in the prompt.")
    answer: str = Field(description="The answer, in the user's meaning. Do not infer unsupported facts.")


class ExtractionResult(BaseModel):
    answers: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Only the questions the text clearly answers. Omit the rest.",
    )


class ResponseInterpretation(BaseModel):
    status: Literal["answered", "unknown", "ambiguous"] = Field(
        description="answered: the reply sufficiently answers the current question. "
        "unknown: the user says they do not know. ambiguous: the reply is unclear or incomplete."
    )
    answer: str | None = Field(default=None, description="The answer to the current question, if answered.")
    clarification: str | None = Field(
        default=None, description="One short clarification question, if ambiguous."
    )
    corrections: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Changes the user made to OTHER, previously answered questions.",
    )


class Decision(BaseModel):
    decision: Literal["approve", "improve", "reject"] = Field(
        description="approve: the user accepts the statement. improve: the user asks for changes. "
        "reject: the user says the statement is wrong without saying what to change."
    )


class ImprovementInterpretation(BaseModel):
    status: Literal["clear", "ambiguous", "no_details"] = Field(
        description="clear: the changes map to question IDs. ambiguous: unclear what to change. "
        "no_details: the user rejected the statement but gave no details."
    )
    updates: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Replacement answers for affected existing question IDs only.",
    )
    clarification: str | None = Field(default=None, description="One clarification question, if ambiguous.")


class ProblemStatementAnalyst(Protocol):
    """What the workflow needs from the language model. Tests supply a fake."""

    def extract_context(self, description: str, questions: list[dict]) -> ExtractionResult: ...

    def interpret_response(self, question: dict, user_text: str, questions: list[dict]) -> ResponseInterpretation: ...

    def refine(self, questions: list[dict]) -> str: ...

    def decide(self, statement: str, user_text: str) -> Decision: ...

    def interpret_improvement(
        self, questions: list[dict], statement: str, user_text: str
    ) -> ImprovementInterpretation: ...


def _format_questions(questions: list[dict]) -> str:
    lines = []
    for q in questions:
        if q["status"] == "pending":
            value = "(not yet answered)"
        elif q["status"] == "unknown":
            value = "(user does not know)"
        else:
            value = q["answer"]
        lines.append(f'- id: {q["id"]}\n  question: {q["question"]}\n  current answer: {value}')
    return "\n".join(lines)


class StrandsProblemStatementAgent:
    """Strands Agent backed by Ollama. A fresh Agent is used per call so no history leaks between calls."""

    def __init__(self, model_id: str = DEFAULT_MODEL, host: str = DEFAULT_HOST):
        from strands.models.ollama import OllamaModel

        self._model = OllamaModel(host=host, model_id=model_id, temperature=0.2)

    def _agent(self):
        from strands import Agent

        return Agent(model=self._model, system_prompt=PROBLEM_STATEMENT_SYSTEM_PROMPT, callback_handler=None)

    def _structured(self, output_model: type[BaseModel], prompt: str) -> BaseModel:
        # Agent.structured_output is deprecated in Strands, but the replacement
        # (structured_output_model on the call) failed to produce output with the
        # local Ollama model in testing, so this path is kept until that is resolved.
        return self._agent().structured_output(output_model, prompt)

    def extract_context(self, description: str, questions: list[dict]) -> ExtractionResult:
        prompt = (
            "Map the user's initial problem description onto the question IDs below. "
            "Include only questions the description clearly answers. Preserve the user's meaning.\n\n"
            f"Questions:\n{_format_questions(questions)}\n\n"
            f"User description:\n{description}"
        )
        return self._structured(ExtractionResult, prompt)

    def interpret_response(self, question: dict, user_text: str, questions: list[dict]) -> ResponseInterpretation:
        prompt = (
            f'You asked the user: "{question["question"]}" (id: {question["id"]}).\n'
            "Decide whether the reply answers it sufficiently. If it does not, mark it ambiguous and write one "
            "clarification question. If the user says they do not know, mark it unknown. "
            "If the reply also corrects an earlier answer, list that under corrections using its question ID.\n\n"
            f"Known answers:\n{_format_questions(questions)}\n\n"
            f"User reply:\n{user_text}"
        )
        return self._structured(ResponseInterpretation, prompt)

    def refine(self, questions: list[dict]) -> str:
        prompt = (
            "Write the consolidated problem statement in Markdown, using only the answers below as facts.\n"
            "Cover: the core business problem, affected users, context, pain points, frequency and impact, "
            "existing practices and their limitations, and consequences if unresolved.\n"
            "Rules: business language only; no solutions, technologies or implementation details; "
            "no invented facts. Questions marked as unknown must NOT appear as content; instead, list them once at "
            "the end under '## Open Items' as 'Not yet known: ...'. "
            "Use ATX headings only ('## Heading'), never underlines. No preamble and no closing remarks.\n\n"
            f"Answers:\n{_format_questions(questions)}"
        )
        return str(self._agent()(prompt)).strip()

    def decide(self, statement: str, user_text: str) -> Decision:
        prompt = (
            "The user was asked whether this problem statement accurately represents their problem.\n\n"
            f"Statement:\n{statement}\n\nUser reply:\n{user_text}"
        )
        return self._structured(Decision, prompt)

    def interpret_improvement(
        self, questions: list[dict], statement: str, user_text: str
    ) -> ImprovementInterpretation:
        prompt = (
            "The user does not accept the problem statement yet. Map their requested change onto EXISTING question "
            "IDs only; do not create new IDs. Put the replacement answer for each affected question in updates. "
            "Leave unaffected questions out. If the request is unclear, set status to ambiguous and write one "
            "clarification question. If they only rejected it without saying what to change, set no_details.\n\n"
            f"Current answers:\n{_format_questions(questions)}\n\n"
            f"Current statement:\n{statement}\n\nUser reply:\n{user_text}"
        )
        return self._structured(ImprovementInterpretation, prompt)
