"""End-to-end chain: every stage in STAGES starts automatically when the previous one is written."""

from ideation_agent.artifacts import STAGES
from ideation_agent.background import full_text
from ideation_agent.pipeline import Pipeline
from tests.fakes import (
    FakeAnalyst,
    FakeBusinessGoalsAnalyst,
    FakeCodingStandardsAnalyst,
    FakeFeasibilityAnalyst,
    FakeHighLevelDesignAnalyst,
    FakeLowLevelDesignAnalyst,
    FakeMarketAnalyst,
    FakePoCAnalyst,
    FakeProductVisionAnalyst,
    FakeRiskAssessmentAnalyst,
    answered,
)

ANALYST_BY_STAGE = {
    "problem-statement": FakeAnalyst,
    "market-research": FakeMarketAnalyst,
    "business-goals": FakeBusinessGoalsAnalyst,
    "product-vision": FakeProductVisionAnalyst,
    "feasibility-study": FakeFeasibilityAnalyst,
    "risk-assessment": FakeRiskAssessmentAnalyst,
    "proof-of-concept": FakePoCAnalyst,
    "high-level-design": FakeHighLevelDesignAnalyst,
    "low-level-design": FakeLowLevelDesignAnalyst,
    "coding-standards": FakeCodingStandardsAnalyst,
}


class _EndlessReplies(list):
    """Every interpreted reply answers the current question, so each stage reaches its draft."""

    def pop(self, index=0):
        return answered("an answer")


def _analyst_for(spec):
    analyst = ANALYST_BY_STAGE[spec.name]()
    analyst.responses = _EndlessReplies()
    return analyst


def test_every_stage_has_an_analyst_mapping():
    assert [s.name for s in STAGES] == list(ANALYST_BY_STAGE)


def test_all_stages_chain_automatically_and_write_their_artifacts(tmp_path):
    pipe = Pipeline(tmp_path, _analyst_for)
    result = pipe.start()
    stages_seen = [result.stage]

    for _ in range(500):
        if result.status == "done":
            break
        at_approval = result.state is not None and result.state["workflow"]["resume_at"] == "request_approval"
        result = pipe.submit("yes" if at_approval else "reply")
        if result.stage is not None and result.stage != stages_seen[-1]:
            stages_seen.append(result.stage)

    assert result.status == "done"
    assert stages_seen == [s.name for s in STAGES]
    for spec in STAGES:
        assert (tmp_path / "ideation" / spec.filename).is_file(), spec.filename


def test_each_stage_after_the_first_receives_earlier_approved_artifacts(tmp_path):
    pipe = Pipeline(tmp_path, _analyst_for)
    result = pipe.start()
    for _ in range(500):
        if result.status == "done":
            break
        at_approval = result.state is not None and result.state["workflow"]["resume_at"] == "request_approval"
        result = pipe.submit("yes" if at_approval else "reply")

    assert result.status == "done"
    # The last stage is given the approved text of every earlier stage.
    background = full_text(pipe.layout, STAGES[:-1])
    for spec in STAGES[:-1]:
        assert f"### {spec.title}" in background
