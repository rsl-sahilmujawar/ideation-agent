"""Risk Assessment: render rules (ratings and mitigations only when the user gave them) and the workflow."""

import pytest

from ideation_agent.artifacts.risk_assessment.spec import (
    QUESTION_BANK,
    SPEC,
    RiskRegisterDraft,
    render_artifact,
    render_body,
)
from ideation_agent.core import state as st
from ideation_agent.core.agent import ImprovementInterpretation
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeAnalyst, answered, extraction, improvement


def _state(answers: dict[str, str], draft: dict) -> dict:
    s = st.new_state(SPEC)
    s["workflow"]["initial_description"] = "A campus parking initiative."
    for qid, text in answers.items():
        st.set_answer(s, qid, text, st.ANSWERED)
    s["draft"] = draft
    return s


def _risk(**kwargs) -> dict:
    base = {"id": "R-01", "description": "Council fines keep rising", "likelihood": "", "impact": "",
            "mitigation": "", "owner": ""}
    base.update(kwargs)
    return base


def _draft(risks=None, tolerance="", dependencies=None) -> dict:
    return {"risks": risks or [], "tolerance": tolerance, "dependencies": dependencies or []}


def test_spec_has_seven_questions_with_stable_ids():
    assert [q.id for q in QUESTION_BANK] == [
        "risk-known", "risk-likelihood", "risk-impact", "risk-mitigation",
        "risk-owners", "risk-dependencies", "risk-tolerance",
    ]


def test_model_rating_is_tbd_when_user_gave_no_likelihood():
    s = _state({"risk-known": "Fines"}, _draft([_risk(likelihood="High", impact="High")]))
    row = next(line for line in render_body(s).splitlines() if line.startswith("| R-01"))
    assert row.split("|")[3].strip() == "[TBD]"  # likelihood
    assert row.split("|")[4].strip() == "[TBD]"  # impact


def test_rating_is_shown_when_user_gave_it():
    s = _state({"risk-likelihood": "High", "risk-impact": "Medium"},
               _draft([_risk(likelihood="High", impact="Medium")]))
    row = next(line for line in render_body(s).splitlines() if line.startswith("| R-01"))
    assert row.split("|")[3].strip() == "High"
    assert row.split("|")[4].strip() == "Medium"


def test_invalid_rating_from_the_model_is_tbd_even_when_user_answered():
    s = _state({"risk-likelihood": "Very likely"}, _draft([_risk(likelihood="Certain")]))
    row = next(line for line in render_body(s).splitlines() if line.startswith("| R-01"))
    assert row.split("|")[3].strip() == "[TBD]"


def test_mitigation_and_owner_are_tbd_until_the_user_gives_them():
    s = _state({"risk-known": "Fines"}, _draft([_risk(mitigation="Add permits", owner="Facilities")]))
    row = next(line for line in render_body(s).splitlines() if line.startswith("| R-01"))
    assert row.split("|")[5].strip() == "[TBD]"
    assert row.split("|")[6].strip() == "[TBD]"


def test_user_given_mitigation_and_owner_are_shown():
    s = _state({"risk-mitigation": "Add permits", "risk-owners": "Facilities"},
               _draft([_risk(mitigation="Add permits", owner="Facilities")]))
    row = next(line for line in render_body(s).splitlines() if line.startswith("| R-01"))
    assert "Add permits" in row and "Facilities" in row


def test_not_known_reply_counts_as_no_rating():
    s = _state({"risk-likelihood": "Not yet known."}, _draft([_risk(likelihood="High")]))
    row = next(line for line in render_body(s).splitlines() if line.startswith("| R-01"))
    assert row.split("|")[3].strip() == "[TBD]"


def test_no_risks_is_reported_not_invented():
    body = render_body(_state({}, _draft()))
    assert "No risks were described by the user." in body


def test_tolerance_is_tbd_when_not_given_and_shown_when_given():
    assert "The user did not state an acceptable risk level." in render_body(_state({}, _draft()))
    body = render_body(_state({"risk-tolerance": "Pause if fines exceed budget"}, _draft()))
    assert "Pause if fines exceed budget" in body


def test_pipe_in_a_risk_description_is_escaped():
    s = _state({}, _draft([_risk(description="Fines | complaints")]))
    assert "Fines \\| complaints" in render_body(s)


def test_artifact_has_title_status_and_sections():
    out = render_artifact(_state({}, _draft([_risk()])))
    assert out.startswith("# Risk Assessment\n\nStatus: Approved")
    for heading in ("## Risk Register", "## Risk Tolerance", "## Dependencies"):
        assert heading in out


def test_render_refuses_without_a_draft():
    with pytest.raises(ValueError):
        render_body(st.new_state(SPEC))


# ---------------------------------------------------------------- workflow

def _analyst(**kwargs):
    class Analyst(FakeAnalyst):
        def refine(self, questions, background=None):
            self.refine_calls += 1
            return RiskRegisterDraft(risks=[{"id": "R-01", "description": "Council fines keep rising"}])

    return Analyst(
        extractions=[extraction([("risk-known", "Council fines keep rising")])],
        **kwargs,
    )


def _start(tmp_path, analyst):
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    wf.start()
    wf.submit("A campus parking initiative with fines")
    return wf


def test_full_flow_writes_risk_assessment_after_approval(tmp_path):
    analyst = _analyst(responses=[answered(f"a{i}") for i in range(6)], decisions=["approve"])
    wf = _start(tmp_path, analyst)
    for _ in range(6):
        wf.submit("reply")
    assert analyst.refine_calls == 1
    assert not (tmp_path / "ideation" / "risk-assessment.md").exists()
    result = wf.submit("Yes, that is accurate")
    assert result.status == "done"
    assert (tmp_path / "ideation" / "risk-assessment.md").read_text(encoding="utf-8").startswith("# Risk Assessment")


def test_rejection_asks_for_details_then_regenerates(tmp_path):
    from ideation_agent.core.agent import ImprovementInterpretation

    analyst = _analyst(
        responses=[answered(f"a{i}") for i in range(6)],
        decisions=["reject"],
        improvements=[ImprovementInterpretation(status="no_details"),
                      improvement([("risk-tolerance", "Pause above budget")])],
    )
    wf = _start(tmp_path, analyst)
    for _ in range(6):
        wf.submit("reply")
    result = wf.submit("Not right")
    assert result.messages[-1] == "What would you like changed? Describe what is missing or incorrect."
    wf.submit("Pause if it goes above budget")
    assert analyst.refine_calls == 2
    assert st.question_entry(wf.state, "risk-tolerance")["answer"] == "Pause above budget"
    assert not (tmp_path / "ideation" / "risk-assessment.md").exists()


def test_unknown_likelihood_is_not_asked_again(tmp_path):
    from tests.fakes import unknown

    analyst = _analyst(responses=[unknown()] + [answered(f"a{i}") for i in range(5)])
    wf = _start(tmp_path, analyst)
    wf.submit("I don't know")
    assert st.question_entry(wf.state, "risk-likelihood")["status"] == "unknown"
    assert analyst.asked_questions == ["risk-likelihood"]
