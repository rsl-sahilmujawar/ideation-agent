from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ...core.graph import END, PAUSE, StateGraph, Turn
from . import state as st
from .agent import (
    BusinessGoalSpecialist,
    BusinessGoalsAnalyst,
)
from .render import render_business_goals

PROJECT_DIR_STATE = Path(".state") / "business-goals.json"
PROJECT_DIR_PROBLEM = Path("ideation") / "problem-statement.md"
PROJECT_DIR_MARKET = Path("ideation") / "market-research.md"
PROJECT_DIR_ARTIFACT = Path("ideation") / "business-goals.md"

APPROVAL_QUESTION = "Do these business goals accurately represent the outcomes you want to achieve?"

NODE_LOAD = "load_inception_context"
NODE_IDENTIFY = "identify_business_goals"
NODE_ANALYZE = "analyze_business_goals"
NODE_CHECK = "check_goal_completeness"
NODE_ASK = "ask_goal_question"
NODE_RESPONSE = "process_goal_response"
NODE_REFINE = "refine_business_goals"
NODE_APPROVAL = "request_approval"
NODE_IMPROVE = "process_improvements"
NODE_GENERATE = "generate_artifact"
NODE_COMPLETE = "complete_workflow"


def _blank(value: object | None) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def _read_required(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Required inception document not found: {path}")
    return path.read_text(encoding="utf-8")


def load_inception_context(turn: Turn) -> str:
    problem_path = turn.context["problem_path"]
    market_path = turn.context["market_path"]
    turn.state["context"]["problem_statement"] = _read_required(problem_path)
    turn.state["context"]["market_research"] = _read_required(market_path)
    return NODE_IDENTIFY


def identify_business_goals(turn: Turn) -> str:
    context = turn.state["context"]
    result = turn.analyst.identify_goals(
        context["problem_statement"],
        context["market_research"],
    )
    goals = []
    for item in result.goals:
        goal = item.model_dump()
        goal.setdefault("field_status", {})
        for field in st.GOAL_FIELDS:
            if field not in goal["field_status"]:
                goal["field_status"][field] = (
                    "answered" if not _blank(goal.get(field)) else "pending"
                )
        goals.append(goal)
    turn.state["goals"] = goals
    turn.state["assumptions"] = list(result.assumptions)
    turn.state["constraints"] = list(result.constraints)
    return NODE_ANALYZE


def analyze_business_goals(turn: Turn) -> str:
    context = turn.state["context"]
    for goal in turn.state["goals"]:
        specialist = BusinessGoalSpecialist(turn.analyst, goal["category"])
        result = specialist.analyze(
            goal,
            context["problem_statement"],
            context["market_research"],
        )
        for field, value in result.updates.items():
            if field not in st.GOAL_FIELDS or _blank(value):
                continue
            if goal["field_status"].get(field) == "answered":
                continue
            goal[field] = value
            goal["field_status"][field] = "answered"
        goal.setdefault("validation_status", "identified")
        turn.state["assumptions"].extend(result.assumptions)
        turn.state["constraints"].extend(result.constraints)
    # Preserve only unique entries.
    turn.state["assumptions"] = list(dict.fromkeys(turn.state["assumptions"]))
    turn.state["constraints"] = list(dict.fromkeys(turn.state["constraints"]))
    return NODE_CHECK


def check_goal_completeness(turn: Turn) -> str:
    for goal in turn.state["goals"]:
        pending = [field for field in st.GOAL_FIELDS if goal["field_status"].get(field) == "pending"]
        if pending:
            goal["validation_status"] = "needs_clarification"
            return NODE_ASK
        goal["validation_status"] = "validated"
    return NODE_REFINE


def ask_goal_question(turn: Turn) -> str:
    context = turn.state["context"]
    for goal in turn.state["goals"]:
        pending = [field for field in st.GOAL_FIELDS if goal["field_status"].get(field) == "pending"]
        if not pending:
            continue
        result = turn.analyst.next_question(
            goal,
            context["problem_statement"],
            context["market_research"],
        )
        if result.complete or result.question is None:
            continue
        field = result.question.field
        if field not in pending:
            field = pending[0]
        question = result.question.question
        turn.state["workflow"]["current_question"] = {
            "goal_id": goal["goal_id"],
            "field": field,
            "question": question,
        }
        return turn.pause(NODE_RESPONSE, question)
    return NODE_CHECK


def process_goal_response(turn: Turn) -> str:
    text = turn.consume()
    current = turn.state["workflow"]["current_question"]
    if current is None:
        return NODE_CHECK
    if text is None or not text.strip():
        return turn.pause(NODE_RESPONSE, f"I did not catch an answer. {current['question']}")

    goal = st.goal_by_id(turn.state, current["goal_id"])
    result = turn.analyst.interpret_response(
        goal,
        current["field"],
        current["question"],
        text.strip(),
    )
    if result.status == "ambiguous":
        clarification = result.clarification or f"Could you clarify: {current['question']}"
        return turn.pause(NODE_RESPONSE, clarification)

    field = current["field"]
    if result.status == "unknown":
        goal[field] = "Unknown"
        goal["field_status"][field] = "unknown"
    elif _blank(result.answer):
        return turn.pause(NODE_RESPONSE, f"Could you provide a specific answer? {current['question']}")
    else:
        goal[field] = result.answer
        goal["field_status"][field] = "answered"
    turn.state["workflow"]["current_question"] = None
    return NODE_CHECK


def refine_business_goals(turn: Turn) -> str:
    turn.state["detail"] = turn.analyst.refine_goals(turn.state).strip()
    turn.state["workflow"]["approved"] = False
    return NODE_APPROVAL


def request_approval(turn: Turn) -> str:
    text = turn.user_text
    if _blank(text):
        prompt = f"{turn.state['detail']}\n\n{APPROVAL_QUESTION}"
        return turn.pause(NODE_APPROVAL, prompt)

    decision = turn.analyst.decide(turn.state["detail"], text.strip()).decision
    if decision == "approve":
        turn.consume()
        turn.state["workflow"]["approved"] = True
        return NODE_GENERATE
    return NODE_IMPROVE


def process_improvements(turn: Turn) -> str:
    text = turn.consume()
    if text is None or not text.strip():
        return turn.pause(NODE_IMPROVE, "What business goal detail would you like changed or clarified?")
    result = turn.analyst.interpret_improvement(
        turn.state,
        turn.state["detail"],
        text.strip(),
    )
    if result.status == "ambiguous":
        clarification = result.clarification or "Which goal and field would you like changed?"
        return turn.pause(NODE_IMPROVE, clarification)
    if result.status == "no_details":
        return turn.pause(NODE_IMPROVE, "What is missing or incorrect, and which business goal should change?")

    applied = False
    for update in result.updates:
        if update.field not in st.GOAL_FIELDS:
            continue
        try:
            goal = st.goal_by_id(turn.state, update.goal_id)
        except KeyError:
            continue
        if _blank(update.answer):
            continue
        goal[update.field] = update.answer
        goal["field_status"][update.field] = "answered"
        applied = True
    if not applied:
        return turn.pause(NODE_IMPROVE, "Please specify an existing goal and the exact business detail to change.")
    turn.state["workflow"]["approved"] = False
    return NODE_CHECK


def generate_artifact(turn: Turn) -> str:
    if not turn.state["workflow"]["approved"]:
        raise RuntimeError("generate_artifact reached without explicit approval")
    path: Path = turn.context["output_path"]
    if path.exists():
        reply = turn.consume()
        if reply is None:
            return turn.pause(
                NODE_GENERATE,
                f"{path} already exists. Reply 'overwrite' to replace it, or 'cancel' to keep it.",
            )
        if reply.strip().lower() != "overwrite":
            turn.say("Not written. The existing file was kept.")
            return END
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_business_goals(turn.state), encoding="utf-8")
    turn.context["written"] = path
    return NODE_COMPLETE


