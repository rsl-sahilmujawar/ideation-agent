"""Business Goals: render rules and the workflow through approval, rejection and resume."""

import pytest

from ideation_agent.artifacts.business_goals.spec import (
    QUESTION_BANK,
    SPEC,
    BusinessGoalItem,
    BusinessGoalsDraft,
    render_artifact,
    render_body,
)
from ideation_agent.core import state as st
from ideation_agent.core.agent import ImprovementInterpretation
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeBusinessGoalsAnalyst, answered, extraction, improvement


def _draft(**kwargs) -> dict:
    base = {"overview": "", "goals": [], "constraints": [], "assumptions": []}
    base.update(kwargs)
    return base


def _goal(**kwargs) -> dict:
    return BusinessGoalItem(**{"name": "Faster parking", **kwargs}).model_dump()


def _state(answers: dict[str, str], draft: dict, initial: str = "Campus parking for students.") -> dict:
    s = st.new_state(SPEC)
    s["workflow"]["initial_description"] = initial
    for qid, text in answers.items():
        st.set_answer(s, qid, text, st.ANSWERED)
    s["draft"] = draft
    return s


# ---------------------------------------------------------------- spec and rendering


def test_spec_has_eight_questions_with_stable_ids():
    assert [q.id for q in QUESTION_BANK] == [
        "goals-outcomes",
        "goals-justification",
        "goals-audience",
        "goals-priority",
        "goals-metrics",
        "goals-timeline",
        "goals-dependencies",
        "goals-constraints",
    ]


def test_render_refuses_without_goals():
    with pytest.raises(ValueError):
        render_body(st.new_state(SPEC))
    with pytest.raises(ValueError):
        render_body(_state({}, _draft(overview="x")))


def test_goal_with_high_priority_is_primary_and_others_secondary():
    body = render_body(
        _state(
            {},
            _draft(
                goals=[
                    _goal(name="Cut search time", priority="High"),
                    _goal(name="Improve reporting", priority="Low"),
                ]
            ),
        )
    )
    primary, secondary = body.split("## Secondary Business Goals")
    assert "**Cut search time**" in primary.split("## Primary Business Goals")[1]
    assert "**Improve reporting**" in secondary


def test_all_goals_are_primary_when_none_is_high_priority_is_not_split():
    body = render_body(_state({}, _draft(goals=[_goal(name="Only goal", priority="Medium")])))
    assert "## Secondary Business Goals" not in body
    assert "**Only goal**" in body


def test_supplied_number_in_a_metric_is_not_marked():
    body = render_body(
        _state(
            {"goals-metrics": "Under 5 minutes per day"},
            _draft(goals=[_goal(success_metrics=["Under 5 minutes per day"])]),
        )
    )
    assert "Under 5 minutes per day" in body
    assert "[UNVERIFIED]" not in body


def test_number_not_in_answers_is_marked_unverified():
    body = render_body(
        _state({"goals-metrics": "Fewer complaints"}, _draft(goals=[_goal(success_metrics=["10000 active users"])]))
    )
    assert "10000 active users [UNVERIFIED]" in body


def test_missing_fields_are_tbd_not_invented():
    body = render_body(_state({}, _draft(goals=[_goal()])))
    assert "- **Success metrics / KPIs:** [TBD]" in body
    assert "- **Target timeline:** [TBD]" in body
    assert "No success metrics were provided by the user." in body


def test_artifact_has_title_status_and_sections():
    out = render_artifact(_state({}, _draft(overview="Helps students park.", goals=[_goal()])))
    assert out.startswith("# Business Goals\n\nStatus: Approved")
    for heading in (
        "## Overview",
        "## Primary Business Goals",
        "## Goal Details",
        "## Business Success Metrics",
        "## Business Constraints and Assumptions",
    ):
        assert heading in out


def test_goal_details_use_the_goal_name_as_heading():
    out = render_artifact(_state({}, _draft(goals=[_goal(name="Cut search time")])))
    assert "### Cut search time" in out


# ---------------------------------------------------------------- workflow paths


def _analyst(**kwargs):
    return FakeBusinessGoalsAnalyst(
        extractions=[extraction([("goals-outcomes", "Cut search time for students")])],
        **kwargs,
    )


def _start(tmp_path, analyst):
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    wf.start()
    wf.submit("Cut search time for students who need campus parking")
    return wf


def test_full_flow_writes_business_goals_after_approval(tmp_path):
    analyst = _analyst(responses=[answered(f"a{i}") for i in range(7)], decisions=["approve"])
    wf = _start(tmp_path, analyst)
    for _ in range(7):
        wf.submit("reply")
    assert analyst.refine_calls == 1
    assert not (tmp_path / "ideation" / "business-goals.md").exists()

    result = wf.submit("Yes, these are the goals")
    assert result.status == "done"
    assert (tmp_path / "ideation" / "business-goals.md").read_text(encoding="utf-8").startswith("# Business Goals")


def test_rejection_asks_for_details_then_regenerates(tmp_path):
    analyst = _analyst(
        responses=[answered(f"a{i}") for i in range(7)],
        decisions=["reject"],
        improvements=[ImprovementInterpretation(status="no_details"), improvement([("goals-priority", "High")])],
    )
    wf = _start(tmp_path, analyst)
    for _ in range(7):
        wf.submit("reply")
    result = wf.submit("No, not quite")
    assert result.messages[-1] == "What would you like changed? Describe what is missing or incorrect."
    wf.submit("The first goal is high priority")
    assert analyst.refine_calls == 2
    assert st.question_entry(wf.state, "goals-priority")["answer"] == "High"
    assert not (tmp_path / "ideation" / "business-goals.md").exists()


def test_unknown_answer_is_not_asked_again(tmp_path):
    from tests.fakes import unknown

    analyst = _analyst(responses=[unknown()] + [answered(f"a{i}") for i in range(6)])
    wf = _start(tmp_path, analyst)
    wf.submit("I don't know")
    assert st.question_entry(wf.state, "goals-justification")["status"] == "unknown"
    assert wf.state["workflow"]["current_question"] == "goals-audience"
    assert analyst.asked_questions == ["goals-justification"]


def test_background_from_earlier_artifacts_reaches_the_analyst(tmp_path):
    analyst = _analyst(responses=[answered("x")])
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path, background="### Market Research\n\nStudents park.")
    wf.start()
    wf.submit("Campus parking for students")
    assert analyst.backgrounds and all(b == "### Market Research\n\nStudents park." for b in analyst.backgrounds)


def test_resume_mid_questions_keeps_answers(tmp_path):
    first = _analyst(responses=[answered("Students save time")])
    wf1 = _start(tmp_path, first)
    wf1.submit("Students save time")
    second = _analyst(responses=[answered("x")])
    wf2 = ArtifactWorkflow(SPEC, second, tmp_path)
    wf2.start()
    assert st.question_entry(wf2.state, "goals-outcomes")["answer"] == "Cut search time for students"
    assert st.question_entry(wf2.state, "goals-justification")["answer"] == "Students save time"
    wf2.submit("x")
    assert second.asked_questions == ["goals-audience"]
