"""Grounding: model-written answers may reword what the user said, but not add to it.

The cases marked "llama3.1" are real outputs of the extraction step, collected with the default model.
"""

import pytest

from ideation_agent.artifacts.business_goals.spec import SPEC as BG
from ideation_agent.artifacts.problem_statement.spec import SPEC as PS
from ideation_agent.core.grounding import is_grounded, is_non_answer
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeAnalyst, FakeBusinessGoalsAnalyst, answered, extraction

VISION = "A mobile app that shows live free spaces in each campus lot"
GOALS = "We want to cut the time students spend looking for parking and reduce late arrivals to lectures"
RISK = "The main worry is that the parking sensors might be unreliable in bad weather"


@pytest.mark.parametrize(
    "answer, source, question",
    [
        # llama3.1, faithful
        (
            "The product is for showing live free spaces in each campus lot.",
            VISION,
            "In one sentence, what is the product for?",
        ),
        (
            "it should show live free spaces, which is different from what people use today",
            VISION,
            "What should make it different from what people use today?",
        ),
        (
            "The users who benefit from this outcome are students",
            GOALS,
            "Who benefits from each outcome: which users, customers or stakeholders?",
        ),
        ("Bad weather", RISK, "What early warning signs would show that a risk is starting to happen?"),
        (
            "in the mornings on campus",
            "Students cannot find parking on campus in the mornings",
            "In what situation or circumstances does this problem occur?",
        ),
        # rewording by stem
        ("Shows free spaces", VISION, ""),
        ("The budget is 40,000 GBP", "Budget: 40,000 GBP a year", ""),
    ],
)
def test_faithful_answers_are_grounded(answer, source, question):
    assert is_grounded(answer, source, question)


@pytest.mark.parametrize(
    "answer, source, question",
    [
        # llama3.1, invented
        ("Explicitly not try to do: show occupied spaces", VISION, "What should the product explicitly not try to do?"),
        (
            "it should not try to reserve or book parking spaces",
            VISION,
            "What should the product explicitly not try to do?",
        ),
        (
            "lasting value: users get to know where to park for free",
            VISION,
            "What lasting value should those users get from it?",
        ),
        (
            "This is important for the business because it will improve the student experience and reduce stress",
            GOALS,
            "Why does each outcome matter to the business?",
        ),
        (
            "We will know this outcome has been achieved when students report a significant reduction in time spent "
            "looking for parking and a decrease in late arrivals to lectures",
            GOALS,
            "How will you know each outcome has been achieved? Include numbers only if you know them.",
        ),
        # only the question's own words
        ("High", GOALS, "How important is each outcome: high, medium or low?"),
        (
            "Serious (on the business, users or the schedule)",
            RISK,
            "If each risk happened, how serious would the effect be on the business, users or the schedule?",
        ),
        # a number the user never gave
        ("Cut search time below 5 minutes", GOALS, ""),
    ],
)
def test_invented_answers_are_not_grounded(answer, source, question):
    assert not is_grounded(answer, source, question)


@pytest.mark.parametrize("text", ["Unknown", "unknown.", "Not known", "N/A", "None", "TBD", "Not provided"])
def test_non_answers_are_recognised(text):
    assert is_non_answer(text)


def test_a_real_answer_is_not_a_non_answer():
    assert not is_non_answer("No budget has been set")


# ---------------------------------------------------------------- in the workflow


def test_invented_extracted_answers_are_dropped_and_asked(tmp_path):
    analyst = FakeBusinessGoalsAnalyst(
        extractions=[
            extraction(
                [
                    ("goals-outcomes", "Cut the time students spend looking for parking"),
                    ("goals-justification", "It will improve the student experience and reduce stress"),
                    ("goals-priority", "High"),
                    ("goals-timeline", "Unknown"),
                ]
            )
        ],
    )
    wf = ArtifactWorkflow(BG, analyst, tmp_path)
    wf.start()
    result = wf.submit(GOALS)
    statuses = {q["id"]: q["status"] for q in wf.state["questions"]}
    assert statuses["goals-outcomes"] == "answered"
    assert statuses["goals-justification"] == statuses["goals-priority"] == statuses["goals-timeline"] == "pending"
    assert result.messages[-1] == "Why does each outcome matter to the business?"


def test_a_correction_must_rest_on_the_reply(tmp_path):
    analyst = FakeAnalyst(
        extractions=[extraction([("problem-overview", "Students cannot park"), ("affected-users", "Students")])],
        responses=[
            answered("Mornings", corrections=[("affected-users", "Students and visiting parents")]),  # invented
            answered("Every day", corrections=[("affected-users", "Staff")]),  # the reply says so
        ],
    )
    wf = ArtifactWorkflow(PS, analyst, tmp_path)
    wf.start()
    wf.submit("Students cannot park")
    wf.submit("Mornings")
    assert next(q for q in wf.state["questions"] if q["id"] == "affected-users")["answer"] == "Students"
    wf.submit("Actually it is staff, not students. Every day.")
    assert next(q for q in wf.state["questions"] if q["id"] == "affected-users")["answer"] == "Staff"
