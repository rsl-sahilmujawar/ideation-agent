"""Business Goals: render rules (TBD for unknown values, no invented goals) and the workflow through approval."""

import pytest

from ideation_agent.artifacts.business_goals.spec import (
    QUESTION_BANK,
    SPEC,
    BusinessGoalsDraft,
    render_artifact,
    render_body,
)
from ideation_agent.core import state as st
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeBusinessGoalsAnalyst, answered, extraction


def _state(draft: dict) -> dict:
    s = st.new_state(SPEC)
    s["draft"] = draft
    return s


def _goal(**kwargs) -> dict:
    base = {"name": "Reduce parking fines", "description": "Fewer fines for students.", "audience": "",
            "priority": "", "success_metrics": [], "timeline": "", "dependencies": []}
    base.update(kwargs)
    return base


# ---------------------------------------------------------------- render rules

def test_spec_has_eight_questions_with_stable_ids():
    assert [q.id for q in QUESTION_BANK] == [
        "goals-outcomes", "goals-audience", "goals-priority", "goals-success",
        "goals-timeline", "goals-dependencies", "goals-constraints", "goals-assumptions",
    ]


def test_missing_values_render_as_tbd_not_invented():
    body = render_body(_state({"goals": [_goal()], "constraints": [], "assumptions": []}))
    assert "- **Target timeline:** TBD" in body
    assert "- **Success metrics / KPIs:** TBD" in body
    assert "- **Target audience / stakeholders:** TBD" in body


def test_primary_and_secondary_goals_split_by_priority():
    body = render_body(_state({"goals": [_goal(name="A", priority="High"), _goal(name="B", priority="Low")],
                               "constraints": [], "assumptions": []}))
    primary, secondary = body.split("## 3. Secondary Business Goals")
    assert "goal-1: A" in primary
    assert "goal-2: B" in secondary


def test_no_goals_is_an_error_not_a_made_up_list():
    with pytest.raises(ValueError):
        render_body(_state({"goals": [], "constraints": [], "assumptions": []}))


def test_pipe_in_a_value_is_escaped():
    body = render_body(_state({"goals": [_goal(description="Fines | complaints")], "constraints": [], "assumptions": []}))
    assert "Fines \\| complaints" in body


def test_artifact_has_title_status_and_sections():
    out = render_artifact(_state({"goals": [_goal()], "constraints": [], "assumptions": []}))
    assert out.startswith("# Business Goals\n\nStatus: Approved")
    for heading in ("## 2. Primary Business Goals", "## 4. Goal Details", "## 6. Business Constraints and Assumptions"):
        assert heading in out


# ---------------------------------------------------------------- workflow

def _analyst(**kwargs):
    return FakeBusinessGoalsAnalyst(
        extractions=[extraction([("goals-outcomes", "Fewer parking fines")])],
        **kwargs,
    )


def _start(tmp_path, analyst):
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    wf.start()
    wf.submit("Students are fined for parking on the grass verge.")
    return wf


def test_full_flow_writes_business_goals_after_approval(tmp_path):
    replies = ["Students and staff", "Fewer fines is most important", "Not yet known.", "Not yet known.",
               "None known.", "No budget confirmed.", "Council keeps current enforcement."]
    analyst = _analyst(responses=[answered(r) for r in replies], decisions=["approve"])
    wf = _start(tmp_path, analyst)
    for _ in range(len(replies)):
        wf.submit("reply")
    assert not (tmp_path / "ideation" / "business-goals.md").exists()
    result = wf.submit("Yes, that accurately describes it.")
    assert result.status == "done"
    text = (tmp_path / "ideation" / "business-goals.md").read_text(encoding="utf-8")
    assert text.startswith("# Business Goals") and "Reduce parking fines" in text


def test_plain_yes_approves_without_asking_the_model(tmp_path):
    replies = ["Students", "Most important", "Not yet known.", "Not yet known.", "None", "None", "None"]
    analyst = _analyst(responses=[answered(r) for r in replies], decisions=[])
    wf = _start(tmp_path, analyst)
    for _ in range(len(replies)):
        wf.submit("reply")
    assert wf.submit("yes").status == "done"


def test_unknown_answer_is_stored_and_the_next_question_is_asked(tmp_path):
    from tests.fakes import unknown

    analyst = _analyst(responses=[unknown()])
    wf = _start(tmp_path, analyst)
    result = wf.submit("I do not know")
    assert st.question_entry(wf.state, "goals-audience")["status"] == st.UNKNOWN
    assert result.messages[-1] == QUESTION_BANK[2].question  # goals-priority is next
