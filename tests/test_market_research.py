"""Market Research: the no-fabrication render guard, and the workflow run through approval."""

import pytest

from ideation_agent.artifacts.market_research.spec import (
    QUESTION_BANK,
    SPEC,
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
        "market-definition",
        "target-users",
        "user-jobs",
        "current-alternatives",
        "competitors",
        "differentiation",
        "market-size",
        "trends",
        "sources",
    ]


def test_competitor_not_named_by_user_is_marked_unverified():
    s = _state(
        {"current-alternatives": "Walking"},
        _draft(
            competitors=[{"name": "ParkNow", "category": "direct", "note": "an app"}],
        ),
    )
    body = render_body(s)
    assert "**ParkNow** (direct): an app [UNVERIFIED]" in body


def test_competitor_named_by_user_is_not_marked_unverified():
    s = _state(
        {"competitors": "ParkNow is the main app for this"},
        _draft(
            competitors=[{"name": "ParkNow", "category": "direct", "note": "an app"}],
        ),
    )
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
    s = _state(
        {"current-alternatives": "Park on the grass"},
        _draft(
            competitors=[{"name": "Bus", "category": "do_nothing", "note": "model guess"}],
        ),
    )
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
    for heading in (
        "## Market Definition and Segments",
        "## Target Users and Jobs-to-be-Done",
        "## Competitors and Alternatives",
        "## Differentiation Hypotheses",
        "## Market Size and Trends",
        "## Sources",
    ):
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


# ---------------------------------------------------------------- hypothesis gate and non-answers


def test_hypothesis_is_not_stated_when_user_said_not_yet_known():
    draft = _draft(differentiation=["There is no known differentiation"])
    s = _state({"differentiation": "Not yet known."}, draft)
    body = render_body(s)
    assert "No hypotheses are stated" in body
    assert "There is no known differentiation" not in body


def test_hypothesis_is_not_stated_when_user_marked_differentiation_unknown():
    s = st.new_state(SPEC)
    s["workflow"]["initial_description"] = "Campus parking."
    st.set_answer(s, "differentiation", st.UNKNOWN_ANSWER, st.UNKNOWN)
    s["draft"] = _draft(differentiation=["Cheaper than the car park"])
    assert "Cheaper than the car park" not in render_body(s)


def test_hypothesis_from_user_differentiation_is_rendered():
    s = _state(
        {"differentiation": "Cheaper than the official car park"},
        _draft(
            differentiation=["Cheaper than the official car park"],
        ),
    )
    assert "- Hypothesis: Cheaper than the official car park" in render_body(s)


def test_not_known_reply_is_treated_as_no_market_size():
    s = _state({"market-size": "Not known"}, _draft())
    assert "- Market size: [TBD] Not provided by the user." in render_body(s)


# ---------------------------------------------------------------- workflow paths


def _mr_analyst(**kwargs):
    return FakeMarketAnalyst(
        extractions=[extraction([("market-definition", "Campus parking")])],
        **kwargs,
    )


def _start(tmp_path, analyst):
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    wf.start()
    wf.submit("Campus parking for students and staff")
    return wf


def test_ambiguous_answer_asks_clarification_and_keeps_question_pending(tmp_path):
    from tests.fakes import ambiguous

    analyst = _mr_analyst(responses=[ambiguous("Which users do you mean?"), answered("Students")])
    wf = _start(tmp_path, analyst)
    result = wf.submit("Some people")
    assert result.messages == ["Which users do you mean?"]
    assert st.question_entry(wf.state, "target-users")["status"] == "pending"
    wf.submit("Students")
    assert st.question_entry(wf.state, "target-users")["answer"] == "Students"


def test_unknown_answer_is_stored_and_not_asked_again(tmp_path):
    from tests.fakes import unknown

    analyst = _mr_analyst(responses=[unknown()] + [answered(f"a{i}") for i in range(7)])
    wf = _start(tmp_path, analyst)
    wf.submit("I don't know")
    entry = st.question_entry(wf.state, "target-users")
    assert entry["status"] == "unknown" and entry["answer"] == st.UNKNOWN_ANSWER
    assert analyst.asked_questions.count("target-users") == 1
    assert wf.state["workflow"]["current_question"] == "user-jobs"


def test_empty_reply_reprompts_without_changing_answers(tmp_path):
    analyst = _mr_analyst(responses=[answered("Students")])
    wf = _start(tmp_path, analyst)
    before = st.answer_summary(wf.state)
    result = wf.submit("   ")
    assert "did not catch an answer" in result.messages[-1]
    assert st.answer_summary(wf.state) == before
    assert analyst.asked_questions == []


def test_correction_overwrites_an_answered_market_question(tmp_path):
    analyst = _mr_analyst(
        responses=[answered("Students", corrections=[("market-definition", "Campus parking and bikes")])]
    )
    wf = _start(tmp_path, analyst)
    wf.submit("Students. And the market is campus parking and bikes, not just parking")
    assert st.question_entry(wf.state, "market-definition")["answer"] == "Campus parking and bikes"


