"""Integration tests against the configured Ollama model (real Strands agent, no mocks).

Run with:  ./.venv/bin/python -m pytest -m integration -s
Skipped automatically when Ollama is not reachable at OLLAMA_HOST / localhost:11434.
Model: IDEATION_MODEL env var, default llama3.1:latest.
"""

import os
import urllib.request

import pytest

from ideation_agent.artifacts.business_goals import SPEC as BG
from ideation_agent.artifacts.market_research.spec import SPEC as MR
from ideation_agent.artifacts.problem_statement.spec import SPEC as PS
from ideation_agent.artifacts.product_vision.spec import SPEC as PV
from ideation_agent.artifacts.risk_assessment.spec import SPEC as RA
from ideation_agent.core.agent import DEFAULT_HOST, DEFAULT_MODEL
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


PV_DESCRIPTION = "A product that helps students and staff find a legal parking space near the library quickly."

PV_REPLIES = {
    "vision-users": "Students and staff who commute by car.",
    "vision-value": "Less time searching for parking and fewer fines.",
    "vision-differentiator": "Not yet known.",
    "vision-success": "Not provided.",
    "vision-principles": "Keep it simple and fair.",
    "vision-boundaries": "Enforcing parking rules.",
    "vision-constraints": "Not yet known.",
}

BG_REPLIES = {
    "description": "Give students a reliable legal parking option near the library.",
    "business_justification": "Fewer fines and complaints for the university.",
    "expected_outcome": "Students park legally and complaints fall.",
    "target_audience": "Students and staff who commute by car.",
    "priority": "High",
    "success_metrics": "Not yet known.",
    "target_timeline": "Not yet known.",
    "dependencies": "None known.",
}

RA_DESCRIPTION = "The initiative may see fines rise, budget pressure, and low student take-up of the new process."

RA_REPLIES = {
    "risk-likelihood": "High for fines, medium for budget pressure.",
    "risk-impact": "High for fines, low for take-up.",
    "risk-mitigation": "Not yet known.",
    "risk-owners": "Facilities team.",
    "risk-dependencies": "Council enforcement policy.",
    "risk-tolerance": "Pause if fines rise above the current budget.",
}

DESCRIPTIONS = {PS.name: DESCRIPTION, MR.name: MARKET_DESCRIPTION, PV.name: PV_DESCRIPTION, RA.name: RA_DESCRIPTION}
REPLIES = {PS.name: PS_REPLIES, MR.name: MR_REPLIES, PV.name: PV_REPLIES, RA.name: RA_REPLIES}


def _agent_factory(stage):
    return stage.make_analyst(model_id=MODEL, host=HOST)


@requires_ollama
def test_extraction_returns_only_known_question_ids_and_finds_obvious_facts():
    agent = PS.make_analyst(model_id=MODEL, host=HOST)
    questions = [{"id": q.id, "question": q.question, "answer": None, "status": "pending"} for q in PS.questions]
    result = agent.extract_context(DESCRIPTION, questions, None)
    ids = {a.question_id for a in result.answers}
    assert ids <= set(PS.question_ids), f"model returned unknown ids: {ids - set(PS.question_ids)}"
    assert ids, "model extracted nothing from a clearly described problem"


@requires_ollama
def test_full_pipeline_all_three_stages_with_real_model(tmp_path):
    pipe = Pipeline(tmp_path, _agent_factory)
    result = pipe.start()
    result = pipe.submit(DESCRIPTION)

    clarifications: dict[str, int] = {}
    turns = 0
    while result.status != "done" and turns < 150:
        turns += 1
        wf = pipe.current
        resume_at = wf.state["workflow"]["resume_at"]
        if resume_at == "extract_problem_context":
            # A stage has just started (for example, after the previous one was approved and written).
            result = pipe.submit(DESCRIPTIONS[wf.spec.name])
            continue
        if resume_at == "request_approval":
            result = pipe.submit("Yes, that accurately describes it.")
            continue

        current = wf.state["workflow"]["current_question"]
        if isinstance(current, dict):
            # Business Goals asks about one field of one goal at a time.
            text = BG_REPLIES.get(current["field"], "I do not know.")
            result = pipe.submit(text)
            if wf.state["workflow"]["current_question"] == current and result.awaiting_input:
                clarifications[str(current)] = clarifications.get(str(current), 0) + 1
                print(f"[clarification on {current['field']}] {result.messages[-1]}")
            continue
        # After two clarifications on the same question, answer "I do not know". That is the designed exit.
        if clarifications.get(current, 0) >= 2:
            text = "I do not know."
        else:
            text = REPLIES[wf.spec.name].get(current, "I do not know.")
        result = pipe.submit(text)
        if wf.state["workflow"]["current_question"] == current and result.awaiting_input:
            clarifications[current] = clarifications.get(current, 0) + 1
            print(f"[clarification on {current}] {result.messages[-1]}")

    assert result.status == "done", f"pipeline did not finish; last messages: {result.messages}"

    for name, heading in (("problem-statement", "# Problem Statement"),
                          ("market-research", "# Market Research"),
                          ("business-goals", "# Business Goals"),
                          ("product-vision", "# Product Vision"),
                          ("risk-assessment", "# Risk Assessment")):
        path = tmp_path / "ideation" / f"{name}.md"
        assert path.is_file(), f"{name}.md was not written"
        text = path.read_text(encoding="utf-8")
        assert text.startswith(heading) and "Status: Approved" in text
        print(f"\n--- {name}.md ---\n" + text)
