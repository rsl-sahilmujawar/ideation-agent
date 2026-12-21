"""Integration tests against the configured Ollama model (real Strands agent, no mocks).

Run with:  python -m pytest -m integration -s
Skipped automatically when Ollama is not reachable at OLLAMA_HOST / localhost:11434.
Model: IDEATION_MODEL env var, default llama3.1:latest.
"""

import os
import urllib.request

import pytest

from ideation_agent.agent import DEFAULT_HOST, DEFAULT_MODEL, StrandsProblemStatementAgent
from ideation_agent.questions import QUESTION_IDS
from ideation_agent.workflow import ProblemStatementWorkflow

HOST = os.environ.get("OLLAMA_HOST", DEFAULT_HOST)
MODEL = os.environ.get("IDEATION_MODEL", DEFAULT_MODEL)

pytestmark = pytest.mark.integration


def _ollama_up() -> bool:
    try:
        urllib.request.urlopen(f"{HOST}/api/tags", timeout=3)
        return True
    except OSError:
        return False


requires_ollama = pytest.mark.skipif(not _ollama_up(), reason=f"Ollama not reachable at {HOST}")

DESCRIPTION = (
    "Students and staff park on the grass verge outside the main library every weekday morning "
    "because the official car park is full. The university has received complaints and parking fines "
    "from the council."
)


@requires_ollama
def test_extraction_returns_only_known_question_ids_and_finds_obvious_facts():
    agent = StrandsProblemStatementAgent(model_id=MODEL, host=HOST)
    questions = [
        {"id": q, "question": q, "answer": None, "status": "pending"} for q in QUESTION_IDS
    ]
    result = agent.extract_context(DESCRIPTION, questions)
    ids = {a.question_id for a in result.answers}
    assert ids <= set(QUESTION_IDS), f"model returned unknown ids: {ids - set(QUESTION_IDS)}"
    assert ids, "model extracted nothing from a clearly described problem"


@requires_ollama
def test_full_conversation_reaches_approved_artifact_with_real_model(tmp_path):
    agent = StrandsProblemStatementAgent(model_id=MODEL, host=HOST)
    wf = ProblemStatementWorkflow.for_project(tmp_path, agent)
    result = wf.start()
    result = wf.submit(DESCRIPTION)

    # Answer each remaining question with a plain, supported reply, then approve.
    replies = {
        "problem-context": "Every weekday morning, when the official car park is full.",
        "affected-users": "Students and staff who commute by car.",
        "user-pain-points": "They cannot find a legal space and receive fines.",
        "frequency": "Every weekday morning.",
        "business-impact": "Fines and complaints from the council.",
        "existing-practices": "Nothing formal; people park on the verge.",
        "existing-limitations": "The official car park has no spare capacity.",
        "consequences": "More fines and complaints.",
    }
    turns = 0
    clarifications: dict[str, int] = {}
    while result.status != "done" and turns < 40:
        if wf.state["workflow"]["resume_at"] == "request_approval":
            result = wf.submit("Yes, that accurately describes the problem.")
        else:
            current = wf.state["workflow"]["current_question"]
            # After two clarifications on the same question, reply that the answer is unknown.
            # That is the workflow's designed exit, and it keeps the test from looping forever.
            if clarifications.get(current, 0) >= 2:
                text = "I do not know."
            else:
                text = replies.get(current, "I do not know.")
            result = wf.submit(text)
            # Still on the same question after a reply means the workflow asked for clarification.
            if wf.state["workflow"]["current_question"] == current and result.awaiting_input:
                clarifications[current] = clarifications.get(current, 0) + 1
                print(f"[clarification on {current}] {result.messages[-1]}")
        turns += 1
    print("\n--- final statuses ---")
    for q in wf.state["questions"]:
        print(f"{q['id']}: {q['status']} -> {q['answer']}")

    assert result.status == "done", f"workflow did not finish; last messages: {result.messages}"
    artifact = tmp_path / "ideation" / "problem-statement.md"
    assert artifact.is_file()
    body = artifact.read_text(encoding="utf-8")
    assert body.startswith("# Problem Statement")
    assert "Status: Approved" in body
    assert "## Business Context" in body
    print("\n--- problem-statement.md ---\n" + body)
