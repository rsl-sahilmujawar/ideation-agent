"""Deterministic Problem Statement workflow.

Nodes decide every transition. The agent (`analyst`) only returns text or
structured interpretations, and every result is validated here before it
touches state. Persistence is handled by `ProblemStatementWorkflow`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import artifact as artifact_io
from . import state as st
from .agent import ProblemStatementAnalyst
from .graph import END, PAUSE, StateGraph, Turn
from .questions import QUESTION_IDS

NODE_INITIALIZE = "initialize_artifact"
NODE_EXTRACT = "extract_problem_context"
NODE_UPDATE = "update_question_answers"
NODE_CHECK = "check_question_completeness"
NODE_ASK = "ask_next_question"
NODE_RESPONSE = "process_user_response"
NODE_REFINE = "refine_problem_statement"
NODE_APPROVAL = "request_approval"
NODE_IMPROVE = "process_improvements"
NODE_GENERATE = "generate_artifact"
NODE_COMPLETE = "complete_workflow"

PROJECT_DIR_STATE = Path(".state") / "problem-statement.json"
PROJECT_DIR_ARTIFACT = Path("ideation") / "problem-statement.md"

APPROVAL_QUESTION = (
    "Does this problem statement accurately represent the problem you want to address, "
    "or would you like to make any improvements?"
)
IMPROVE_PROMPT = "What would you like changed in the problem statement? Describe what is missing or incorrect."


# ---------------------------------------------------------------- helpers

def _is_blank(text: str | None) -> bool:
    return text is None or not text.strip()


def _valid_id(qid: str) -> bool:
    return qid in QUESTION_IDS


def _apply_updates(turn: Turn, updates: list[dict], overwrite: bool) -> None:
    """Write validated updates to state. Never touches an answered question unless `overwrite` is set."""
    state = turn.state
    for upd in updates:
        entry = st.question_entry(state, upd["id"])
        if entry["status"] == st.ANSWERED and not overwrite:
            continue
        st.set_answer(state, upd["id"], upd["answer"], upd["status"])


# ---------------------------------------------------------------- nodes

def initialize_artifact(turn: Turn) -> str:
    """State is created by the caller. Ask for the initial description and wait."""
    return turn.pause(NODE_EXTRACT, turn.state["workflow"]["prompt"])


def extract_problem_context(turn: Turn) -> str:
    text = turn.consume()
    if _is_blank(text):
        return turn.pause(NODE_EXTRACT, "I did not receive a description. Please describe the business problem.")
    turn.state["workflow"]["initial_description"] = text.strip()
    result = turn.analyst.extract_context(text.strip(), st.answer_summary(turn.state))
    turn.context["updates"] = [
        {"id": a.question_id, "answer": a.answer.strip(), "status": st.ANSWERED}
        for a in result.answers
        if _valid_id(a.question_id) and not _is_blank(a.answer)
    ]
    turn.context["overwrite"] = False
    return NODE_UPDATE


def update_question_answers(turn: Turn) -> str:
    _apply_updates(turn, turn.context.get("updates", []), turn.context.get("overwrite", False))
    turn.context["updates"] = []
    return NODE_CHECK


def check_question_completeness(turn: Turn) -> str:
    return NODE_ASK if st.pending_question_ids(turn.state) else NODE_REFINE


def ask_next_question(turn: Turn) -> str:
    qid = st.pending_question_ids(turn.state)[0]
    question = st.question_entry(turn.state, qid)["question"]
    turn.state["workflow"]["current_question"] = qid
    return turn.pause(NODE_RESPONSE, question)


def process_user_response(turn: Turn) -> str:
    text = turn.consume()
    qid = turn.state["workflow"]["current_question"]
    if qid is None:
        return NODE_CHECK
    entry = st.question_entry(turn.state, qid)
    if _is_blank(text):
        return turn.pause(NODE_RESPONSE, f"I did not catch an answer. {entry['question']}")

    interp = turn.analyst.interpret_response(entry, text.strip(), st.answer_summary(turn.state))
    status = interp.status
    if status == "answered" and _is_blank(interp.answer):
        status = "ambiguous"
    if status == "ambiguous":
        clarification = interp.clarification or f"Could you tell me more? {entry['question']}"
        return turn.pause(NODE_RESPONSE, clarification)

    updates: list[dict] = []
    if status == "unknown":
        updates.append({"id": qid, "answer": st.UNKNOWN_ANSWER, "status": st.UNKNOWN})
    else:
        updates.append({"id": qid, "answer": interp.answer.strip(), "status": st.ANSWERED})

    # Corrections apply only to questions that already have an answer. The user's own
    # correction is allowed to overwrite them; anything else is ignored.
    for corr in interp.corrections:
        if not _valid_id(corr.question_id) or corr.question_id == qid or _is_blank(corr.answer):
            continue
        if st.question_entry(turn.state, corr.question_id)["status"] == st.PENDING:
            continue
        updates.append({"id": corr.question_id, "answer": corr.answer.strip(), "status": st.ANSWERED})

    turn.context["updates"] = updates
    turn.context["overwrite"] = True
    turn.state["workflow"]["current_question"] = None
    return NODE_UPDATE


def refine_problem_statement(turn: Turn) -> str:
    turn.state["detail"] = turn.analyst.refine(st.answer_summary(turn.state)).strip()
    turn.state["workflow"]["approved"] = False
    return NODE_APPROVAL


def request_approval(turn: Turn) -> str:
    """Present the statement and wait. Approval is never assumed."""
    text = turn.user_text
    if _is_blank(text):
        prompt = f"{turn.state['detail']}\n\n{APPROVAL_QUESTION}"
        return turn.pause(NODE_APPROVAL, prompt)

    decision = turn.analyst.decide(turn.state["detail"], text.strip()).decision
    if decision == "approve":
        turn.consume()
        turn.state["workflow"]["approved"] = True
        return NODE_GENERATE
    # Improve or reject: keep the reply for process_improvements to read.
    return NODE_IMPROVE


def process_improvements(turn: Turn) -> str:
    text = turn.consume()
    if _is_blank(text):
        return turn.pause(NODE_IMPROVE, IMPROVE_PROMPT)

    interp = turn.analyst.interpret_improvement(
        st.answer_summary(turn.state), turn.state["detail"], text.strip()
    )
    if interp.status != "clear":
        return turn.pause(NODE_IMPROVE, interp.clarification or IMPROVE_PROMPT)

    updates = [
        {"id": u.question_id, "answer": u.answer.strip(), "status": st.ANSWERED}
        for u in interp.updates
        if _valid_id(u.question_id) and not _is_blank(u.answer)
    ]
    if not updates:
        return turn.pause(NODE_IMPROVE, interp.clarification or IMPROVE_PROMPT)

    turn.context["updates"] = updates
    turn.context["overwrite"] = True
    return NODE_UPDATE


def generate_artifact(turn: Turn) -> str:
    if not turn.state["workflow"]["approved"]:
        raise RuntimeError("generate_artifact reached without explicit approval")
    path: Path = turn.context["output_path"]
    if path.exists():
        # Never overwrite silently: ask, and act only on an explicit 'overwrite'.
        reply = turn.consume()
        if reply is None:
            return turn.pause(
                NODE_GENERATE,
                f"{path} already exists. Reply 'overwrite' to replace it, or 'cancel' to keep it.",
            )
        if reply.strip().lower() != "overwrite":
            turn.say("Not written. The existing file was kept and the workflow is still open.")
            return END

    artifact_io.write_artifact(path, artifact_io.render_markdown(turn.state))
    turn.context["written"] = path
    return NODE_COMPLETE


def complete_workflow(turn: Turn) -> str:
    turn.state["status"] = st.DONE
    turn.state["workflow"]["resume_at"] = None
    turn.state["workflow"]["current_question"] = None
    turn.say(f"Problem statement approved. Written to {turn.context['written']}")
    return END


def build_graph() -> StateGraph:
    graph = StateGraph()
    nodes = {
        NODE_INITIALIZE: initialize_artifact,
        NODE_EXTRACT: extract_problem_context,
        NODE_UPDATE: update_question_answers,
        NODE_CHECK: check_question_completeness,
        NODE_ASK: ask_next_question,
        NODE_RESPONSE: process_user_response,
        NODE_REFINE: refine_problem_statement,
        NODE_APPROVAL: request_approval,
        NODE_IMPROVE: process_improvements,
        NODE_GENERATE: generate_artifact,
        NODE_COMPLETE: complete_workflow,
    }
    for name, fn in nodes.items():
        graph.add_node(name, fn)
    return graph


# ---------------------------------------------------------------- facade

@dataclass
class WorkflowResult:
    messages: list[str]
    status: str
    awaiting_input: bool
    state: dict = field(repr=False)


class ProblemStatementWorkflow:
    """Owns persistence. One instance per project; state survives process restarts."""

    def __init__(self, analyst: ProblemStatementAnalyst, state_path: Path, output_path: Path):
        self.analyst = analyst
        self.state_path = state_path
        self.output_path = output_path
        self.graph = build_graph()
        self.state: dict | None = None

    @classmethod
    def for_project(cls, project_dir: Path, analyst: ProblemStatementAnalyst) -> "ProblemStatementWorkflow":
        return cls(
            analyst,
            state_path=project_dir / PROJECT_DIR_STATE,
            output_path=project_dir / PROJECT_DIR_ARTIFACT,
        )

    def start(self) -> WorkflowResult:
        """Load saved state, or create it and show the first prompt."""
        self.state = st.load_state(self.state_path)
        if self.state is not None:
            return self._result([self.state["workflow"]["prompt"]], paused=True)
        self.state = st.new_state()
        return self._run(NODE_INITIALIZE, None)

    def submit(self, text: str) -> WorkflowResult:
        if self.state is None:
            self.start()
        if self.state["status"] == st.DONE:
            return self._result(["This problem statement is already approved and written."], paused=False)
        return self._run(self.state["workflow"]["resume_at"], text)

    def _run(self, start: str, text: str | None) -> WorkflowResult:
        turn = Turn(state=self.state, analyst=self.analyst, user_text=text)
        turn.context["output_path"] = self.output_path
        outcome = self.graph.run(turn, start)
        self.state = turn.state
        if outcome == END and self.state["status"] != st.DONE:
            # A cancelled write stays open; the artifact is still in progress.
            self.state["workflow"]["resume_at"] = NODE_GENERATE if self.state["workflow"]["approved"] else NODE_APPROVAL
        st.save_state(self.state_path, self.state)
        return self._result(turn.messages, paused=outcome == PAUSE)

    def _result(self, messages: list[str], paused: bool) -> WorkflowResult:
        return WorkflowResult(
            messages=messages,
            status=self.state["status"],
            awaiting_input=paused,
            state=self.state,
        )
