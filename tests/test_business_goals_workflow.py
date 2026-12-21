import json

from ideation_agent.artifacts.business_goals import state as st
from ideation_agent.artifacts.business_goals.agent import (
    BusinessGoal,
    GoalAnalysisResult,
    GoalDecision,
    GoalIdentificationResult,
    GoalFieldUpdate,
    GoalImprovementInterpretation,
    GoalQuestion,
    GoalQuestionResult,
    GoalResponseInterpretation,
)
from ideation_agent.artifacts.business_goals.workflow import (
    APPROVAL_QUESTION,
    BusinessGoalsWorkflow,
)


class FakeBusinessGoalsAnalyst:
    def __init__(self):
        self.identify_calls = 0
        self.analyze_calls = []
        self.question_calls = []
        self.response_calls = []

    def identify_goals(self, problem_statement, market_research):
        self.identify_calls += 1
        return GoalIdentificationResult(
            goals=[
                BusinessGoal(
                    goal_id="goal-1",
                    category="Operational Efficiency",
                    name="Improve task tracking",
                    description="Provide reliable task tracking for personal users.",
                    priority="High",
                )
            ],
            assumptions=["The initial rollout serves individual users."],
            constraints=["No numeric targets were provided."],
        )

    def analyze_goal(self, goal, problem_statement, market_research):
        self.analyze_calls.append(goal["category"])
        return GoalAnalysisResult(
            goal_id=goal["goal_id"],
            updates={"expected_outcome": "Users can reliably track completed and pending tasks."},
        )

    def next_question(self, goal, problem_statement, market_research):
        self.question_calls.append(goal["goal_id"])
        pending = [
            field for field in st.GOAL_FIELDS
            if goal["field_status"].get(field) == "pending"
        ]
        if not pending:
            return GoalQuestionResult(complete=True)
        field = pending[0]
        return GoalQuestionResult(
            question=GoalQuestion(
                field=field,
                question=f"What is the {field.replace('_', ' ')} for this goal?",
            )
        )

    def interpret_response(self, goal, field, question, user_text):
        self.response_calls.append((goal["goal_id"], field, user_text))
        if user_text.strip().lower() == "i do not know":
            return GoalResponseInterpretation(status="unknown", field=field)
        if user_text.strip().lower() == "maybe":
            return GoalResponseInterpretation(
                status="ambiguous",
                field=field,
                clarification="Please give a specific measurable or documented answer.",
            )
        return GoalResponseInterpretation(status="answered", field=field, answer=user_text)

    def refine_goals(self, state):
        return "## Primary Outcome\nImprove reliable personal task tracking."

    def decide(self, document, user_text):
        decision = "approve" if "approve" in user_text.lower() or "yes" in user_text.lower() else "improve"
        return GoalDecision(decision=decision)

    def interpret_improvement(self, state, document, user_text):
        if "missing" in user_text.lower() or "unclear" in user_text.lower():
            return GoalImprovementInterpretation(
                status="ambiguous",
                clarification="Which goal detail should be clarified?",
            )
        return GoalImprovementInterpretation(status="no_details")


def create_context(tmp_path):
    ideation = tmp_path / "ideation"
    ideation.mkdir()
    (ideation / "problem-statement.md").write_text(
        "# Problem Statement\n\nStatus: Approved\n\n## Problem Overview\nTask tracking is difficult.",
        encoding="utf-8",
    )
    (ideation / "market-research.md").write_text(
        "# Market Research\n\nPersonal task management has established demand.",
        encoding="utf-8",
    )


def test_business_goals_reads_both_documents_and_identifies_goal(tmp_path):
    create_context(tmp_path)
    analyst = FakeBusinessGoalsAnalyst()
    workflow = BusinessGoalsWorkflow.for_project(tmp_path, analyst)

    result = workflow.start()

    assert analyst.identify_calls == 1
    assert analyst.analyze_calls == ["Operational Efficiency"]
    assert workflow.state["context"]["problem_statement"].startswith("# Problem Statement")
    assert "Market Research" in workflow.state["context"]["market_research"]
    assert workflow.state["goals"][0]["goal_id"] == "goal-1"
    assert result.awaiting_input