def test_rejection_asks_for_details_then_regenerates_without_writing(tmp_path):
    from ideation_agent.core.analyst import ImprovementInterpretation
    from tests.fakes import improvement

    analyst = _mr_analyst(
        responses=[answered(f"a{i}") for i in range(8)],
        decisions=["reject"],
        improvements=[ImprovementInterpretation(status="no_details"), improvement([("trends", "Growing demand")])],
    )
    wf = _start(tmp_path, analyst)
    for _ in range(8):
        wf.submit("reply")
    assert analyst.refine_calls == 1

    result = wf.submit("That is wrong")
    assert result.messages[-1] == "What would you like changed? Describe what is missing or incorrect."
    assert not (tmp_path / "ideation" / "market-research.md").exists()

    wf.submit("The trend is growing demand")
    assert analyst.refine_calls == 2
    assert st.question_entry(wf.state, "trends")["answer"] == "Growing demand"
    assert not (tmp_path / "ideation" / "market-research.md").exists()


def test_existing_file_is_kept_unless_user_confirms_overwrite(tmp_path):
    path = tmp_path / "ideation" / "market-research.md"
    path.parent.mkdir(parents=True)
    path.write_text("previous version", encoding="utf-8")

    analyst = _mr_analyst(responses=[answered(f"a{i}") for i in range(8)], decisions=["approve", "cancel"])
    wf = _start(tmp_path, analyst)
    for _ in range(8):
        wf.submit("reply")
    result = wf.submit("approve")
    assert "already exists" in result.messages[-1]
    assert path.read_text(encoding="utf-8") == "previous version"

    result = wf.submit("cancel")
    assert result.status == "in_progress"
    assert path.read_text(encoding="utf-8") == "previous version"


def test_existing_file_is_replaced_on_overwrite(tmp_path):
    path = tmp_path / "ideation" / "market-research.md"
    path.parent.mkdir(parents=True)
    path.write_text("previous version", encoding="utf-8")

    analyst = _mr_analyst(responses=[answered(f"a{i}") for i in range(8)], decisions=["approve"])
    wf = _start(tmp_path, analyst)
    for _ in range(8):
        wf.submit("reply")
    wf.submit("approve")
    result = wf.submit("overwrite")
    assert result.status == "done"
    assert path.read_text(encoding="utf-8").startswith("# Market Research")


def test_resume_mid_questions_keeps_answers_and_asks_the_next_one(tmp_path):
    first = _mr_analyst(responses=[answered("Students")])
    wf1 = _start(tmp_path, first)
    wf1.submit("Students")
    assert wf1.state["workflow"]["current_question"] == "user-jobs"

    second = _mr_analyst(responses=[answered("Find parking")])
    wf2 = ArtifactWorkflow(SPEC, second, tmp_path)
    start = wf2.start()
    assert start.messages[-1] == "What jobs are those users trying to get done, and what outcomes do they want?"
    assert st.question_entry(wf2.state, "market-definition")["answer"] == "Campus parking"
    wf2.submit("Find parking")
    assert second.asked_questions == ["user-jobs"]
    assert st.question_entry(wf2.state, "target-users")["answer"] == "Students"


def test_full_market_research_flow_writes_guarded_artifact(tmp_path):
    # Question order after the description: target-users, user-jobs, current-alternatives,
    # competitors, differentiation, market-size, trends, sources. The user does not know differentiation.
    replies = [
        "Students",
        "Find parking",
        "Walking",
        "No named competitors",
        "Not yet known.",
        "Not provided",
        "Not provided",
        "None",
    ]
    analyst = _mr_analyst(
        responses=[answered(r) for r in replies],
        decisions=["approve"],
    )
    analyst.draft = MarketDraft(
        definition="Campus parking.",
        users_and_jobs=["Students: find a legal space"],
        competitors=[Competitor(name="ParkNow", category="direct", note="an app")],
        differentiation=["Cheaper than the official car park"],
    )
    wf = _start(tmp_path, analyst)
    for _ in range(8):
        wf.submit("reply")
    result = wf.submit("approve")
    assert result.status == "done"
    text = (tmp_path / "ideation" / "market-research.md").read_text(encoding="utf-8")
    assert "**ParkNow** (direct): an app [UNVERIFIED]" in text
    assert "No hypotheses are stated" in text  # the user never described differentiation
    assert "Cheaper than the official car park" not in text


def test_plain_yes_approves_without_asking_the_model(tmp_path):
    # decisions is empty: if the model were asked, the fake would raise. A plain "yes" must approve in code.
    replies = [
        "Students",
        "Find parking",
        "Walking",
        "No named competitors",
        "Not yet known.",
        "Not provided",
        "Not provided",
        "None",
    ]
    analyst = _mr_analyst(responses=[answered(r) for r in replies], decisions=[])
    analyst.draft = MarketDraft(definition="Campus parking.")
    wf = _start(tmp_path, analyst)
    for _ in range(8):
        wf.submit("reply")
    result = wf.submit("yes")
    assert result.status == "done"
    assert (tmp_path / "ideation" / "market-research.md").is_file()
