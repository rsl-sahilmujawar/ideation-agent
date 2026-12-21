"""A scripted stand-in for the Problem Statement Agent, so workflow tests are deterministic."""

from __future__ import annotations

from ideation_agent.agent import (
    Decision,
    ExtractionResult,
    ImprovementInterpretation,
    QuestionAnswer,
    ResponseInterpretation,
)


def answered(text: str, corrections: list[tuple[str, str]] | None = None) -> ResponseInterpretation:
    return ResponseInterpretation(
        status="answered",
        answer=text,
        corrections=[QuestionAnswer(question_id=q, answer=a) for q, a in (corrections or [])],
    )


def unknown() -> ResponseInterpretation:
    return ResponseInterpretation(status="unknown")


def ambiguous(clarification: str) -> ResponseInterpretation:
    return ResponseInterpretation(status="ambiguous", clarification=clarification)


def extraction(pairs: list[tuple[str, str]]) -> ExtractionResult:
    return ExtractionResult(answers=[QuestionAnswer(question_id=q, answer=a) for q, a in pairs])


def improvement(updates: list[tuple[str, str]]) -> ImprovementInterpretation:
    return ImprovementInterpretation(
        status="clear", updates=[QuestionAnswer(question_id=q, answer=a) for q, a in updates]
    )


class FakeAnalyst:
    def __init__(self, extractions=None, responses=None, decisions=None, improvements=None):
        self.extractions = list(extractions or [])
        self.responses = list(responses or [])
        self.decisions = list(decisions or [])
        self.improvements = list(improvements or [])
        self.refine_calls = 0
        self.asked_questions: list[str] = []  # question IDs the workflow sent to interpret_response

    def extract_context(self, description, questions):
        return self.extractions.pop(0) if self.extractions else ExtractionResult()

    def interpret_response(self, question, user_text, questions):
        self.asked_questions.append(question["id"])
        return self.responses.pop(0)

    def refine(self, questions):
        self.refine_calls += 1
        answered_ids = [q["id"] for q in questions if q["status"] != "pending"]
        return f"Statement v{self.refine_calls} covering {len(answered_ids)} answers"

    def decide(self, statement, user_text):
        return Decision(decision=self.decisions.pop(0))

    def interpret_improvement(self, questions, statement, user_text):
        return self.improvements.pop(0)
