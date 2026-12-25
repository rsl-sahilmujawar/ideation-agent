"""One artifact's conversation: runs turns through the graph, saves progress after each, and undoes or reopens."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import state as st
from .analyst import ArtifactAnalyst
from .errors import AnalystError
from .graph import END, PAUSE
from .layout import ProjectLayout
from .messages import ErrorNotice, Notice
from .nodes import (
    NODE_APPROVAL,
    NODE_CHECK,
    NODE_EXTRACT,
    NODE_GENERATE,
    NODE_INITIALIZE,
    NODE_PREFILL,
    NODE_RESPONSE,
    ArtifactTurn,
    build_graph,
)
from .spec import ArtifactSpec, State

MAX_HISTORY = 30  # turns /back can undo, per artifact


def _mark_unknown(state: State, qid: str) -> None:
    st.set_answer(state, qid, st.UNKNOWN_ANSWER, st.UNKNOWN)
    state["workflow"]["current_question"] = None


@dataclass
class WorkflowResult:
    messages: list[str]
    status: str
    awaiting_input: bool
    state: State = field(repr=False)


class ArtifactWorkflow:
    """Runs one artifact. Owns persistence: state is saved after every turn and survives restarts.

    `background` is read-only context: the full text of earlier approved artifacts, given to the calls that draft
    or quote. `digest` is its short form (earlier questions and the user's answers), given to the calls that only
    interpret a reply. Without a digest, every call gets the full text.
    """

    def __init__(
        self,
        spec: ArtifactSpec,
        analyst: ArtifactAnalyst,
        project_dir: Path,
        background: str | None = None,
        digest: str | None = None,
    ) -> None:
        self.spec = spec
        self.analyst = analyst
        self.background = background
        self.digest = digest
        layout = ProjectLayout(project_dir)
        self.state_path = layout.state(spec)
        self.history_path = layout.history(spec)
        self.output_path = layout.artifact(spec)
        self.graph = build_graph()
        self.state: State | None = None
        self.history: list[State] = []  # state before each recorded turn, oldest first; used by /back

    @property
    def done(self) -> bool:
        return self.state is not None and self.state["status"] == st.DONE

    def start(self) -> WorkflowResult:
        """Load saved state, or create it and show the first prompt."""
        self.state = st.load_state(self.state_path)
        self.history = st.load_history(self.history_path)
        if self.state is not None:
            return self._result([self.state["workflow"]["prompt"]], paused=self.state["status"] != st.DONE)
        self.state = st.new_state(self.spec)
        return self._run(NODE_INITIALIZE, None, record=False)

    def _started(self) -> State:
        """The current state, loading or creating it first if needed."""
        if self.state is None:
            self.start()
        assert self.state is not None  # noqa: S101  (start always sets it)
        return self.state

    def submit(self, text: str) -> WorkflowResult:
        state = self._started()
        if self.done:
            return self._result([Notice(f"{self.spec.title} is already approved and written.")], paused=False)
        return self._run(state["workflow"]["resume_at"], text)

    # ------------------------------------------------------------ session commands

    @property
    def current_question(self) -> str | None:
        """The question the user is being asked right now, if any."""
        wf = self.state["workflow"] if self.state else {}
        return wf.get("current_question") if wf.get("resume_at") == NODE_RESPONSE else None

    def skip(self) -> WorkflowResult:
        """/skip: record the current question as unknown and move on. At the opening prompt, skip the
        description and go straight to the questions."""
        state = self._started()
        resume_at = state["workflow"]["resume_at"]
        qid = self.current_question
        if qid is not None:
            question = st.question_entry(state, qid)["question"]
            return self._run(NODE_CHECK, None, before=lambda s: _mark_unknown(s, qid), note=f"Skipped: {question}")
        if resume_at == NODE_EXTRACT and not self.done:
            return self._run(NODE_PREFILL, None, note="Skipped: the description. I will ask each question in turn.")
        return self._result(
            [Notice("Nothing to skip here. /skip works when I have asked you a question.")], paused=True
        )

    def back(self) -> WorkflowResult | None:
        """/back: undo the last recorded turn and show its prompt again. None if there is nothing to undo."""
        self._started()
        if not self.history:
            return None
        self.state = self.history.pop()
        st.save_state(self.state_path, self.state)
        st.save_state(self.history_path, self.history)
        return self._result(
            [Notice("Undone. Back to the previous step."), self.state["workflow"]["prompt"]], paused=True
        )

    def reopen(self) -> None:
        """/redo: put an approved artifact back at the approval step, with its answers and draft.
        The file is replaced only after a new approval and an explicit 'overwrite'."""
        self.state = st.load_state(self.state_path)
        if self.state is None or self.state["status"] != st.DONE or not self.state.get("detail"):
            raise ValueError(f"{self.spec.title} has no approved draft to reopen")
        self.state["status"] = st.IN_PROGRESS
        self.state["workflow"].update(
            approved=False,
            resume_at=NODE_APPROVAL,
            current_question=None,
            prompt=f"{self.state['detail']}\n\n{self.spec.approval_question}",
        )
        self.history = []
        st.save_state(self.state_path, self.state)
        st.save_state(self.history_path, self.history)

    # ------------------------------------------------------------ running

    def _run(
        self,
        start: str,
        text: str | None,
        record: bool = True,
        before: Callable[[State], None] | None = None,
        note: str | None = None,
    ) -> WorkflowResult:
        """Run the graph from `start`. A recorded turn can be undone with /back.
        `before` changes the state first (inside the same undoable turn); `note` is shown first."""
        state = self._started()
        turn = ArtifactTurn(
            state=state,
            user_text=text,
            spec=self.spec,
            analyst=self.analyst,
            output_path=self.output_path,
            background=self.background,
            digest=self.digest,
        )
        # Nodes change state in place. Keep a copy so a failed model call leaves no half-applied turn.
        snapshot = copy.deepcopy(state)
        if note:
            turn.say(Notice(note))
        try:
            if before is not None:
                before(turn.state)
            outcome = self.graph.run(turn, start)
        except AnalystError as exc:
            self.state = snapshot
            message = (
                f"Model error: {exc}\n"
                "Your last message was not used. Send it again to retry, or type /quit to stop (progress is kept)."
            )
            return self._result([ErrorNotice(message)], paused=True)
        self.state = turn.state
        if outcome == END and self.state["status"] != st.DONE:
            # A cancelled overwrite leaves the artifact open at the approval point.
            self.state["workflow"]["resume_at"] = NODE_GENERATE if self.state["workflow"]["approved"] else NODE_APPROVAL
        st.save_state(self.state_path, self.state)
        if record:
            self.history = [*self.history, snapshot][-MAX_HISTORY:]
            st.save_state(self.history_path, self.history)
        return self._result(turn.messages, paused=outcome == PAUSE)

    def _result(self, messages: list[str], paused: bool) -> WorkflowResult:
        state = self._started()
        return WorkflowResult(messages=messages, status=state["status"], awaiting_input=paused, state=state)
