import pytest

from ideation_agent.artifacts.proof_of_concept.spec import (
    SPEC,
    QUESTION_BANK,
    PoCAssumption,
    PoCExperiment,
    ProofOfConceptDraft,
    render_artifact,
    render_preview,
)
from ideation_agent.core import state as st
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakePoCAnalyst, answered, extraction


def test_spec_contains_context_aware_validation_questions():
    ids = [question.id for question in QUESTION_BANK]
    assert len(ids) == 16
    assert "technical-validation" in ids
    assert "functional-validation" in ids
    assert "business-assumptions" in ids
    assert "integration-validation" in ids
    assert "performance-validation" in ids
    assert "experiment-priority" in ids


def test_renderer_refuses_without_draft():
    with pytest.raises(ValueError):
        render_artifact(st.new_state(SPEC))


def test_renderer_contains_required_poc_sections_and_pending_results():
    state = st.new_state(SPEC)
    state["draft"] = ProofOfConceptDraft(
        executive_summary="Validate the highest-risk uncertainty.",
        assumptions=[
            PoCAssumption(
                assumption_id="assumption-1",
                description="The workflow can complete.",
                validation_priority="Critical",
            )
        ],
        experiments=[
            PoCExperiment(
                experiment_id="experiment-1",
                name="Critical workflow test",
                execution_status="Proposed",
            )
        ],
        overall_recommendation="Insufficient evidence",
    ).model_dump()

    output = render_artifact(state)

    assert output.startswith("# Proof of Concept\n\nStatus: Approved")
    for heading in (
        "## 3. PoC Objectives",
        "## 4. Key Assumptions and Hypotheses",
        "## 5. PoC Scope",
        "## 6. Proposed Experiments",
        "## 10. Execution Results",
        "## 12. Open Questions and Information Gaps",
        "## 13. Overall PoC Assessment",
    ):
        assert heading in output
    assert "Execution status:** Proposed" in output
    assert "Observed results:** Pending" in output


def test_preview_uses_executive_summary():
    state = st.new_state(SPEC)
    state["draft"] = {"executive_summary": "A limited PoC is proposed."}
    assert render_preview(state) == "A limited PoC is proposed."


def test_workflow_writes_poc_only_after_approval(tmp_path):
    analyst = FakePoCAnalyst(
        extractions=[extraction([("poc-objective", "Validate critical workflow")])],
        responses=[answered(f"answered reply {i}") for i in range(15)],
        decisions=["approve"],
    )
    workflow = ArtifactWorkflow(SPEC, analyst, tmp_path)
    workflow.start()
    workflow.submit("The proposed solution must validate a critical workflow")
    for _ in range(15):
        workflow.submit("reply")

    assert analyst.refine_calls == 1
    assert not (tmp_path / "ideation" / "proof-of-concept.md").exists()

    result = workflow.submit("Yes, approve")
    assert result.status == "done"
    output = (tmp_path / "ideation" / "proof-of-concept.md").read_text()
    assert output.startswith("# Proof of Concept")
    assert "Status: Approved" in output


def test_no_execution_result_is_fabricated(tmp_path):
    analyst = FakePoCAnalyst(
        extractions=[extraction([("poc-objective", "Validate the critical workflow")])],
        responses=[answered("A planned test") for _ in range(15)],
        decisions=["approve"],
    )
    workflow = ArtifactWorkflow(SPEC, analyst, tmp_path)
    workflow.start()
    workflow.submit("Build a limited demonstration to validate the critical workflow")
    for _ in range(15):
        workflow.submit("reply")
    workflow.submit("approve")

    draft = workflow.state["draft"]
    experiment = draft["experiments"][0]
    assert experiment["execution_status"] == "Proposed"
    assert experiment["observed_results"] == "Pending"
    assert experiment["evidence"] == []


def test_poc_resume_preserves_saved_state(tmp_path):
    analyst = FakePoCAnalyst(
        extractions=[extraction([("poc-objective", "Validate critical workflow")])],
        responses=[answered("A documented answer")],
    )
    workflow = ArtifactWorkflow(SPEC, analyst, tmp_path)
    workflow.start()
    workflow.submit("Build a limited proof of concept to validate the critical workflow")
    workflow.submit("The critical workflow must complete")

    resumed = ArtifactWorkflow(SPEC, FakePoCAnalyst(), tmp_path)
    result = resumed.start()

    assert result.awaiting_input
    assert resumed.state["workflow"]["resume_at"] == "process_user_response"
    assert st.question_entry(resumed.state, "poc-objective")["answer"] == "Validate critical workflow"
