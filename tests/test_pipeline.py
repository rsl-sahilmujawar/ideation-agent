"""Pipeline: Market Research starts automatically once Problem Statement is approved and written."""

import json

from ideation_agent.artifacts.market_research.spec import SPEC as MR
from ideation_agent.artifacts.problem_statement.spec import SPEC as PS
from ideation_agent.artifacts.product_vision.spec import SPEC as PV
from ideation_agent.pipeline import Pipeline
from tests.fakes import FakeAnalyst, FakeMarketAnalyst, FakeProductVisionAnalyst, answered, extraction, improvement


def _factories(ps: FakeAnalyst, mr: FakeMarketAnalyst):
    analysts = {PS.name: ps, MR.name: mr}
    return lambda spec: analysts[spec.name]


TWO_STAGES = (PS, MR)


def _pipe(tmp_path, factory):
    """The chaining tests below pin the first two stages; the three-stage order is tested separately."""
    return Pipeline(tmp_path, factory, stages=TWO_STAGES)


def _ps_analyst(decisions=("approve",), improvements=()) -> FakeAnalyst:
    return FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking chaos")])],
        responses=[answered(f"ps answer {i}") for i in range(8)],
        decisions=list(decisions),
        improvements=list(improvements),
    )


def _mr_analyst() -> FakeMarketAnalyst:
    return FakeMarketAnalyst(
        extractions=[extraction([("market-definition", "Campus parking")])],
        responses=[answered(f"mr answer {i}") for i in range(8)],
        decisions=["approve"],
    )


def _drive_problem_statement_to_approval(pipe: Pipeline) -> None:
    pipe.start()
    pipe.submit("Parking is chaos on campus")
    for _ in range(8):
        pipe.submit("reply")


def test_start_begins_with_problem_statement_only(tmp_path):
    pipe = _pipe(tmp_path, _factories(_ps_analyst(), _mr_analyst()))
    result = pipe.start()
    assert result.stage == PS.name
    assert result.awaiting_input
    assert not (tmp_path / ".state" / f"{MR.name}.json").exists()


def test_market_research_does_not_start_on_an_unapproved_draft(tmp_path):
    ps = _ps_analyst(decisions=("improve",), improvements=[])
    pipe = _pipe(tmp_path, _factories(ps, _mr_analyst()))
    _drive_problem_statement_to_approval(pipe)
    assert pipe.current.spec.name == PS.name
    assert not (tmp_path / ".state" / f"{MR.name}.json").exists()
    assert not (tmp_path / "ideation" / "market-research.md").exists()


def test_approval_writes_problem_statement_and_starts_market_research_in_same_turn(tmp_path):
    pipe = _pipe(tmp_path, _factories(_ps_analyst(), _mr_analyst()))
    _drive_problem_statement_to_approval(pipe)
    result = pipe.submit("Yes, that is accurate")

    assert (tmp_path / "ideation" / "problem-statement.md").is_file()
    assert any("Problem Statement approved" in m for m in result.messages)
    assert result.stage == MR.name
    assert result.status == "in_progress"
    assert result.awaiting_input
    assert result.messages[-1] == MR.first_prompt


def test_market_research_receives_the_approved_problem_statement_as_background(tmp_path):
    mr = _mr_analyst()
    pipe = _pipe(tmp_path, _factories(_ps_analyst(), mr))
    _drive_problem_statement_to_approval(pipe)
    pipe.submit("Yes, that is accurate")
    pipe.submit("Campus parking for students")  # first call to the Market Research agent

    background = pipe.current.background
    assert background is not None
    assert "Problem Statement" in background
    assert "ps answer" in background  # the approved statement text, read from disk
    assert mr.backgrounds and mr.backgrounds[0] == background


def test_problem_statement_gets_no_background(tmp_path):
    ps = _ps_analyst()
    pipe = _pipe(tmp_path, _factories(ps, _mr_analyst()))
    pipe.start()
    assert pipe.current.background is None


def test_restart_mid_market_research_resumes_that_stage_only(tmp_path):
    ps, mr = _ps_analyst(), _mr_analyst()
    pipe = _pipe(tmp_path, _factories(ps, mr))
    _drive_problem_statement_to_approval(pipe)
    pipe.submit("Yes, that is accurate")
    pipe.submit("Campus parking for students")  # MR is now partway through

    # A fresh process: a new Pipeline object over the same project folder.
    ps2, mr2 = _ps_analyst(), _mr_analyst()
    resumed = _pipe(tmp_path, _factories(ps2, mr2)).start()
    assert resumed.stage == MR.name
    assert resumed.awaiting_input
    assert ps2.asked_questions == [] and ps2.refine_calls == 0  # Problem Statement is not touched
    assert mr2.asked_questions == []  # Market Research resumes at its saved prompt, with no replay


