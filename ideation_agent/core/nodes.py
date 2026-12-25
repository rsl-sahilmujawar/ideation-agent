"""The workflow's nodes, and the graph that joins them. One set of nodes runs every artifact; the spec supplies
questions, prompts and rendering.

Nodes decide every transition. The agent returns validated structured results only.
Persistence and resume live in `workflow.ArtifactWorkflow`.

Node names are saved in state files as the place to resume, so renaming one breaks projects in progress.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path

from . import state as st
from .analyst import ArtifactAnalyst, QuestionAnswer
from .errors import AnalystError
from .graph import END, StateGraph, Turn
from .grounding import is_grounded, is_non_answer
from .messages import Notice
from .spec import ArtifactSpec, State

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
PREFILL_INTRO = "I filled in these answers from your earlier approved documents:"
PREFILL_QUESTION = "Reply 'ok' to keep them, 'ask me' to answer these questions yourself, or tell me what to change."
MIN_QUOTE_CHARS = 12  # a shorter "quote" matches too easily to prove anything
MAX_QUOTE_SHOWN = 160


# ---------------------------------------------------------------- helpers


@dataclass(kw_only=True)
class ArtifactTurn(Turn):
    """One turn of an artifact's conversation: the inputs its nodes read, and what they hand to each other."""

    spec: ArtifactSpec
    analyst: ArtifactAnalyst
    output_path: Path
    # Full text of the earlier approved artifacts. For calls that write or quote: drafting and pre-filling.
    background: str | None = None
    # Short form of the same: earlier questions and the user's answers. For calls that only interpret a reply.
    digest: str | None = None
    updates: list[State] = field(default_factory=list)  # validated answers waiting for update_question_answers
    overwrite: bool = False  # whether those may replace answers already given

    @property
    def reply_context(self) -> str | None:
        return self.digest or self.background

    def reply(self) -> str | None:
        """Take the user's text, trimmed. None if there is none or it is blank."""
        return (self.consume() or "").strip() or None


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


def _supported(turn: ArtifactTurn, qid: str, answer: str | None, source: str) -> bool:
    """A model-written answer is kept only if it is a real answer and adds nothing beyond `source`."""
    if not answer or not answer.strip() or is_non_answer(answer):
        return False
    return is_grounded(answer, source, st.question_entry(turn.state, qid)["question"])


def _valid_id(turn: ArtifactTurn, qid: str) -> bool:
    return qid in turn.spec.question_ids


def _answers(items: list[QuestionAnswer], allowed: Collection[str]) -> list[State]:
    """Model results as updates: known questions only, and never an empty answer."""
    return [
        {"id": item.question_id, "answer": item.answer.strip(), "status": st.ANSWERED}
        for item in items
        if item.question_id in allowed and item.answer.strip()
    ]


def _apply_updates(turn: ArtifactTurn) -> None:
    """Write the waiting updates. Never touches an answered question unless `overwrite` is set."""
    updates, turn.updates = turn.updates, []
    for upd in updates:
        entry = st.question_entry(turn.state, upd["id"])
        if entry["status"] == st.ANSWERED and not turn.overwrite:
            continue
        st.set_answer(turn.state, upd["id"], upd["answer"], upd["status"])


# ---------------------------------------------------------------- nodes


def initialize_artifact(turn: ArtifactTurn) -> str:
    """State is created by the caller. Show the first prompt and wait."""
    return turn.pause(NODE_EXTRACT, turn.state["workflow"]["prompt"])


def extract_problem_context(turn: ArtifactTurn) -> str:
    text = turn.reply()
    if text is None:
        return turn.pause(NODE_EXTRACT, "I did not receive a description. Please describe what you want to document.")
    description = text
    turn.state["workflow"]["initial_description"] = description
    result = turn.analyst.extract_context(description, st.answer_summary(turn.state), turn.reply_context)
    # Keep only answers the description supports. A dropped answer is simply asked as a question.
    turn.updates = [
        {"id": a.question_id, "answer": a.answer.strip(), "status": st.ANSWERED}
        for a in result.answers
        if _valid_id(turn, a.question_id) and _supported(turn, a.question_id, a.answer, description)
    ]
    turn.overwrite = False
    return NODE_PREFILL


def prefill_from_background(turn: ArtifactTurn) -> str:
    """Apply what the description answered, then offer answers from earlier approved artifacts.

    Each offered answer must come with a quote that really occurs in the background; the rest are dropped.
    Offered answers are stored as answered, so they are not asked, but the user confirms them first."""
    _apply_updates(turn)
    background = turn.background
    pending = st.pending_question_ids(turn.state)
    if not (turn.spec.prefill_from_background and background and pending):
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


def _clear_prefill(turn: ArtifactTurn) -> None:
    turn.state["workflow"]["prefilled"] = []
    turn.state["workflow"]["prefill_quotes"] = {}


def _prefill_prompt(turn: ArtifactTurn, qids: list[str]) -> str:
    """Each offered answer with the words it rests on, so the user can see when the model stretched them."""
    quotes = turn.state["workflow"].get("prefill_quotes") or {}
    lines = [PREFILL_INTRO, ""]
    for n, qid in enumerate(qids, 1):
        entry = st.question_entry(turn.state, qid)
        lines.append(f"{n}. {entry['question']}\n   {entry['answer']}")
        if qid in quotes:
            quote = quotes[qid] if len(quotes[qid]) <= MAX_QUOTE_SHOWN else quotes[qid][: MAX_QUOTE_SHOWN - 1] + "…"
            lines.append(f"   Based on: “{quote}”")
    return "\n".join([*lines, "", PREFILL_QUESTION])


