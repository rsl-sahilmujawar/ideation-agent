"""Generic artifact workflow. One engine runs every artifact; the spec supplies questions,
prompts and rendering.

Nodes decide every transition. The agent returns validated structured results only.
Persistence and resume live in `ArtifactWorkflow`.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import state as st
from .agent import AnalystError, ArtifactAnalyst
from .grounding import is_grounded, is_non_answer
from .graph import END, PAUSE, StateGraph, Turn
from .spec import ArtifactSpec

NODE_INITIALIZE = "initialize_artifact"
NODE_EXTRACT = "extract_problem_context"
NODE_PREFILL = "prefill_from_background"
NODE_CONFIRM_PREFILL = "confirm_prefilled_answers"
NODE_UPDATE = "update_question_answers"
NODE_CHECK = "check_question_completeness"
NODE_ASK = "ask_next_question"
NODE_RESPONSE = "process_user_response"
NODE_REFINE = "refine_problem_statement"
NODE_APPROVAL = "request_approval"
NODE_IMPROVE = "process_improvements"
NODE_GENERATE = "generate_artifact"
NODE_COMPLETE = "complete_workflow"

IMPROVE_PROMPT = "What would you like changed? Describe what is missing or incorrect."
MODEL_ERROR_PREFIX = "Model error:"
PREFILL_INTRO = "I filled in these answers from your earlier approved documents:"
PREFILL_QUESTION = "Reply 'ok' to keep them, 'ask me' to answer these questions yourself, or tell me what to change."
MIN_QUOTE_CHARS = 12  # a shorter "quote" matches too easily to prove anything
MAX_QUOTE_SHOWN = 160
MAX_HISTORY = 30  # turns /back can undo, per artifact
# Notices from session commands. ui.is_notice recognises these prefixes.
SKIPPED_PREFIX = "Skipped:"
NOTHING_PREFIX = "Nothing to"
UNDONE_MESSAGE = "Undone. Back to the previous step."


# ---------------------------------------------------------------- helpers


def _spec(turn: Turn) -> ArtifactSpec:
    return turn.context["spec"]


def _background(turn: Turn) -> str | None:
    """Full text of the earlier approved artifacts. For calls that write or quote: drafting and pre-filling."""
    return turn.context.get("background")


def _digest(turn: Turn) -> str | None:
    """The short form of the same background: earlier stages' questions and the user's answers. For calls that
    only interpret a reply. Falls back to the full text when no digest was given."""
    return turn.context.get("digest") or turn.context.get("background")


def _is_blank(text: str | None) -> bool:
    return text is None or not text.strip()


# A plain yes is approval. It is decided here, not by the model, so a model that reads "yes"
# as a change request cannot keep the approval question open forever.
_AFFIRMATIVE = {
    "y",
    "yes",
    "yes.",
    "yeah",
    "yep",
    "ok",
    "okay",
    "approve",
    "approved",
    "accept",
    "looks good",
    "yes looks good",
    "yes that is accurate",
    "yes that's accurate",
    "that is accurate",
    "that's accurate",
    "that is correct",
    "that's correct",
    "correct",
    "accurate",
    "yes approve",
    "yes, approve",
}


def _is_affirmative(text: str) -> bool:
    normalized = " ".join(text.lower().split()).rstrip("!.")
    return normalized in _AFFIRMATIVE


# Replies that turn the pre-filled answers down, so their questions are asked as usual.
_DECLINE = {"no", "nope", "ask me", "ask me instead", "ask", "discard", "discard them", "none", "reject", "no thanks"}


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[*_`|>#\"“”'‘’]", " ", text).lower().split())


def _is_decline(text: str) -> bool:
    return _normalize(text).rstrip("!.") in _DECLINE


def _quoted_in(quote: str, background: str) -> bool:
    """True only if the quote really occurs in the background, ignoring case, spacing and Markdown marks."""
    q = _normalize(quote)
    return len(q) >= MIN_QUOTE_CHARS and q in _normalize(background)


def _supported(turn: Turn, qid: str, answer: str | None, source: str) -> bool:
    """A model-written answer is kept only if it is a real answer and adds nothing beyond `source`."""
    if _is_blank(answer) or is_non_answer(answer):
        return False
    return is_grounded(answer, source, st.question_entry(turn.state, qid)["question"])


def _valid_id(turn: Turn, qid: str) -> bool:
    return qid in _spec(turn).question_ids


def _apply_updates(turn: Turn, updates: list[dict], overwrite: bool) -> None:
    """Write validated updates. Never touches an answered question unless `overwrite` is set."""
    for upd in updates:
        entry = st.question_entry(turn.state, upd["id"])
        if entry["status"] == st.ANSWERED and not overwrite:
            continue
        st.set_answer(turn.state, upd["id"], upd["answer"], upd["status"])


# ---------------------------------------------------------------- nodes


def initialize_artifact(turn: Turn) -> str:
    """State is created by the caller. Show the first prompt and wait."""
    return turn.pause(NODE_EXTRACT, turn.state["workflow"]["prompt"])


def extract_problem_context(turn: Turn) -> str:
    text = turn.consume()
    if _is_blank(text):
        return turn.pause(NODE_EXTRACT, "I did not receive a description. Please describe what you want to document.")
    description = text.strip()
    turn.state["workflow"]["initial_description"] = description
    result = turn.analyst.extract_context(description, st.answer_summary(turn.state), _digest(turn))
    # Keep only answers the description supports. A dropped answer is simply asked as a question.
    turn.context["updates"] = [
        {"id": a.question_id, "answer": a.answer.strip(), "status": st.ANSWERED}
        for a in result.answers
        if _valid_id(turn, a.question_id) and _supported(turn, a.question_id, a.answer, description)
    ]
    turn.context["overwrite"] = False
    return NODE_PREFILL


def prefill_from_background(turn: Turn) -> str:
    """Apply what the description answered, then offer answers from earlier approved artifacts.

    Each offered answer must come with a quote that really occurs in the background; the rest are dropped.
    Offered answers are stored as answered, so they are not asked, but the user confirms them first."""
    _apply_updates(turn, turn.context.pop("updates", []), turn.context.get("overwrite", False))
    background = _background(turn)
    pending = st.pending_question_ids(turn.state)
    if not (_spec(turn).prefill_from_background and background and pending):
        return NODE_CHECK

    summary = [q for q in st.answer_summary(turn.state) if q["id"] in pending]
    result = turn.analyst.prefill(summary, background)
    offered: list[str] = []
    quotes: dict[str, str] = {}
    for item in result.answers:
        qid, answer = item.question_id, (item.answer or "").strip()
        if qid not in pending or qid in offered or not _quoted_in(item.quote or "", background):
            continue
        if not _supported(turn, qid, answer, item.quote):  # the answer may not say more than its quote
            continue
        st.set_answer(turn.state, qid, answer, st.ANSWERED)
        offered.append(qid)
        quotes[qid] = " ".join(item.quote.split())
    if not offered:
        return NODE_CHECK

    turn.state["workflow"]["prefilled"] = offered
    turn.state["workflow"]["prefill_quotes"] = quotes
    return turn.pause(NODE_CONFIRM_PREFILL, _prefill_prompt(turn, offered))


def _mark_unknown(state: dict, qid: str) -> None:
    st.set_answer(state, qid, st.UNKNOWN_ANSWER, st.UNKNOWN)
    state["workflow"]["current_question"] = None


def _clear_prefill(turn: Turn) -> None:
    turn.state["workflow"]["prefilled"] = []
    turn.state["workflow"]["prefill_quotes"] = {}


def _prefill_prompt(turn: Turn, qids: list[str]) -> str:
    """Each offered answer with the words it rests on, so the user can see when the model stretched them."""
    quotes = turn.state["workflow"].get("prefill_quotes") or {}
    lines = [PREFILL_INTRO, ""]
    for n, qid in enumerate(qids, 1):
        entry = st.question_entry(turn.state, qid)
        lines.append(f"{n}. {entry['question']}\n   {entry['answer']}")
        if qid in quotes:
            quote = quotes[qid] if len(quotes[qid]) <= MAX_QUOTE_SHOWN else quotes[qid][: MAX_QUOTE_SHOWN - 1] + "…"
            lines.append(f"   Based on: “{quote}”")
    return "\n".join(lines + ["", PREFILL_QUESTION])


def confirm_prefilled_answers(turn: Turn) -> str:
    text = turn.consume()
    offered: list[str] = turn.state["workflow"].get("prefilled") or []
    if _is_blank(text):
        return turn.pause(NODE_CONFIRM_PREFILL, _prefill_prompt(turn, offered))

    if _is_affirmative(text):
        _clear_prefill(turn)
        return NODE_CHECK
    if _is_decline(text):
        for qid in offered:
            st.set_answer(turn.state, qid, None, st.PENDING)
        _clear_prefill(turn)
        return NODE_CHECK

    # A change: map it onto the offered questions only. Offered answers it does not touch are kept.
    interp = turn.analyst.interpret_improvement(
        st.answer_summary(turn.state), _prefill_prompt(turn, offered), text.strip(), _digest(turn)
    )
    updates = [
        {"id": u.question_id, "answer": u.answer.strip(), "status": st.ANSWERED}
        for u in interp.updates
        if u.question_id in offered and not _is_blank(u.answer)
    ]
    if interp.status != "clear" or not updates:
        clarification = interp.clarification or PREFILL_QUESTION
        return turn.pause(NODE_CONFIRM_PREFILL, clarification)
    _clear_prefill(turn)
    turn.context["updates"] = updates
    turn.context["overwrite"] = True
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

    interp = turn.analyst.interpret_response(entry, text.strip(), st.answer_summary(turn.state), _digest(turn))
    status = interp.status
    if status == "answered" and _is_blank(interp.answer):
        status = "ambiguous"
    if status == "ambiguous":
        clarification = interp.clarification or f"Could you tell me more? {entry['question']}"
        return turn.pause(NODE_RESPONSE, clarification)

    if status == "unknown":
        updates = [{"id": qid, "answer": st.UNKNOWN_ANSWER, "status": st.UNKNOWN}]
    else:
        updates = [{"id": qid, "answer": interp.answer.strip(), "status": st.ANSWERED}]

    # Corrections apply only to questions that already have an answer. The user's own
    # correction may overwrite them; anything aimed at a pending question is ignored.
    for corr in interp.corrections:
        if not _valid_id(turn, corr.question_id) or corr.question_id == qid:
            continue
        if not _supported(turn, corr.question_id, corr.answer, text):
            continue
        if st.question_entry(turn.state, corr.question_id)["status"] == st.PENDING:
            continue
        updates.append({"id": corr.question_id, "answer": corr.answer.strip(), "status": st.ANSWERED})

    turn.context["updates"] = updates
    turn.context["overwrite"] = True
    turn.state["workflow"]["current_question"] = None
    return NODE_UPDATE


def refine_problem_statement(turn: Turn) -> str:
    draft = turn.analyst.refine(st.answer_summary(turn.state), _background(turn))
    turn.state["draft"] = draft.model_dump()
    turn.state["detail"] = _spec(turn).render_preview(turn.state).strip()
    turn.state["workflow"]["approved"] = False
    return NODE_APPROVAL


def request_approval(turn: Turn) -> str:
    """Show the draft and wait. Approval is never assumed."""
    text = turn.user_text
    if _is_blank(text):
        prompt = f"{turn.state['detail']}\n\n{_spec(turn).approval_question}"
        return turn.pause(NODE_APPROVAL, prompt)

    decision = "approve" if _is_affirmative(text) else turn.analyst.decide(turn.state["detail"], text.strip()).decision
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
        st.answer_summary(turn.state), turn.state["detail"], text.strip(), _digest(turn)
    )
    if interp.status != "clear":
        return turn.pause(NODE_IMPROVE, interp.clarification or IMPROVE_PROMPT)

    updates = [
        {"id": u.question_id, "answer": u.answer.strip(), "status": st.ANSWERED}
        for u in interp.updates
        if _valid_id(turn, u.question_id) and not _is_blank(u.answer)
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

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_spec(turn).render_artifact(turn.state), encoding="utf-8")
    turn.context["written"] = path
    return NODE_COMPLETE


def complete_workflow(turn: Turn) -> str:
    turn.state["status"] = st.DONE
    turn.state["workflow"]["resume_at"] = None
    turn.state["workflow"]["current_question"] = None
    turn.say(f"{_spec(turn).title} approved. Written to {turn.context['written']}")
    return END


def build_graph() -> StateGraph:
    graph = StateGraph()
    nodes = {
        NODE_INITIALIZE: initialize_artifact,
        NODE_EXTRACT: extract_problem_context,
        NODE_PREFILL: prefill_from_background,
        NODE_CONFIRM_PREFILL: confirm_prefilled_answers,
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
    ):
        self.spec = spec
        self.analyst = analyst
        self.background = background
        self.digest = digest
        self.state_path = project_dir / ".state" / f"{spec.name}.json"
        self.history_path = project_dir / ".state" / f"{spec.name}.history.json"
        self.output_path = project_dir / "ideation" / spec.filename
        self.graph = build_graph()
        self.state: dict | None = None
        self.history: list[dict] = []  # state before each recorded turn, oldest first; used by /back

    @property
    def done(self) -> bool:
        return self.state is not None and self.state["status"] == st.DONE

    def start(self) -> WorkflowResult:
        """Load saved state, or create it and show the first prompt."""
        self.state = st.load_state(self.state_path)
        self.history = st.load_state(self.history_path) or []
        if self.state is not None:
            return self._result([self.state["workflow"]["prompt"]], paused=self.state["status"] != st.DONE)
        self.state = st.new_state(self.spec)
        return self._run(NODE_INITIALIZE, None, record=False)

    def submit(self, text: str) -> WorkflowResult:
        if self.state is None:
            self.start()
        if self.done:
            return self._result([f"{self.spec.title} is already approved and written."], paused=False)
        return self._run(self.state["workflow"]["resume_at"], text)

    # ------------------------------------------------------------ session commands

    @property
    def current_question(self) -> str | None:
        """The question the user is being asked right now, if any."""
        wf = self.state["workflow"] if self.state else {}
        return wf.get("current_question") if wf.get("resume_at") == NODE_RESPONSE else None

    def skip(self) -> WorkflowResult:
        """/skip: record the current question as unknown and move on. At the opening prompt, skip the
        description and go straight to the questions."""
        if self.state is None:
            self.start()
        resume_at = self.state["workflow"]["resume_at"]
        qid = self.current_question
        if qid is not None:
            question = st.question_entry(self.state, qid)["question"]
            return self._run(
                NODE_CHECK, None, before=lambda s: _mark_unknown(s, qid), note=f"{SKIPPED_PREFIX} {question}"
            )
        if resume_at == NODE_EXTRACT and not self.done:
            return self._run(
                NODE_PREFILL, None, note=f"{SKIPPED_PREFIX} the description. I will ask each question in turn."
            )
        return self._result([f"{NOTHING_PREFIX} skip here. /skip works when I have asked you a question."], paused=True)

    def back(self) -> WorkflowResult | None:
        """/back: undo the last recorded turn and show its prompt again. None if there is nothing to undo."""
        if self.state is None:
            self.start()
        if not self.history:
            return None
        self.state = self.history.pop()
        st.save_state(self.state_path, self.state)
        st.save_state(self.history_path, self.history)
        return self._result([UNDONE_MESSAGE, self.state["workflow"]["prompt"]], paused=True)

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
        before: Callable[[dict], None] | None = None,
        note: str | None = None,
    ) -> WorkflowResult:
        """Run the graph from `start`. A recorded turn can be undone with /back.
        `before` changes the state first (inside the same undoable turn); `note` is shown first."""
        turn = Turn(state=self.state, analyst=self.analyst, user_text=text)
        turn.context.update(
            spec=self.spec,
            output_path=self.output_path,
            background=self.background,
            digest=self.digest,
        )
        # Nodes change state in place. Keep a copy so a failed model call leaves no half-applied turn.
        snapshot = copy.deepcopy(self.state)
        if note:
            turn.say(note)
        try:
            if before is not None:
                before(turn.state)
            outcome = self.graph.run(turn, start)
        except AnalystError as exc:
            self.state = snapshot
            message = (
                f"{MODEL_ERROR_PREFIX} {exc}\n"
                "Your last message was not used. Send it again to retry, or type /quit to stop (progress is kept)."
            )
            return self._result([message], paused=True)
        self.state = turn.state
        if outcome == END and self.state["status"] != st.DONE:
            # A cancelled overwrite leaves the artifact open at the approval point.
            self.state["workflow"]["resume_at"] = NODE_GENERATE if self.state["workflow"]["approved"] else NODE_APPROVAL
        st.save_state(self.state_path, self.state)
        if record:
            self.history = (self.history + [snapshot])[-MAX_HISTORY:]
            st.save_state(self.history_path, self.history)
        return self._result(turn.messages, paused=outcome == PAUSE)

    def _result(self, messages: list[str], paused: bool) -> WorkflowResult:
        return WorkflowResult(
            messages=messages,
            status=self.state["status"],
            awaiting_input=paused,
            state=self.state,
        )