def test_completed_stages_are_skipped_on_start(tmp_path):
    ps, mr = _ps_analyst(), _mr_analyst()
    pipe = _pipe(tmp_path, _factories(ps, mr))
    _drive_problem_statement_to_approval(pipe)
    pipe.submit("Yes, that is accurate")

    # Problem Statement is done on disk; starting again must go straight to Market Research.
    ps2 = _ps_analyst()
    again = _pipe(tmp_path, _factories(ps2, _mr_analyst())).start()
    assert again.stage == MR.name
    assert ps2.asked_questions == [] and ps2.refine_calls == 0


def test_pipeline_reports_completion_when_every_stage_is_done(tmp_path):
    ps, mr = _ps_analyst(), _mr_analyst()
    pipe = _pipe(tmp_path, _factories(ps, mr))
    _drive_problem_statement_to_approval(pipe)
    pipe.submit("Yes, that is accurate")
    pipe.submit("Campus parking for students")  # Market Research: description, then one reply per question
    for _ in range(8):
        pipe.submit("reply")
    final = pipe.submit("approve")

    assert final.status == "done"
    assert not final.awaiting_input
    assert (tmp_path / "ideation" / "market-research.md").is_file()
    assert any("Market Research approved" in m for m in final.messages)

    later = _pipe(tmp_path, _factories(_ps_analyst(), _mr_analyst())).start()
    assert later.status == "done"
    assert "All stages are complete" in later.messages[-1]


def test_state_files_are_per_artifact(tmp_path):
    pipe = _pipe(tmp_path, _factories(_ps_analyst(), _mr_analyst()))
    _drive_problem_statement_to_approval(pipe)
    pipe.submit("Yes, that is accurate")
    saved = json.loads((tmp_path / ".state" / "problem-statement.json").read_text())
    assert saved["status"] == "done"
    assert (tmp_path / ".state" / "market-research.json").is_file()


def test_improvements_before_approval_keep_the_stage_open(tmp_path):
    ps = _ps_analyst(decisions=("improve",), improvements=[improvement([("frequency", "Hourly")])])
    pipe = _pipe(tmp_path, _factories(ps, _mr_analyst()))
    _drive_problem_statement_to_approval(pipe)
    result = pipe.submit("Make the frequency hourly")
    assert result.stage == PS.name
    assert not (tmp_path / "ideation" / "problem-statement.md").exists()


def test_default_pipeline_order_is_problem_market_business_goals_then_product_vision():
    from ideation_agent.artifacts import STAGES

    assert [s.name for s in STAGES] == [
        "problem-statement", "market-research", "business-goals", "product-vision", "feasibility-study", "risk-assessment", "proof-of-concept",
    ]


def test_business_goals_starts_in_the_same_turn_market_research_is_approved(tmp_path):
    from ideation_agent.artifacts.business_goals import SPEC as BG
    from tests.test_business_goals_workflow import FakeBusinessGoalsAnalyst

    ps, mr = _ps_analyst(), _mr_analyst()
    bg = FakeBusinessGoalsAnalyst()
    analysts = {PS.name: ps, MR.name: mr, BG.name: bg}
    pipe = Pipeline(tmp_path, lambda stage: analysts[stage.name])

    _drive_problem_statement_to_approval(pipe)
    pipe.submit("Yes, that is accurate")
    pipe.submit("Campus parking for students")
    for _ in range(8):
        pipe.submit("reply")
    result = pipe.submit("approve")

    assert (tmp_path / "ideation" / "market-research.md").is_file()
    assert result.stage == BG.name
    assert result.awaiting_input and result.status == "in_progress"
    assert bg.identify_calls == 1  # Business Goals has started its own inception workflow
    background = pipe.current.background
    assert "Problem Statement" in background and "Market Research" in background


def test_risk_assessment_starts_in_the_same_turn_the_previous_stage_is_approved(tmp_path):
    from ideation_agent.artifacts.risk_assessment.spec import SPEC as RA
    from tests.fakes import FakeAnalyst as _Base
    from ideation_agent.artifacts.risk_assessment.spec import RiskRegisterDraft

    class RiskAnalyst(_Base):
        def refine(self, questions, background=None):
            self.refine_calls += 1
            self.backgrounds.append(background)
            return RiskRegisterDraft()

    ra = RiskAnalyst(extractions=[extraction([("risk-known", "Fines")])],
                     responses=[answered(f"r{i}") for i in range(6)], decisions=["approve"])
    ps = _ps_analyst()
    analysts = {PS.name: ps, RA.name: ra}
    pipe = Pipeline(tmp_path, lambda stage: analysts[stage.name], stages=(PS, RA))

    _drive_problem_statement_to_approval(pipe)
    result = pipe.submit("Yes, that is accurate")

    assert result.stage == RA.name
    assert result.messages[-1] == RA.first_prompt
    assert "Problem Statement" in pipe.current.background