def confirm_prefilled_answers(turn: ArtifactTurn) -> str:
    text = turn.reply()
    offered: list[str] = turn.state["workflow"].get("prefilled") or []
    if text is None:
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
        st.answer_summary(turn.state), _prefill_prompt(turn, offered), text, turn.reply_context
    )
    updates = _answers(interp.updates, offered)
    if interp.status != "clear" or not updates:
        clarification = interp.clarification or PREFILL_QUESTION
        return turn.pause(NODE_CONFIRM_PREFILL, clarification)
    _clear_prefill(turn)
    turn.updates = updates
    turn.overwrite = True
    return NODE_UPDATE


def update_question_answers(turn: ArtifactTurn) -> str:
    _apply_updates(turn)
    return NODE_CHECK


def check_question_completeness(turn: ArtifactTurn) -> str:
    return NODE_ASK if st.pending_question_ids(turn.state) else NODE_REFINE


def ask_next_question(turn: ArtifactTurn) -> str:
    qid = st.pending_question_ids(turn.state)[0]
    question = st.question_entry(turn.state, qid)["question"]
    turn.state["workflow"]["current_question"] = qid
    return turn.pause(NODE_RESPONSE, question)


def process_user_response(turn: ArtifactTurn) -> str:
    text = turn.reply()
    qid = turn.state["workflow"]["current_question"]
    if qid is None:
        return NODE_CHECK
    entry = st.question_entry(turn.state, qid)
    if text is None:
        return turn.pause(NODE_RESPONSE, f"I did not catch an answer. {entry['question']}")

    interp = turn.analyst.interpret_response(entry, text, st.answer_summary(turn.state), turn.reply_context)
    status = interp.status
    if status == "answered" and not (interp.answer or "").strip():
        status = "ambiguous"
    if status == "ambiguous":
        clarification = interp.clarification or f"Could you tell me more? {entry['question']}"
        return turn.pause(NODE_RESPONSE, clarification)

    if status == "unknown":
        updates = [{"id": qid, "answer": st.UNKNOWN_ANSWER, "status": st.UNKNOWN}]
    else:
        updates = [{"id": qid, "answer": (interp.answer or "").strip(), "status": st.ANSWERED}]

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

    turn.updates = updates
    turn.overwrite = True
    turn.state["workflow"]["current_question"] = None
    return NODE_UPDATE


def refine_problem_statement(turn: ArtifactTurn) -> str:
    draft = turn.analyst.refine(st.answer_summary(turn.state), turn.background)
    turn.state["draft"] = draft.model_dump()
    try:
        turn.state["detail"] = turn.spec.render_preview(turn.state).strip()
    except ValueError as exc:  # the draft lacks what the document is about, such as a risk register with no risks
        raise AnalystError(f"The draft was incomplete ({exc}).") from exc
    turn.state["workflow"]["approved"] = False
    return NODE_APPROVAL


def request_approval(turn: ArtifactTurn) -> str:
    """Show the draft and wait. Approval is never assumed."""
    text = (turn.user_text or "").strip()
    if not text:
        prompt = f"{turn.state['detail']}\n\n{turn.spec.approval_question}"
        return turn.pause(NODE_APPROVAL, prompt)

    decision = "approve" if _is_affirmative(text) else turn.analyst.decide(turn.state["detail"], text).decision
    if decision == "approve":
        turn.consume()
        turn.state["workflow"]["approved"] = True
        return NODE_GENERATE
    # Improve or reject: keep the reply for process_improvements to read.
    return NODE_IMPROVE


def process_improvements(turn: ArtifactTurn) -> str:
    text = turn.reply()
    if text is None:
        return turn.pause(NODE_IMPROVE, IMPROVE_PROMPT)

    interp = turn.analyst.interpret_improvement(
        st.answer_summary(turn.state), turn.state["detail"], text, turn.reply_context
    )
    if interp.status != "clear":
        return turn.pause(NODE_IMPROVE, interp.clarification or IMPROVE_PROMPT)

    updates = _answers(interp.updates, turn.spec.question_ids)
    if not updates:
        return turn.pause(NODE_IMPROVE, interp.clarification or IMPROVE_PROMPT)

    turn.updates = updates
    turn.overwrite = True
    return NODE_UPDATE


def generate_artifact(turn: ArtifactTurn) -> str:
    if not turn.state["workflow"]["approved"]:
        raise RuntimeError("generate_artifact reached without explicit approval")
    path = turn.output_path
    if path.exists():
        # Never overwrite silently: ask, and act only on an explicit 'overwrite'.
        reply = turn.consume()
        if reply is None:
            return turn.pause(
                NODE_GENERATE,
                f"{path} already exists. Reply 'overwrite' to replace it, or 'cancel' to keep it.",
            )
        if reply.strip().lower() != "overwrite":
            turn.say(Notice("Not written. The existing file was kept and the workflow is still open."))
            return END

    st.write_text_atomic(path, turn.spec.render_artifact(turn.state))
    return NODE_COMPLETE


def complete_workflow(turn: ArtifactTurn) -> str:
    turn.state["status"] = st.DONE
    turn.state["workflow"]["resume_at"] = None
    turn.state["workflow"]["current_question"] = None
    turn.say(Notice(f"{turn.spec.title} approved. Written to {turn.output_path}"))
    return END


def build_graph() -> StateGraph[ArtifactTurn]:
    graph: StateGraph[ArtifactTurn] = StateGraph()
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
