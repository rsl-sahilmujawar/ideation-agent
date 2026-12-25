import pytest

from ideation_agent.artifacts.feasibility_study.spec import (
    QUESTION_BANK,
    SPEC,
    FeasibilityDraft,
    render_artifact,
    render_preview,
)
from ideation_agent.core import state as st
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import (
    FakeFeasibilityAnalyst,
    answered,
    extraction,
)


def test_spec_has_six_feasibility_dimensions_and_stable_questions():
    assert len(QUESTION_BANK) == 12
    ids = [question.id for question in QUESTION_BANK]
    assert ids[:2] == ["technical-integration", "technical-capabilities"]
    assert ids[-2:] == ["market-demand", "market-alignment"]
    assert SPEC.name == "feasibility-study"
    assert SPEC.filename == "feasibility-study.md"


def test_renderer_refuses_without_draft():
    with pytest.raises(ValueError):
        render_artifact(st.new_state(SPEC))


def test_renderer_contains_required_sections_and_approval_status():
    state = st.new_state(SPEC)
    state["draft"] = FeasibilityDraft(
        executive_summary="The initiative needs further validation.",
        overall_recommendation="Insufficient Information",
        overall_summary="Not enough evidence is available.",
    ).model_dump()

    output = render_artifact(state)

    assert output.startswith("# Feasibility Study\n\nStatus: Approved")
    for heading in (
        "## 3. Technical Feasibility",
        "## 4. Operational Feasibility",
        "## 5. Financial Feasibility",
        "## 6. Legal and Regulatory Feasibility",
        "## 7. Schedule Feasibility",
        "## 8. Market and Business Feasibility",
        "## 11. Overall Feasibility Assessment",
        "## 12. Open Questions and Information Gaps",
    ):
        assert heading in output
    assert "Insufficient Information" in output


def test_preview_uses_the_draft_summary():
    state = st.new_state(SPEC)
    state["draft"] = {"executive_summary": "The solution is not yet confirmed."}
    assert render_preview(state) == "The solution is not yet confirmed."


def test_an_extracted_unknown_is_asked_not_stored_as_an_answer(tmp_path):
    # The model often maps an unanswered question to "Unknown". Stored as an answer, that would hide the
    # question for good; instead it stays pending and is asked.
    analyst = FakeFeasibilityAnalyst(extractions=[extraction([("technical-integration", "Unknown")])])
    workflow = ArtifactWorkflow(SPEC, analyst, tmp_path)
    workflow.start()
    result = workflow.submit("The proposed solution tracks tasks")

    assert st.question_entry(workflow.state, "technical-integration")["status"] == "pending"
    assert workflow.state["workflow"]["current_question"] == "technical-integration"
    assert result.messages[-1] == st.question_entry(workflow.state, "technical-integration")["question"]


def test_workflow_writes_feasibility_artifact_after_approval(tmp_path):
    analyst = FakeFeasibilityAnalyst(
        extractions=[extraction([("technical-integration", "Existing SSO integration")])],
        responses=[answered(f"answered reply {i}") for i in range(11)],
        decisions=["approve"],
    )
    workflow = ArtifactWorkflow(SPEC, analyst, tmp_path)
    workflow.start()
    workflow.submit("A web task tracking solution with existing SSO integration")
    for _ in range(11):
        workflow.submit("reply")

    assert analyst.refine_calls == 1
    assert not (tmp_path / "ideation" / "feasibility-study.md").exists()

    result = workflow.submit("Yes, approve")
    assert result.status == "done"
    text = (tmp_path / "ideation" / "feasibility-study.md").read_text()
    assert text.startswith("# Feasibility Study")
    assert "Status: Approved" in text


def test_feasibility_resume_keeps_saved_state(tmp_path):
    analyst = FakeFeasibilityAnalyst(
        extractions=[extraction([("technical-integration", "Existing SSO integration")])],
        responses=[answered("Documented answer")],
    )
    workflow = ArtifactWorkflow(SPEC, analyst, tmp_path)
    workflow.start()
    workflow.submit("A web task tracking solution with existing SSO integration")
    workflow.submit("The SSO provider must be supported")

    resumed = ArtifactWorkflow(SPEC, FakeFeasibilityAnalyst(), tmp_path)
    result = resumed.start()

    assert result.awaiting_input
    assert resumed.state["workflow"]["resume_at"] == "process_user_response"
    assert st.question_entry(resumed.state, "technical-integration")["answer"] == "Existing SSO integration"
