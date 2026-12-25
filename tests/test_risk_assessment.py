"""Risk Assessment: rating rules, rendering and the workflow through approval."""

import pytest

from ideation_agent.artifacts.risk_assessment.spec import (
    QUESTION_BANK,
    SPEC,
    RiskAssessmentDraft,
    RiskItem,
    rating,
    render_artifact,
    render_body,
)
from ideation_agent.core import state as st
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeRiskAssessmentAnalyst, answered, extraction


def _risk(**kwargs) -> dict:
    return RiskItem(**{"description": "Students do not adopt the tool.", **kwargs}).model_dump()


def _state(draft: dict) -> dict:
    s = st.new_state(SPEC)
    s["draft"] = draft
    return s


def _draft(**kwargs) -> dict:
    base = {"summary": "", "risks": [], "assumptions": [], "open_items": []}
    base.update(kwargs)
    return base


def test_spec_has_seven_questions_with_stable_ids():
    assert [q.id for q in QUESTION_BANK] == [
        "risk-threats",
        "risk-likelihood",
        "risk-impact",
        "risk-mitigation",
        "risk-owner",
        "risk-triggers",
        "risk-assumptions",
    ]
    assert SPEC.filename == "risk-assessment.md"


@pytest.mark.parametrize(
    "likelihood, impact, expected",
    [
        ("High", "High", "High"),
        ("High", "Medium", "High"),
        ("Medium", "Medium", "Medium"),
        ("Low", "High", "Medium"),
        ("Low", "Low", "Low"),
        ("Unknown", "High", "Unrated"),
        ("High", "Unknown", "Unrated"),
    ],
)
def test_rating_comes_from_likelihood_and_impact(likelihood, impact, expected):
    assert rating(likelihood, impact) == expected


def test_render_refuses_without_risks():
    with pytest.raises(ValueError):
        render_body(st.new_state(SPEC))
    with pytest.raises(ValueError):
        render_body(_state(_draft(summary="No risks named.")))


def test_register_row_has_computed_rating_and_unknown_is_not_invented():
    body = render_body(_state(_draft(risks=[_risk(likelihood="High", impact="Medium")])))
    assert "| R01 | Other | Students do not adopt the tool. | High | Medium | High |" in body


def test_unstated_likelihood_is_unknown_and_unrated():
    body = render_body(_state(_draft(risks=[_risk()])))
    assert "| Unknown | Unknown | Unrated |" in body


def test_pipe_in_risk_text_does_not_break_the_table():
    body = render_body(_state(_draft(risks=[_risk(description="Cost | budget overrun")])))
    assert "Cost \\| budget overrun" in body


def test_missing_fields_are_tbd_not_invented():
    body = render_body(_state(_draft(risks=[_risk()])))
    assert "- **Mitigation:** TBD" in body
    assert "- **Owner:** TBD" in body
    assert "- **Early warning signs:** TBD" in body


def test_empty_assumptions_and_open_items_say_none_identified():
    body = render_body(_state(_draft(risks=[_risk()])))
    assert "## Assumptions the Risks Depend On\n\n- None identified" in body
    assert "## Open Items\n\n- None identified" in body


def test_artifact_has_title_status_and_sections():
    out = render_artifact(_state(_draft(summary="Adoption is the main risk.", risks=[_risk()])))
    assert out.startswith("# Risk Assessment\n\nStatus: Approved")
    for heading in ("## Summary", "## Risk Register", "## Risk Details"):
        assert heading in out


def test_full_flow_writes_risk_assessment_after_approval(tmp_path):
    analyst = FakeRiskAssessmentAnalyst(
        extractions=[extraction([("risk-threats", "Students may not adopt it")])],
        responses=[answered(f"a{i}") for i in range(6)],
        decisions=["approve"],
    )
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    wf.start()
    wf.submit("Adoption is my main worry: students may not adopt it")
    for _ in range(6):
        wf.submit("reply")
    assert analyst.refine_calls == 1
    assert not (tmp_path / "ideation" / "risk-assessment.md").exists()

    result = wf.submit("Yes, that describes the risks")
    assert result.status == "done"
    assert (tmp_path / "ideation" / "risk-assessment.md").read_text(encoding="utf-8").startswith("# Risk Assessment")
