"""Pre-filling answers from earlier approved artifacts: quote-checked, confirmed by the user, never silent."""

import json

from ideation_agent.artifacts.market_research.spec import SPEC as MARKET
from ideation_agent.artifacts.problem_statement.spec import QUESTION_IDS, SPEC
from ideation_agent.core.nodes import PREFILL_INTRO
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeAnalyst, FakeMarketAnalyst, answered, extraction, improvement, prefilled

BACKGROUND = (
    "### Problem Statement\n\n"
    "# Problem Statement\n\n"
    "Commuting **students and staff** waste time looking for parking every weekday morning.\n\n"
    "| Who experiences this problem? | Commuting students and staff |\n"
)


def start(tmp_path, analyst, spec=SPEC, background=BACKGROUND):
    wf = ArtifactWorkflow(spec, analyst, tmp_path, background=background)
    wf.start()
    return wf


def entry(wf, qid):
    return next(q for q in wf.state["questions"] if q["id"] == qid)


def test_quoted_answers_are_offered_together_for_confirmation(tmp_path):
    analyst = FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking is hard to find")])],
        prefills=[
            prefilled(
                [
                    ("affected-users", "Commuting students and staff", "Commuting students and staff"),
                    ("frequency", "Every weekday morning", "looking for parking every weekday morning"),
                ]
            )
        ],
    )
    wf = start(tmp_path, analyst)
    result = wf.submit("Parking is hard to find")

    message = result.messages[-1]
    assert message.startswith(PREFILL_INTRO)
    assert "1. Who experiences this problem?\n   Commuting students and staff" in message
    assert "2. How frequently does this problem occur?\n   Every weekday morning" in message
    assert "   Based on: “looking for parking every weekday morning”" in message
    assert wf.state["workflow"]["resume_at"] == "confirm_prefilled_answers"
    # Only questions the description left pending are offered.
    assert "problem-overview" not in analyst.prefill_calls[0]


def test_ok_keeps_the_offered_answers_and_skips_their_questions(tmp_path):
    analyst = FakeAnalyst(
        prefills=[prefilled([("affected-users", "Commuting students and staff", "Commuting students and staff")])],
        responses=[answered("Parking"), answered("Campus mornings")],
    )
    wf = start(tmp_path, analyst)
    wf.submit("Something about parking")
    result = wf.submit("ok")
    assert entry(wf, "affected-users")["answer"] == "Commuting students and staff"
    assert result.messages[-1] == "What problem are you trying to solve?"
    wf.submit("Parking")
    result = wf.submit("Campus mornings")
    # problem-context is answered next; affected-users is not asked.
    assert wf.state["workflow"]["current_question"] == "user-pain-points"
    assert "affected-users" not in analyst.asked_questions


def test_ask_me_returns_the_offered_questions_to_pending(tmp_path):
    analyst = FakeAnalyst(
        prefills=[prefilled([("affected-users", "Commuting students and staff", "Commuting students and staff")])],
    )
    wf = start(tmp_path, analyst)
    wf.submit("Something about parking")
    wf.submit("ask me")
    assert entry(wf, "affected-users") == {
        "id": "affected-users",
        "question": "Who experiences this problem?",
        "answer": None,
        "status": "pending",
    }
    assert wf.state["workflow"]["prefilled"] == []
    assert wf.state["workflow"]["prefill_quotes"] == {}


def test_a_correction_replaces_only_the_offered_answer_it_names(tmp_path):
    analyst = FakeAnalyst(
        prefills=[
            prefilled(
                [
                    ("affected-users", "Commuting students and staff", "Commuting students and staff"),
                    ("frequency", "Every weekday morning", "every weekday morning"),
                ]
            )
        ],
        improvements=[improvement([("affected-users", "Only staff"), ("consequences", "not offered")])],
    )
    wf = start(tmp_path, analyst)
    wf.submit("Something about parking")
    wf.submit("1 should be staff only")
    assert entry(wf, "affected-users")["answer"] == "Only staff"
    assert entry(wf, "frequency")["answer"] == "Every weekday morning"
    assert entry(wf, "consequences")["status"] == "pending"


def test_answers_without_a_real_quote_are_dropped(tmp_path):
    analyst = FakeAnalyst(
        prefills=[
            prefilled(
                [
                    (
                        "affected-users",
                        "International students",
                        "International students living off campus",
                    ),  # not in text
                    ("frequency", "Daily", "daily"),  # too short to prove anything
                    ("unknown-id", "x", "Commuting students and staff"),
                ]
            )
        ],
    )
    wf = start(tmp_path, analyst)
    result = wf.submit("Something about parking")
    assert all(q["status"] == "pending" for q in wf.state["questions"])
    assert result.messages[-1] == "What problem are you trying to solve?"


def test_quotes_match_across_markdown_case_and_spacing(tmp_path):
    analyst = FakeAnalyst(
        prefills=[prefilled([("affected-users", "Students and staff", "commuting  STUDENTS and staff waste time")])],
    )
    wf = start(tmp_path, analyst)
    result = wf.submit("Something about parking")
    assert result.messages[-1].startswith(PREFILL_INTRO)


def test_an_answer_from_the_description_is_never_replaced_by_a_prefill(tmp_path):
    analyst = FakeAnalyst(
        extractions=[extraction([("affected-users", "Visitors")])],
        prefills=[prefilled([("affected-users", "Commuting students and staff", "Commuting students and staff")])],
    )
    wf = start(tmp_path, analyst)
    wf.submit("Visitors cannot park")
    assert entry(wf, "affected-users")["answer"] == "Visitors"


def test_no_prefill_call_without_background(tmp_path):
    analyst = FakeAnalyst()
    wf = start(tmp_path, analyst, background=None)
    wf.submit("Something about parking")
    assert analyst.prefill_calls == []


def test_market_research_never_prefills_from_background(tmp_path):
    analyst = FakeMarketAnalyst(
        prefills=[prefilled([("target-users", "Commuting students and staff", "Commuting students and staff")])],
    )
    wf = start(tmp_path, analyst, spec=MARKET)
    wf.submit("A parking app")
    assert analyst.prefill_calls == []
    assert entry(wf, "target-users")["status"] == "pending"


def test_the_confirmation_survives_a_restart(tmp_path):
    analyst = FakeAnalyst(
        prefills=[prefilled([("affected-users", "Commuting students and staff", "Commuting students and staff")])],
    )
    start(tmp_path, analyst).submit("Something about parking")
    saved = json.loads((tmp_path / ".state" / "problem-statement.json").read_text())
    assert saved["workflow"]["prefilled"] == ["affected-users"]

    wf = ArtifactWorkflow(SPEC, FakeAnalyst(), tmp_path, background=BACKGROUND)
    result = wf.start()
    assert result.messages[-1].startswith(PREFILL_INTRO)
    wf.submit("yes")
    assert entry(wf, "affected-users")["status"] == "answered"
    assert wf.state["workflow"]["current_question"] == QUESTION_IDS[0]
