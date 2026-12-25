"""Product Vision: render rules and the workflow through approval, rejection and overwrite."""

import pytest

from ideation_agent.artifacts.product_vision.spec import (
    QUESTION_BANK,
    SPEC,
    ProductVisionDraft,
    render_artifact,
    render_body,
)
from ideation_agent.core import state as st
from ideation_agent.core.agent import ImprovementInterpretation
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeProductVisionAnalyst, answered, extraction, improvement


def _state(answers: dict[str, str], draft: dict, initial: str = "A product for campus parking.") -> dict:
    s = st.new_state(SPEC)
    s["workflow"]["initial_description"] = initial
    for qid, text in answers.items():
        st.set_answer(s, qid, text, st.ANSWERED)
    s["draft"] = draft
    return s


def _draft(**kwargs) -> dict:
    base = {
        "vision": "",
        "target_users": [],
        "value": [],
        "differentiators": [],
        "success_measures": [],
        "principles": [],
        "out_of_scope": [],
        "constraints": [],
    }
    base.update(kwargs)
    return base


def test_spec_has_eight_questions_with_stable_ids():
    assert [q.id for q in QUESTION_BANK] == [
        "vision-purpose",
        "vision-users",
        "vision-value",
        "vision-differentiator",
        "vision-success",
        "vision-principles",
        "vision-boundaries",
        "vision-constraints",
    ]


def test_unsupplied_number_in_success_measure_is_marked_unverified():
    body = render_body(
        _state({"vision-purpose": "Help students park"}, _draft(success_measures=["10000 active users"]))
    )
    assert "10000 active users [UNVERIFIED]" in body


def test_supplied_number_in_success_measure_is_not_marked():
    body = render_body(
        _state(
            {"vision-success": "10000 active users in 3 years"},
            _draft(success_measures=["10000 active users in 3 years"]),
        )
    )
    assert "- 10000 active users in 3 years" in body
    assert "[UNVERIFIED]" not in body


def test_missing_vision_is_tbd_not_invented():
    body = render_body(_state({}, _draft()))
    assert "[TBD] The user did not describe the product's purpose." in body


def test_not_known_reply_is_treated_as_no_differentiator():
    body = render_body(
        _state({"vision-differentiator": "Not yet known."}, _draft(differentiators=["Cheaper than the car park"]))
    )
    assert "[TBD] The user did not describe a differentiator." in body
    assert "Cheaper than the car park" not in body


def test_user_supplied_differentiator_is_rendered():
    body = render_body(
        _state(
            {"vision-differentiator": "Cheaper than the car park"},
            _draft(differentiators=["Cheaper than the car park"]),
        )
    )
    assert "- Cheaper than the car park" in body


def test_artifact_has_title_status_and_sections():
    out = render_artifact(_state({}, _draft(vision="Helps students park.")))
    assert out.startswith("# Product Vision\n\nStatus: Approved")
    for heading in (
        "## Vision",
        "## Target Users and Value",
        "## Differentiation",
        "## Success Measures",
        "## Guiding Principles",
        "## Boundaries and Constraints",
    ):
        assert heading in out


def test_render_refuses_without_a_draft():
    with pytest.raises(ValueError):
        render_body(st.new_state(SPEC))


# ---------------------------------------------------------------- workflow paths


def _analyst(**kwargs):
    return FakeProductVisionAnalyst(
        extractions=[extraction([("vision-purpose", "Help students find parking")])],
        **kwargs,
    )


def _start(tmp_path, analyst):
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    wf.start()
    wf.submit("A product that helps students find parking")
    return wf


def test_full_flow_writes_product_vision_after_approval(tmp_path):
    analyst = _analyst(responses=[answered(f"a{i}") for i in range(7)], decisions=["approve"])
    wf = _start(tmp_path, analyst)
    for _ in range(7):
        wf.submit("reply")
    assert analyst.refine_calls == 1
    assert not (tmp_path / "ideation" / "product-vision.md").exists()

    result = wf.submit("Yes, that describes it")
    assert result.status == "done"
    assert (tmp_path / "ideation" / "product-vision.md").read_text(encoding="utf-8").startswith("# Product Vision")


def test_rejection_asks_for_details_then_regenerates(tmp_path):
    analyst = _analyst(
        responses=[answered(f"a{i}") for i in range(7)],
        decisions=["reject"],
        improvements=[
            ImprovementInterpretation(status="no_details"),
            improvement([("vision-principles", "Privacy first")]),
        ],
    )
    wf = _start(tmp_path, analyst)
    for _ in range(7):
        wf.submit("reply")
    result = wf.submit("No, not quite")
    assert result.messages[-1] == "What would you like changed? Describe what is missing or incorrect."
    wf.submit("Privacy should guide it")
    assert analyst.refine_calls == 2
    assert st.question_entry(wf.state, "vision-principles")["answer"] == "Privacy first"
    assert not (tmp_path / "ideation" / "product-vision.md").exists()


def test_unknown_answer_is_not_asked_again(tmp_path):
    from tests.fakes import unknown

    analyst = _analyst(responses=[unknown()] + [answered(f"a{i}") for i in range(6)])
    wf = _start(tmp_path, analyst)
    wf.submit("I don't know")
    assert st.question_entry(wf.state, "vision-users")["status"] == "unknown"
    assert wf.state["workflow"]["current_question"] == "vision-value"
    assert analyst.asked_questions == ["vision-users"]


def test_resume_mid_questions_keeps_answers(tmp_path):
    first = _analyst(responses=[answered("Students")])
    wf1 = _start(tmp_path, first)
    wf1.submit("Students")
    second = _analyst(responses=[answered("x")])
    wf2 = ArtifactWorkflow(SPEC, second, tmp_path)
    wf2.start()
    assert st.question_entry(wf2.state, "vision-purpose")["answer"] == "Help students find parking"
    assert st.question_entry(wf2.state, "vision-users")["answer"] == "Students"
    wf2.submit("x")
    assert second.asked_questions == ["vision-value"]
