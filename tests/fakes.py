"""A scripted stand-in for an artifact agent, so workflow tests are deterministic."""

from __future__ import annotations

from ideation_agent.artifacts.business_goals.spec import BusinessGoalItem, BusinessGoalsDraft
from ideation_agent.artifacts.coding_standards.spec import CodingRule, CodingStandardsDraft
from ideation_agent.artifacts.feasibility_study.spec import DimensionFinding, FeasibilityDraft
from ideation_agent.artifacts.high_level_design.spec import Component, HighLevelDesignDraft
from ideation_agent.artifacts.low_level_design.spec import LowLevelDesignDraft, Module
from ideation_agent.artifacts.market_research.spec import MarketDraft
from ideation_agent.artifacts.problem_statement.spec import ProblemDraft
from ideation_agent.artifacts.product_vision.spec import ProductVisionDraft
from ideation_agent.artifacts.proof_of_concept.spec import PoCAssumption, PoCExperiment, ProofOfConceptDraft
from ideation_agent.artifacts.risk_assessment.spec import RiskAssessmentDraft, RiskItem
from ideation_agent.core.analyst import (
    Decision,
    ExtractionResult,
    ImprovementInterpretation,
    PrefillAnswer,
    PrefillResult,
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


def prefilled(items: list[tuple[str, str, str]]) -> PrefillResult:
    """(question_id, answer, quote) triples."""
    return PrefillResult(answers=[PrefillAnswer(question_id=q, answer=a, quote=x) for q, a, x in items])


def improvement(updates: list[tuple[str, str]]) -> ImprovementInterpretation:
    return ImprovementInterpretation(
        status="clear", updates=[QuestionAnswer(question_id=q, answer=a) for q, a in updates]
    )


class FakeAnalyst:
    """Scripted analyst for the Problem Statement spec. Replies are consumed in order."""

    def __init__(self, extractions=None, responses=None, decisions=None, improvements=None, prefills=None):
        self.extractions = list(extractions or [])
        self.prefills = list(prefills or [])
        self.prefill_calls: list[list[str]] = []  # pending question IDs sent to prefill
        self.responses = list(responses or [])
        self.decisions = list(decisions or [])
        self.improvements = list(improvements or [])
        self.refine_calls = 0
        self.asked_questions: list[str] = []  # question IDs sent to interpret_response
        self.backgrounds: list[str | None] = []  # background seen by each call

    def extract_context(self, description, questions, background=None):
        self.backgrounds.append(background)
        return self.extractions.pop(0) if self.extractions else ExtractionResult()

    def prefill(self, questions, background):
        self.prefill_calls.append([q["id"] for q in questions])
        return self.prefills.pop(0) if self.prefills else PrefillResult()

    def interpret_response(self, question, user_text, questions, background=None):
        self.asked_questions.append(question["id"])
        self.backgrounds.append(background)
        return self.responses.pop(0)

    def refine(self, questions, background=None):
        self.refine_calls += 1
        answered_ids = [q["id"] for q in questions if q["status"] != "pending"]
        return ProblemDraft(statement=f"Statement v{self.refine_calls} covering {len(answered_ids)} answers")

    def decide(self, preview, user_text):
        return Decision(decision=self.decisions.pop(0))

    def interpret_improvement(self, questions, preview, user_text, background=None):
        return self.improvements.pop(0)


class FakeMarketAnalyst(FakeAnalyst):
    """Scripted analyst for the Market Research spec: refine returns a MarketDraft."""

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.draft = draft or MarketDraft(
            definition="Campus parking for students and staff.",
            users_and_jobs=["Students: find a legal parking space"],
            competitors=[],
            differentiation=[],
        )

    def refine(self, questions, background=None):
        self.refine_calls += 1
        self.backgrounds.append(background)
        return self.draft


class FakeFeasibilityAnalyst(FakeAnalyst):
    """Scripted analyst for the Feasibility Study spec."""

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        insufficient = DimensionFinding(
            assessment="Insufficient Information",
            summary="Additional evidence is required.",
            missing_information=["A documented feasibility input is required."],
        )
        self.draft = draft or FeasibilityDraft(
            executive_summary="The initiative requires further feasibility evidence.",
            technical=insufficient.model_copy(deep=True),
            operational=insufficient.model_copy(deep=True),
            financial=insufficient.model_copy(deep=True),
            legal=insufficient.model_copy(deep=True),
            schedule=insufficient.model_copy(deep=True),
            market=insufficient.model_copy(deep=True),
            overall_recommendation="Insufficient Information",
            overall_summary="Additional evidence is required before proceeding.",
            critical_blockers=["Feasibility evidence is incomplete."],
            conditions=["Validate missing technical, operational, financial, legal, schedule, and market inputs."],
        )

    def refine(self, questions, background=None):
        self.refine_calls += 1
        self.backgrounds.append(background)
        return self.draft


class FakeProductVisionAnalyst(FakeAnalyst):
    """Scripted analyst for the Product Vision spec: refine returns a ProductVisionDraft."""

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.draft = draft or ProductVisionDraft(
            vision="A product that helps students find a legal parking space.",
            target_users=["Students who commute by car"],
            value=["Less time searching for parking"],
            differentiators=[],
            success_measures=[],
            principles=["Keep it simple"],
            out_of_scope=["Enforcing parking rules"],
            constraints=[],
        )

    def refine(self, questions, background=None):
        self.refine_calls += 1
        self.backgrounds.append(background)
        return self.draft


class FakePoCAnalyst(FakeAnalyst):
    """Scripted analyst for the Proof of Concept spec."""

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.draft = draft or ProofOfConceptDraft(
            executive_summary="A focused PoC should validate the highest-priority technical and functional uncertainties.",
            poc_objectives=["Demonstrate that the critical user workflow can work."],
            assumptions=[
                PoCAssumption(
                    assumption_id="assumption-1",
                    description="The critical workflow can be demonstrated with existing data.",
                    validation_priority="Critical",
                    status="Requires Validation",
                )
            ],
            in_scope=["The critical user workflow", "One required integration"],
            out_of_scope=["Full production deployment", "Unrelated product features"],
            experiments=[
                PoCExperiment(
                    experiment_id="experiment-1",
                    name="Validate critical workflow",
                    objective="Demonstrate the critical workflow end to end.",
                    related_assumption="assumption-1",
                    description="Build a limited implementation and exercise the critical workflow.",
                    validation_approach="Controlled user and system validation.",
                    expected_outcome="The workflow completes without a blocking technical issue.",
                    success_criteria=["The critical workflow completes."],
                    failure_criteria=["A blocking technical issue prevents completion."],
                    required_resources=["A technical implementation environment"],
                    dependencies=["Required test data"],
                    estimated_effort="TBD",
                    execution_status="Proposed",
                    observed_results="Pending",
                    evidence=[],
                    deviations="Pending",
                    issues=[],
                    final_conclusion="Pending",
                )
            ],
            technical_approach=["Use the technologies already established in approved project context."],
            resource_requirements=["TBD"],
            validation_criteria=["Execution evidence is required; planning alone is insufficient."],
            risks=["A required dependency may be unavailable."],
            dependencies=["Required test data"],
            open_questions=["The exact success thresholds are TBD."],
            overall_recommendation="Insufficient evidence",
            overall_summary="No actual experiment execution evidence has been provided.",
            conclusion="Plan and execute the smallest focused experiment before deciding.",
        )

    def refine(self, questions, background=None):
        self.refine_calls += 1
        self.backgrounds.append(background)
        return self.draft


class FakeBusinessGoalsAnalyst(FakeAnalyst):
    """Scripted analyst for the Business Goals spec: refine returns a BusinessGoalsDraft."""

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.draft = draft or BusinessGoalsDraft(
            overview="Give students a reliable way to find a legal parking space.",
            goals=[
                BusinessGoalItem(
                    name="Reduce time spent searching for parking",
                    description="Students find a legal space without searching the campus.",
                    priority="High",
                    target_audience="Students who commute by car",
                ),
            ],
            constraints=["No numeric targets were provided."],
            assumptions=["The initial rollout serves students only."],
        )

    def refine(self, questions, background=None):
        self.refine_calls += 1
        self.backgrounds.append(background)
        return self.draft


class FakeRiskAssessmentAnalyst(FakeAnalyst):
    """Scripted analyst for the Risk Assessment spec: refine returns a RiskAssessmentDraft."""

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.draft = draft or RiskAssessmentDraft(
            summary="The main risk is slow adoption by students.",
            risks=[
                RiskItem(
                    description="Students do not adopt the tool.",
                    category="Market",
                    likelihood="Medium",
                    impact="High",
                    mitigation="Pilot with one car park first.",
                    owner="Product owner",
                    trigger="Fewer than 10% of pilot users return in week two.",
                ),
            ],
            assumptions=["Students are willing to report free spaces."],
            open_items=["Adoption rate is not yet known."],
        )

    def refine(self, questions, background=None):
        self.refine_calls += 1
        self.backgrounds.append(background)
        return self.draft


class _FixedDraftAnalyst(FakeAnalyst):
    """Scripted analyst whose refine returns `draft`, or the class's default."""

    default_draft = None

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.draft = draft or self.default_draft

    def refine(self, questions, background=None):
        self.refine_calls += 1
        self.backgrounds.append(background)
        return self.draft


class FakeHighLevelDesignAnalyst(_FixedDraftAnalyst):
    default_draft = HighLevelDesignDraft(components=[Component(name="Parking API")])


class FakeLowLevelDesignAnalyst(_FixedDraftAnalyst):
    default_draft = LowLevelDesignDraft(modules=[Module(name="Reports")])


class FakeCodingStandardsAnalyst(_FixedDraftAnalyst):
    default_draft = CodingStandardsDraft(rules=[CodingRule(area="Testing", rule="Test every business rule.")])
