"""Integration tests against the configured Ollama model (real Strands agent, no mocks).

Run with:  ./.venv/bin/python -m pytest -m integration -s
Skipped automatically when Ollama is not reachable at OLLAMA_HOST / localhost:11434.
Model: IDEATION_MODEL env var, default llama3.1:latest.
"""

import os
import urllib.request

import pytest

from ideation_agent.artifacts.market_research.spec import SPEC as MR
from ideation_agent.artifacts.feasibility_study.spec import SPEC as FS
from ideation_agent.artifacts.problem_statement.spec import SPEC as PS
from ideation_agent.core.agent import DEFAULT_HOST, DEFAULT_MODEL, StrandsArtifactAgent
from ideation_agent.pipeline import Pipeline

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

MARKET_DESCRIPTION = "Campus parking for students and staff who commute by car to the main library."
FEASIBILITY_DESCRIPTION = "Evaluate a campus parking application for students and staff."

PS_REPLIES = {
    "problem-context": "Every weekday morning, when the official car park is full.",
    "affected-users": "Students and staff who commute by car.",
    "user-pain-points": "They cannot find a legal space and receive fines.",
    "frequency": "Every weekday morning.",
    "business-impact": "Fines and complaints from the council.",
    "existing-practices": "Nothing formal; people park on the verge.",
    "existing-limitations": "The official car park has no spare capacity.",
    "consequences": "More fines and complaints.",
}

MR_REPLIES = {
    "target-users": "Students and staff who commute by car.",
    "user-jobs": "Find a legal parking space near the library.",
    "current-alternatives": "Park on the grass verge, or use the bus.",
    "competitors": "No named competitors.",
    "differentiation": "Not yet known.",
    "market-size": "Not provided.",
    "trends": "Not provided.",
    "sources": "Not provided.",
}

FS_REPLIES = {
    "technical-integration": "It must support the university SSO system.",
    "technical-capabilities": "The solution needs secure data storage and the ability to scale during term time.",
    "operational-processes": "Campus parking staff would need a simple approval and maintenance workflow.",
    "operational-resources": "The university IT team will operate and maintain the service.",
    "financial-budget": "No budget has been confirmed.",
    "financial-benefits": "Expected benefits include fewer fines and less staff time spent handling complaints.",
    "legal-regulatory": "Data protection and university retention requirements require review.",
    "legal-data": "The solution may store names and vehicle records.",
    "schedule-timeline": "No target launch date has been confirmed.",
    "schedule-dependencies": "The university SSO integration is an external dependency.",
    "market-demand": "Students and staff currently face limited parking capacity.",
    "market-alignment": "The goal is to improve reliable access to parking information and reduce operating complaints.",
}


def _agent_factory(spec):
    return StrandsArtifactAgent(spec, model_id=MODEL, host=HOST)


@requires_ollama
def test_extraction_returns_only_known_question_ids_and_finds_obvious_facts():
    agent = StrandsArtifactAgent(PS, model_id=MODEL, host=HOST)
    questions = [{"id": q.id, "question": q.question, "answer": None, "status": "pending"} for q in PS.questions]
    result = agent.extract_context(DESCRIPTION, questions, None)
    ids = {a.question_id for a in result.answers}
    assert ids <= set(PS.question_ids), f"model returned unknown ids: {ids - set(PS.question_ids)}"
    assert ids, "model extracted nothing from a clearly described problem"


@requires_ollama
def test_full_pipeline_problem_statement_market_research_feasibility_with_real_model(tmp_path):
    pipe = Pipeline(tmp_path, _agent_factory)
    result = pipe.start()
    result = pipe.submit(DESCRIPTION)

    clarifications: dict[str, int] = {}
    turns = 0
    while result.status != "done" and turns < 60:
        turns += 1
        wf = pipe.current
        resume_at = wf.state["workflow"]["resume_at"]
        if resume_at == "request_approval":
            result = pipe.submit("Yes, that accurately describes it.")
            if pipe.current is not None and pipe.current.spec.name == MR.name and pipe.current.state["workflow"]["resume_at"] == "extract_problem_context":
                result = pipe.submit(MARKET_DESCRIPTION)
            if pipe.current is not None and pipe.current.spec.name == FS.name and pipe.current.state["workflow"]["resume_at"] == "extract_problem_context":
                result = pipe.submit(FEASIBILITY_DESCRIPTION)
            continue

        current = wf.state["workflow"]["current_question"]
        replies = PS_REPLIES if wf.spec.name == PS.name else MR_REPLIES if wf.spec.name == MR.name else FS_REPLIES
        # After two clarifications on the same question, answer "I do not know". That is the designed exit.
        if clarifications.get(current, 0) >= 2:
            text = "I do not know."
        else:
            text = replies.get(current, "I do not know.")
        result = pipe.submit(text)
        if wf.state["workflow"]["current_question"] == current and result.awaiting_input:
            clarifications[current] = clarifications.get(current, 0) + 1
            print(f"[clarification on {current}] {result.messages[-1]}")

    assert result.status == "done", f"pipeline did not finish; last messages: {result.messages}"

    ps_file = tmp_path / "ideation" / "problem-statement.md"
    mr_file = tmp_path / "ideation" / "market-research.md"
    fs_file = tmp_path / "ideation" / "feasibility-study.md"
    assert ps_file.is_file() and mr_file.is_file() and fs_file.is_file()

    ps_text = ps_file.read_text(encoding="utf-8")
    assert ps_text.startswith("# Problem Statement") and "Status: Approved" in ps_text
    mr_text = mr_file.read_text(encoding="utf-8")
    assert mr_text.startswith("# Market Research") and "Status: Approved" in mr_text
    fs_text = fs_file.read_text(encoding="utf-8")
    assert fs_text.startswith("# Feasibility Study") and "Status: Approved" in fs_text
    print("\n--- problem-statement.md ---\n" + ps_text)
    print("\n--- market-research.md ---\n" + mr_text)
    print("\n--- feasibility-study.md ---\n" + fs_text)
