"""Market Research: the no-fabrication render guard, and the workflow run through approval."""

import pytest

from ideation_agent.artifacts.market_research.spec import (
    SPEC,
    QUESTION_BANK,
    Competitor,
    MarketDraft,
    render_artifact,
    render_body,
)
from ideation_agent.core import state as st
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeMarketAnalyst, answered, extraction


def _state(answers: dict[str, str], draft: dict, initial: str = "Students need parking near the library.") -> dict:
    s = st.new_state(SPEC)
    s["workflow"]["initial_description"] = initial
    for qid, text in answers.items():
        st.set_answer(s, qid, text, st.ANSWERED)
    s["draft"] = draft
    return s


def _draft(**kwargs) -> dict:
    base = {"definition": "", "users_and_jobs": [], "competitors": [], "differentiation": []}
    base.update(kwargs)
    return base


# ---------------------------------------------------------------- the no-fabrication rules

def test_spec_has_nine_questions_with_stable_ids():
    assert [q.id for q in QUESTION_BANK] == [
        "market-definition", "target-users", "user-jobs", "current-alternatives", "competitors",
        "differentiation", "market-size", "trends", "sources",
    ]


def test_competitor_not_named_by_user_is_marked_unverified():
    s = _state({"current-alternatives": "Walking"}, _draft(
        competitors=[{"name": "ParkNow", "category": "direct", "note": "an app"}],
    ))
    body = render_body(s)
    assert "**ParkNow** (direct): an app [UNVERIFIED]" in body


def test_competitor_named_by_user_is_not_marked_unverified():
    s = _state({"competitors": "ParkNow is the main app for this"}, _draft(
        competitors=[{"name": "ParkNow", "category": "direct", "note": "an app"}],
    ))
    body = render_body(s)
    line = next(line for line in body.splitlines() if "ParkNow" in line and "direct" in line)
    assert "[UNVERIFIED]" not in line


def test_number_the_user_did_not_supply_is_marked_unverified():
    s = _state({"target-users": "Students"}, _draft(definition="A market of 40000 students."))
    assert "40000 students. [UNVERIFIED]" in render_body(s)


def test_number_the_user_supplied_is_not_marked():
    s = _state({"market-size": "About 40000 students"}, _draft(definition="A market of 40000 students."))
    assert "A market of 40000 students." in render_body(s)
    assert "[UNVERIFIED]" not in render_body(s).split("## Competitors")[0].split("## Market Definition")[1]


def test_market_size_and_trends_are_tbd_when_not_provided():
    body = render_body(_state({}, _draft()))
    assert "- Market size: [TBD] Not provided by the user." in body
    assert "- Trends: [TBD] Not provided by the user." in body


def test_market_size_and_trends_come_only_from_the_user():
    s = _state({"market-size": "Unknown to us", "trends": "Growing demand"}, _draft())
    body = render_body(s)
    assert "- Market size: Unknown to us (as provided by the user)" in body
    assert "- Trends: Growing demand (as provided by the user)" in body


def test_sources_are_tbd_unless_the_user_listed_them():
    assert "No sources were provided by the user." in render_body(_state({}, _draft()))
    body = render_body(_state({"sources": "Campus survey, 2025"}, _draft()))
    assert "Campus survey, 2025" in body


def test_status_quo_comes_from_the_users_answer_not_the_model():
    s = _state({"current-alternatives": "Park on the grass"}, _draft(
        competitors=[{"name": "Bus", "category": "do_nothing", "note": "model guess"}],
    ))
    body = render_body(s)
    assert "**Do nothing (status quo)**: Park on the grass" in body
    assert "model guess" not in body


def test_missing_competitors_are_marked_and_not_invented():
    body = render_body(_state({}, _draft()))
    assert "No direct or indirect competitors were named in the input. [UNVERIFIED]" in body


def test_user_input_never_includes_background():
    s = _state({}, _draft(definition="Students park."))
    s["workflow"]["initial_description"] = "Students park."
    assert "Background" not in render_body(s)


def test_render_refuses_without_a_draft():
    with pytest.raises(ValueError):
        render_body(st.new_state(SPEC))


def test_artifact_has_title_status_and_sections():
    out = render_artifact(_state({}, _draft(definition="Campus parking.")))
    assert out.startswith("# Market Research\n\nStatus: Approved")
    for heading in ("## Market Definition and Segments", "## Target Users and Jobs-to-be-Done",
                    "## Competitors and Alternatives", "## Differentiation Hypotheses",
                    "## Market Size and Trends", "## Sources"):
        assert heading in out


def test_pydantic_draft_round_trips_through_state():
    draft = MarketDraft(
        definition="Campus parking.",
        competitors=[Competitor(name="Bus", category="indirect", note="shuttle")],
    )
    s = _state({}, draft.model_dump())
    assert "**Bus** (indirect): shuttle [UNVERIFIED]" in render_body(s)


# ---------------------------------------------------------------- workflow through approval

def _answer_all_market(wf: ArtifactWorkflow) -> None:
    wf.start()
    wf.submit("Campus parking for students")
    for _ in range(8):
        wf.submit("reply")


def test_market_research_workflow_writes_artifact_after_approval(tmp_path):
    analyst = FakeMarketAnalyst(
        extractions=[extraction([("market-definition", "Campus parking")])],
        responses=[answered(f"a{i}") for i in range(8)],
        decisions=["approve"],
    )
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    _answer_all_market(wf)
    assert analyst.refine_calls == 1
    assert not (tmp_path / "ideation" / "market-research.md").exists()

    result = wf.submit("Yes, accurate")
    assert result.status == "done"
    text = (tmp_path / "ideation" / "market-research.md").read_text(encoding="utf-8")
    assert text.startswith("# Market Research")
    assert "Campus parking for students and staff." in text


def test_market_research_improvement_regenerates_before_approval(tmp_path):
    from tests.fakes import improvement

    analyst = FakeMarketAnalyst(
        extractions=[extraction([("market-definition", "Campus parking")])],
        responses=[answered(f"a{i}") for i in range(8)],
        decisions=["improve"],
        improvements=[improvement([("target-users", "Visitors")])],
    )
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    _answer_all_market(wf)
    wf.submit("Include visitors too")
    assert analyst.refine_calls == 2
    assert st.question_entry(wf.state, "target-users")["answer"] == "Visitors"
    assert not (tmp_path / "ideation" / "market-research.md").exists()
