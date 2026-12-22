from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

from .prompts import BUSINESS_GOALS_SYSTEM_PROMPT

DEFAULT_MODEL = "llama3.1:latest"
DEFAULT_HOST = "http://localhost:11434"


class BusinessGoal(BaseModel):
    goal_id: str = Field(description="Stable project-specific ID, for example goal-1.")
    category: str = Field(description="Business outcome category.")
    name: str
    description: str
    business_justification: str = ""
    expected_outcome: str = ""
    target_audience: str = ""
    priority: str = ""
    success_metrics: list[str] = Field(default_factory=list)
    target_timeline: str = ""
    dependencies: list[str] = Field(default_factory=list)
    validation_status: Literal["identified", "validated", "needs_clarification"] = "identified"


class GoalIdentificationResult(BaseModel):
    goals: list[BusinessGoal] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


class GoalAnalysisResult(BaseModel):
    goal_id: str
    missing_fields: list[str] = Field(default_factory=list)
    updates: dict[str, object] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


class GoalQuestion(BaseModel):
    field: str
    question: str


class GoalQuestionResult(BaseModel):
    question: GoalQuestion | None = None
    complete: bool = False


class GoalResponseInterpretation(BaseModel):
    status: Literal["answered", "unknown", "ambiguous"]
    field: str
    answer: object | None = None
    clarification: str | None = None


class GoalDecision(BaseModel):
    decision: Literal["approve", "improve", "reject"]


class GoalFieldUpdate(BaseModel):
    goal_id: str
    field: str
    answer: object


class GoalImprovementInterpretation(BaseModel):
    status: Literal["clear", "ambiguous", "no_details"]
    updates: list[GoalFieldUpdate] = Field(default_factory=list)
    clarification: str | None = None


class BusinessGoalsAnalyst(Protocol):
    def identify_goals(self, problem_statement: str, market_research: str) -> GoalIdentificationResult: ...
    def analyze_goal(self, goal: dict, problem_statement: str, market_research: str) -> GoalAnalysisResult: ...
    def next_question(self, goal: dict, problem_statement: str, market_research: str) -> GoalQuestionResult: ...
    def interpret_response(self, goal: dict, field: str, question: str, user_text: str) -> GoalResponseInterpretation: ...
    def refine_goals(self, state: dict) -> str: ...
    def decide(self, document: str, user_text: str) -> GoalDecision: ...
    def interpret_improvement(
        self,
        state: dict,
        document: str,
        user_text: str,
    ) -> GoalImprovementInterpretation: ...


def _serialise_goal(goal: dict) -> str:
    lines = [f"Goal ID: {goal.get('goal_id', '')}", f"Category: {goal.get('category', '')}", f"Name: {goal.get('name', '')}"]
    for field in (
        "description", "business_justification", "expected_outcome", "target_audience",
        "priority", "success_metrics", "target_timeline", "dependencies",
    ):
        lines.append(f"{field}: {goal.get(field, '')}")
    return "\n".join(lines)


class StrandsBusinessGoalsAgent:
    def __init__(self, model_id: str = DEFAULT_MODEL, host: str = DEFAULT_HOST):
        from strands.models.ollama import OllamaModel

        self._model = OllamaModel(host=host, model_id=model_id, temperature=0.2)

    def _agent(self):
        from strands import Agent

        return Agent(model=self._model, system_prompt=BUSINESS_GOALS_SYSTEM_PROMPT, callback_handler=None)

    def _structured(self, model: type[BaseModel], prompt: str) -> BaseModel:
        return self._agent().structured_output(model, prompt)

    def identify_goals(self, problem_statement: str, market_research: str) -> GoalIdentificationResult:
        prompt = (
            "Identify only relevant business goals from the two inception documents below.\n"
            "Use stable IDs such as goal-1, goal-2. Do not create duplicate goals.\n"
            "Do not invent metrics or timelines.\n\n"
            f"Problem Statement:\n{problem_statement}\n\nMarket Research:\n{market_research}"
        )
        return self._structured(GoalIdentificationResult, prompt)

    def analyze_goal(self, goal: dict, problem_statement: str, market_research: str) -> GoalAnalysisResult:
        prompt = (
            "Act as a specialized business analyst for this goal category. Analyze the goal using "
            "the source context. Identify missing fields and useful validated updates only.\n\n"
            f"Goal:\n{_serialise_goal(goal)}\n\n"
            f"Problem Statement:\n{problem_statement}\n\nMarket Research:\n{market_research}"
        )
        return self._structured(GoalAnalysisResult, prompt)

    def next_question(self, goal: dict, problem_statement: str, market_research: str) -> GoalQuestionResult:
        prompt = (
            "Choose the single most important missing or unvalidated business field for this goal.\n"
            "The field must be one of: description, business_justification, expected_outcome, "
            "target_audience, priority, success_metrics, target_timeline, dependencies.\n"
            "Write a specific question based on the source context. Do not ask for information already "
            "present in the goal or source documents.\n\n"
            f"Goal:\n{_serialise_goal(goal)}\n\n"
            f"Problem Statement:\n{problem_statement}\n\nMarket Research:\n{market_research}"
        )
        return self._structured(GoalQuestionResult, prompt)

    def interpret_response(self, goal: dict, field: str, question: str, user_text: str) -> GoalResponseInterpretation:
        prompt = (
            f"You asked: {question}\n"
            f"The answer is for goal field: {field}\n"
            "Mark answered if sufficient, unknown if the user does not know, or ambiguous if unclear.\n"
            "Preserve the user's meaning and do not infer unsupported facts.\n\n"
            f"Goal:\n{_serialise_goal(goal)}\n\nUser reply:\n{user_text}"
        )
        return self._structured(GoalResponseInterpretation, prompt)

    def refine_goals(self, state: dict) -> str:
        prompt = (
            "Write a concise professional overview of the identified and validated business goals.\n"
            "Use only supplied facts. Unknown fields must be represented explicitly by the state.\n"
            "Do not add solutions or technologies.\n\n"
            f"{state}"
        )
        return str(self._agent()(prompt)).strip()

    def decide(self, document: str, user_text: str) -> GoalDecision:
        prompt = (
            f"Business Goals document:\n{document}\n\nUser reply:\n{user_text}\n\n"
            "Classify the reply as approve, improve, or reject."
        )
        return self._structured(GoalDecision, prompt)

    def interpret_improvement(
        self,
        state: dict,
        document: str,
        user_text: str,
    ) -> GoalImprovementInterpretation:
        prompt = (
            "The user requests changes to the Business Goals document. Map each requested change "
            "to an existing goal ID and an existing field. Existing fields are description, "
            "business_justification, expected_outcome, target_audience, priority, success_metrics, "
            "target_timeline, and dependencies.\n"
            "Do not invent values. Mark ambiguous if unclear, or no_details if only a rejection "
            "was given without specifics.\n\n"
            f"Current state:\n{state}\n\nDocument:\n{document}\n\nUser reply:\n{user_text}"
        )
        return self._structured(GoalImprovementInterpretation, prompt)


class BusinessGoalSpecialist:
    """A category-specific analysis wrapper; one instance is created only for a relevant goal."""

    def __init__(self, analyst: BusinessGoalsAnalyst, category: str):
        self._analyst = analyst
        self.category = category

    def analyze(self, goal: dict, problem_statement: str, market_research: str) -> GoalAnalysisResult:
        return self._analyst.analyze_goal(
            goal,
            problem_statement,
            market_research,
        )