def complete_workflow(turn: Turn) -> str:
    turn.state["status"] = st.DONE
    turn.state["workflow"]["resume_at"] = None
    turn.state["workflow"]["current_question"] = None
    turn.say(f"Business goals approved. Written to {turn.context['written']}")
    return END


def build_business_goals_graph() -> StateGraph:
    graph = StateGraph()
    nodes = {
        NODE_LOAD: load_inception_context,
        NODE_IDENTIFY: identify_business_goals,
        NODE_ANALYZE: analyze_business_goals,
        NODE_CHECK: check_goal_completeness,
        NODE_ASK: ask_goal_question,
        NODE_RESPONSE: process_goal_response,
        NODE_REFINE: refine_business_goals,
        NODE_APPROVAL: request_approval,
        NODE_IMPROVE: process_improvements,
        NODE_GENERATE: generate_artifact,
        NODE_COMPLETE: complete_workflow,
    }
    for name, fn in nodes.items():
        graph.add_node(name, fn)
    return graph


@dataclass
class BusinessGoalsWorkflowResult:
    messages: list[str]
    status: str
    awaiting_input: bool
    state: dict = field(repr=False)


class BusinessGoalsWorkflow:
    def __init__(self, analyst: BusinessGoalsAnalyst, state_path: Path, problem_path: Path,
                 market_path: Path, output_path: Path):
        self.analyst = analyst
        self.state_path = state_path
        self.problem_path = problem_path
        self.market_path = market_path
        self.output_path = output_path
        self.graph = build_business_goals_graph()
        self.state: dict | None = None
        self.background: str | None = None  # read-only context; the inception documents are read from disk

    @classmethod
    def for_project(cls, project_dir: Path, analyst: BusinessGoalsAnalyst) -> "BusinessGoalsWorkflow":
        return cls(
            analyst,
            state_path=project_dir / PROJECT_DIR_STATE,
            problem_path=project_dir / PROJECT_DIR_PROBLEM,
            market_path=project_dir / PROJECT_DIR_MARKET,
            output_path=project_dir / PROJECT_DIR_ARTIFACT,
        )

    @property
    def done(self) -> bool:
        return self.state is not None and self.state["status"] == st.DONE

    def start(self) -> BusinessGoalsWorkflowResult:
        self.state = st.load_state(self.state_path)
        if self.state is not None:
            return self._result([self.state["workflow"]["prompt"]], paused=not self.done)
        self.state = st.new_state()
        return self._run(NODE_LOAD, None)

    def submit(self, text: str) -> BusinessGoalsWorkflowResult:
        if self.state is None:
            self.start()
        if self.state["status"] == st.DONE:
            return self._result(["These business goals are already approved and written."], paused=False)
        return self._run(self.state["workflow"]["resume_at"], text)

    def _run(self, start: str, text: str | None) -> BusinessGoalsWorkflowResult:
        turn = Turn(state=self.state, analyst=self.analyst, user_text=text)
        turn.context["problem_path"] = self.problem_path
        turn.context["market_path"] = self.market_path
        turn.context["output_path"] = self.output_path
        outcome = self.graph.run(turn, start)
        self.state = turn.state
        if outcome == END and self.state["status"] != st.DONE:
            self.state["workflow"]["resume_at"] = (
                NODE_GENERATE if self.state["workflow"]["approved"] else NODE_APPROVAL
            )
        st.save_state(self.state_path, self.state)
        return self._result(turn.messages, paused=outcome == PAUSE)

    def _result(self, messages: list[str], paused: bool) -> BusinessGoalsWorkflowResult:
        return BusinessGoalsWorkflowResult(
            messages=messages,
            status=self.state["status"],
            awaiting_input=paused,
            state=self.state,
        )