def test_unknown_and_ambiguous_answers_do_not_complete_early(tmp_path):
    create_context(tmp_path)
    analyst = FakeBusinessGoalsAnalyst()
    workflow = BusinessGoalsWorkflow.for_project(tmp_path, analyst)
    workflow.start()

    first_question = workflow.state["workflow"]["current_question"]
    ambiguous = workflow.submit("maybe")
    assert ambiguous.awaiting_input
    assert "specific measurable" in ambiguous.messages[-1]
    assert first_question == workflow.state["workflow"]["current_question"]

    workflow.submit("I do not know")
    assert workflow.state["goals"][0]["field_status"][first_question["field"]] == "unknown"
    assert workflow.state["workflow"]["current_question"] is not None


def test_full_workflow_preserves_state_and_writes_approved_artifact(tmp_path):
    create_context(tmp_path)
    analyst = FakeBusinessGoalsAnalyst()
    workflow = BusinessGoalsWorkflow.for_project(tmp_path, analyst)
    workflow.start()

    turns = 0
    result = None
    while workflow.state["status"] == "in_progress" and turns < 20:
        current = workflow.state["workflow"]["current_question"]
        if workflow.state["workflow"]["resume_at"] == "request_approval":
            result = workflow.submit("Yes, approve")
        elif workflow.state["workflow"]["resume_at"] == "process_goal_response":
            result = workflow.submit("A documented answer")
        else:
            result = workflow.submit("")
        turns += 1

    assert workflow.state["status"] == "done"
    assert turns < 20
    path = tmp_path / "ideation" / "business-goals.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Business Goals")
    assert "Status: Approved" in text
    assert "goal-1: Improve task tracking" in text

    saved = json.loads((tmp_path / ".state" / "business-goals.json").read_text())
    assert saved["status"] == "done"


def test_existing_artifact_requires_explicit_overwrite(tmp_path):
    create_context(tmp_path)
    path = tmp_path / "ideation" / "business-goals.md"
    path.write_text("previous version", encoding="utf-8")
    analyst = FakeBusinessGoalsAnalyst()
    workflow = BusinessGoalsWorkflow.for_project(tmp_path, analyst)
    workflow.start()

    for _ in range(20):
        if workflow.state["status"] == "done":
            break
        if workflow.state["workflow"]["resume_at"] == "process_goal_response":
            workflow.submit("A documented answer")
        elif workflow.state["workflow"]["resume_at"] == "request_approval":
            workflow.submit("Approve")
            if workflow.state["workflow"]["resume_at"] == "generate_artifact":
                result = workflow.submit("cancel")
                assert path.read_text() == "previous version"
                assert result.status == "in_progress"
                return
        else:
            workflow.submit("")


def test_resume_loads_saved_business_goals_state(tmp_path):
    create_context(tmp_path)
    analyst = FakeBusinessGoalsAnalyst()
    workflow = BusinessGoalsWorkflow.for_project(tmp_path, analyst)
    workflow.start()
    workflow.submit("A documented answer")

    resumed = FakeBusinessGoalsAnalyst()
    second = BusinessGoalsWorkflow.for_project(tmp_path, resumed)
    result = second.start()

    assert result.awaiting_input
    assert second.state["goals"][0]["goal_id"] == "goal-1"
    assert second.state["workflow"]["resume_at"] == "process_goal_response"


def test_missing_inception_document_has_clear_error(tmp_path):
    analyst = FakeBusinessGoalsAnalyst()
    workflow = BusinessGoalsWorkflow.for_project(tmp_path, analyst)
    try:
        workflow.start()
    except FileNotFoundError as exc:
        assert "problem-statement.md" in str(exc)
    else:
        raise AssertionError("Expected missing document error")


def test_clear_improvement_updates_existing_goal_field(tmp_path):
    create_context(tmp_path)
    analyst = FakeBusinessGoalsAnalyst()

    def interpret_improvement(state, document, user_text):
        return GoalImprovementInterpretation(
            status="clear",
            updates=[
                GoalFieldUpdate(
                    goal_id="goal-1",
                    field="target_timeline",
                    answer="Within six months",
                )
            ],
        )

    analyst.interpret_improvement = interpret_improvement
    workflow = BusinessGoalsWorkflow.for_project(tmp_path, analyst)
    workflow.start()

    for _ in range(20):
        if workflow.state["workflow"]["resume_at"] == "process_goal_response":
            workflow.submit("A documented answer")
        elif workflow.state["workflow"]["resume_at"] == "request_approval":
            workflow.submit("The timeline should be within six months")
            break
        else:
            workflow.submit("")

    assert workflow.state["goals"][0]["target_timeline"] == "Within six months"
    assert workflow.state["goals"][0]["field_status"]["target_timeline"] == "answered"
