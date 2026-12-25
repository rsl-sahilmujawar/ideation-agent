"""Deterministic workflow tests. The LLM is replaced by FakeAnalyst, so no Ollama is needed."""

import json

import pytest

from ideation_agent.core import state as st
from ideation_agent.artifacts.problem_statement.spec import QUESTION_BANK, QUESTION_IDS
from ideation_agent.artifacts.problem_statement.spec import APPROVAL_QUESTION, SPEC
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeAnalyst, ambiguous, answered, extraction, improvement, unknown


# The scripted extractions below may only claim what the user's description says (see core/grounding.py).
DESCRIPTION = "Parking chaos hits students daily, sometimes weekly."


def make_workflow(tmp_path, analyst):
    return ArtifactWorkflow(SPEC, analyst, tmp_path)


def statuses(wf):
    return {q["id"]: q["status"] for q in wf.state["questions"]}


def artifact_path(tmp_path):
    return tmp_path / "ideation" / "problem-statement.md"


# ---------------------------------------------------------------- state and initialization


def test_new_state_has_nine_pending_questions_in_bank_order():
    s = st.new_state(SPEC)
    assert s["name"] == "problem-statement"
    assert s["status"] == "in_progress"
    assert s["detail"] == ""
    assert [q["id"] for q in s["questions"]] == list(QUESTION_IDS)
    assert len(s["questions"]) == 9
    assert all(q["status"] == "pending" and q["answer"] is None for q in s["questions"])


def test_question_wording_matches_spec():
    by_id = {q.id: q.question for q in QUESTION_BANK}
    assert by_id["problem-overview"] == "What problem are you trying to solve?"
    assert by_id["consequences"] == "What happens if this problem remains unresolved?"


def test_start_creates_state_and_asks_for_description(tmp_path):
    wf = make_workflow(tmp_path, FakeAnalyst())
    result = wf.start()
    assert result.awaiting_input
    assert "Describe the business problem" in result.messages[-1]
    assert wf.state["workflow"]["resume_at"] == "extract_problem_context"
    saved = json.loads((tmp_path / ".state" / "problem-statement.json").read_text())
    assert saved["status"] == "in_progress"


def test_set_answer_rejects_invalid_status():
    with pytest.raises(ValueError):
        st.set_answer(st.new_state(SPEC), "frequency", "x", "bogus")


# ---------------------------------------------------------------- initial input and sequential collection


def test_initial_input_covering_several_dimensions_skips_those_questions(tmp_path):
    analyst = FakeAnalyst(
        extractions=[
            extraction(
                [
                    ("problem-overview", "Cars park on the lawn"),
                    ("affected-users", "Students and staff"),
                    ("business-impact", "Fines and complaints"),
                ]
            )
        ],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    result = wf.submit("Cars park on the lawn: students and staff do it and we get fines and complaints.")

    s = statuses(wf)
    assert s["problem-overview"] == s["affected-users"] == s["business-impact"] == "answered"
    # The next question asked is the first still-pending one, and it is the only one asked.
    assert wf.state["workflow"]["current_question"] == "problem-context"
    assert result.messages[-1] == "In what situation or circumstances does this problem occur?"


def test_minimal_input_asks_remaining_questions_one_at_a_time(tmp_path):
    analyst = FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking is chaotic")])],
        responses=[answered("Mornings"), answered("Students"), answered("Often")],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    result = wf.submit("Parking is chaotic")
    assert result.awaiting_input
    assert len(result.messages) == 1  # exactly one question per message
    assert analyst.asked_questions == []

    wf.submit("Mornings")
    wf.submit("Students")
    wf.submit("Often")
    assert analyst.asked_questions == ["problem-context", "affected-users", "user-pain-points"]


def test_each_response_is_mapped_to_the_question_being_asked(tmp_path):
    analyst = FakeAnalyst(extractions=[extraction([])], responses=[answered("A"), answered("B")])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit("something")
    wf.submit("A")
    wf.submit("B")
    assert statuses(wf)["problem-overview"] == "answered"
    assert wf.state["questions"][0]["answer"] == "A"
    assert wf.state["questions"][1]["answer"] == "B"


def test_llm_returned_unknown_question_ids_are_ignored(tmp_path):
    analyst = FakeAnalyst(extractions=[extraction([("made-up-id", "x"), ("frequency", "Weekly")])])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    assert statuses(wf)["frequency"] == "answered"
    assert "made-up-id" not in statuses(wf)


def test_empty_extraction_answer_is_not_stored(tmp_path):
    analyst = FakeAnalyst(extractions=[extraction([("frequency", "   ")])])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    assert statuses(wf)["frequency"] == "pending"


# ---------------------------------------------------------------- clarification, unknown, empty, corrections


def test_ambiguous_answer_asks_clarification_and_keeps_question_pending(tmp_path):
    analyst = FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking")])],
        responses=[ambiguous("Which parking area do you mean?"), answered("The main lot")],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit("Parking")
    result = wf.submit("Sometimes")
    assert result.messages == ["Which parking area do you mean?"]
    assert statuses(wf)["problem-context"] == "pending"
    assert wf.state["workflow"]["current_question"] == "problem-context"

    wf.submit("The main lot")
    assert statuses(wf)["problem-context"] == "answered"
    assert wf.state["questions"][1]["answer"] == "The main lot"


def test_unknown_answer_is_stored_as_unknown_and_workflow_moves_on(tmp_path):
    analyst = FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking")])],
        responses=[unknown(), answered("Mornings")],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit("Parking")
    wf.submit("I don't know")
    entry = st.question_entry(wf.state, "problem-context")
    assert entry["status"] == "unknown"
    assert entry["answer"] == st.UNKNOWN_ANSWER
    # The workflow moved on to the next question; the unknown one is not asked again.
    assert wf.state["workflow"]["current_question"] == "affected-users"
    assert analyst.asked_questions == ["problem-context"]


def test_empty_response_reprompts_without_changing_state(tmp_path):
    analyst = FakeAnalyst(extractions=[extraction([("problem-overview", "Parking")])])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit("Parking")
    before = st.answer_summary(wf.state)
    result = wf.submit("   ")
    assert result.awaiting_input
    assert "did not catch an answer" in result.messages[-1]
    assert analyst.asked_questions == []
    assert st.answer_summary(wf.state) == before


def test_empty_initial_description_asks_again(tmp_path):
    wf = make_workflow(tmp_path, FakeAnalyst())
    wf.start()
    result = wf.submit("")
    assert result.awaiting_input
    assert "did not receive a description" in result.messages[-1]


def test_correction_overwrites_the_corrected_answer_and_preserves_unrelated_ones(tmp_path):
    analyst = FakeAnalyst(
        extractions=[
            extraction(
                [
                    ("problem-overview", "Parking chaos"),
                    ("frequency", "Daily"),
                    ("affected-users", "Students"),
                ]
            )
        ],
        responses=[answered("Actually it is weekly", corrections=[("frequency", "Weekly")])],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    assert st.question_entry(wf.state, "frequency")["answer"] == "Daily"
    wf.submit("Actually it is weekly")
    assert st.question_entry(wf.state, "frequency")["answer"] == "Weekly"
    assert st.question_entry(wf.state, "affected-users")["answer"] == "Students"
    assert st.question_entry(wf.state, "problem-overview")["answer"] == "Parking chaos"


def test_correction_to_still_pending_question_is_ignored(tmp_path):
    analyst = FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking")])],
        responses=[answered("Mornings", corrections=[("consequences", "Fines")])],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit("Parking")
    wf.submit("Mornings")
    assert statuses(wf)["consequences"] == "pending"


# ---------------------------------------------------------------- refinement and approval


def fully_answered_analyst(**kwargs):
    """Extraction answers the first; scripted replies answer the other eight."""
    responses = [answered(f"answer {i}") for i in range(8)]
    return FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking chaos")])],
        responses=responses,
        **kwargs,
    )


def test_all_questions_answered_produces_statement_and_waits_for_approval(tmp_path):
    analyst = fully_answered_analyst()
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    assert all(s == "answered" for s in statuses(wf).values())
    assert wf.state["detail"] == "Statement v1 covering 9 answers"
    assert wf.state["workflow"]["approved"] is False
    assert wf.state["status"] == "in_progress"
    assert not artifact_path(tmp_path).exists()


def test_approval_prompt_contains_statement_and_approval_question(tmp_path):
    analyst = fully_answered_analyst()
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(7):
        wf.submit("reply")
    result = wf.submit("reply")
    assert result.awaiting_input
    assert result.messages[-1].endswith(APPROVAL_QUESTION)
    assert "Statement v1" in result.messages[-1]


def test_unknown_and_answered_mix_still_reaches_refinement(tmp_path):
    responses = [unknown()] + [answered(f"a{i}") for i in range(7)]
    analyst = FakeAnalyst(extractions=[extraction([("problem-overview", "P")])], responses=responses)
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    assert analyst.refine_calls == 1
    assert st.question_entry(wf.state, "problem-context")["status"] == "unknown"


def test_rejection_asks_for_details_and_returns_to_refinement(tmp_path):
    from ideation_agent.core.agent import ImprovementInterpretation

    # Reject with no details -> no_details; the details reply -> clear update.
    analyst = fully_answered_analyst(
        decisions=["reject"],
        improvements=[
            ImprovementInterpretation(status="no_details"),
            improvement([("frequency", "Several times a day")]),
        ],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    assert analyst.refine_calls == 1

    result = wf.submit("No, that is not right")
    assert result.messages[-1] == "What would you like changed? Describe what is missing or incorrect."
    assert not artifact_path(tmp_path).exists()
    assert wf.state["status"] == "in_progress"

    result = wf.submit("Parking happens several times a day")
    assert analyst.refine_calls == 2
    assert st.question_entry(wf.state, "frequency")["answer"] == "Several times a day"
    assert result.awaiting_input
    assert "Statement v2" in result.messages[-1]
    assert not artifact_path(tmp_path).exists()


def test_improvement_updates_affected_answers_and_preserves_the_rest(tmp_path):
    from ideation_agent.core.agent import ImprovementInterpretation

    analyst = fully_answered_analyst(
        decisions=["improve"],
        improvements=[
            improvement([("affected-users", "Visitors and contractors")]),
        ],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    before = {q["id"]: q["answer"] for q in wf.state["questions"]}

    wf.submit("Also include visitors and contractors")
    after = {q["id"]: q["answer"] for q in wf.state["questions"]}
    assert after["affected-users"] == "Visitors and contractors"
    for qid in before:
        if qid != "affected-users":
            assert after[qid] == before[qid]
    assert analyst.refine_calls == 2


def test_ambiguous_improvement_asks_one_clarification_before_applying(tmp_path):
    from ideation_agent.core.agent import ImprovementInterpretation

    analyst = fully_answered_analyst(
        decisions=["improve"],
        improvements=[
            ImprovementInterpretation(status="ambiguous", clarification="Which group is affected?"),
            improvement([("affected-users", "Visitors")]),
        ],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    before = st.question_entry(wf.state, "affected-users")["answer"]

    result = wf.submit("Some people")
    assert result.messages == ["Which group is affected?"]
    assert st.question_entry(wf.state, "affected-users")["answer"] == before
    assert analyst.refine_calls == 1

    wf.submit("Visitors")
    assert st.question_entry(wf.state, "affected-users")["answer"] == "Visitors"


# ---------------------------------------------------------------- artifact generation


def test_approval_writes_artifact_and_marks_done(tmp_path):
    analyst = fully_answered_analyst(decisions=["approve"])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    result = wf.submit("Yes, that is right")

    assert result.status == "done"
    assert not result.awaiting_input
    path = artifact_path(tmp_path)
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Problem Statement")
    assert "Status: Approved" in text
    assert "Statement v1" in text
    assert "## Business Context" in text
    saved = json.loads((tmp_path / ".state" / "problem-statement.json").read_text())
    assert saved["status"] == "done"
    assert all(q["answer"] is not None for q in saved["questions"])


def test_no_artifact_without_explicit_approval(tmp_path):
    analyst = fully_answered_analyst(
        decisions=["improve"],
        improvements=[
            improvement([("frequency", "Weekly")]),
        ],
    )
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    wf.submit("Change the frequency")
    assert not artifact_path(tmp_path).exists()
    assert wf.state["status"] == "in_progress"


def test_generate_node_refuses_to_run_unapproved(tmp_path):
    from ideation_agent.core.workflow import generate_artifact
    from ideation_agent.core.graph import Turn

    s = st.new_state(SPEC)
    s["detail"] = "x"
    turn = Turn(state=s, analyst=None)
    turn.context["spec"] = SPEC
    turn.context["output_path"] = tmp_path / "out.md"
    with pytest.raises(RuntimeError):
        generate_artifact(turn)


def test_existing_artifact_is_not_overwritten_without_confirmation(tmp_path):
    path = artifact_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("previous version", encoding="utf-8")

    analyst = fully_answered_analyst(decisions=["approve"])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    result = wf.submit("approve")
    assert result.awaiting_input
    assert "already exists" in result.messages[-1]
    assert path.read_text(encoding="utf-8") == "previous version"

    result = wf.submit("cancel")
    assert result.status == "in_progress"
    assert path.read_text(encoding="utf-8") == "previous version"


def test_existing_artifact_is_replaced_when_user_confirms(tmp_path):
    path = artifact_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("previous version", encoding="utf-8")

    analyst = fully_answered_analyst(decisions=["approve"])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    wf.submit("approve")
    result = wf.submit("overwrite")
    assert result.status == "done"
    assert "Statement v1" in path.read_text(encoding="utf-8")


def test_submitting_after_done_does_not_change_anything(tmp_path):
    analyst = fully_answered_analyst(decisions=["approve"])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    for _ in range(8):
        wf.submit("reply")
    wf.submit("approve")
    refine_calls = analyst.refine_calls
    result = wf.submit("anything else")
    assert result.status == "done"
    assert analyst.refine_calls == refine_calls


# ---------------------------------------------------------------- persistence and resume


def test_resume_in_a_new_process_keeps_answers_and_does_not_reask(tmp_path):
    first = FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking"), ("affected-users", "Students")])],
        responses=[answered("Mornings")],
    )
    wf1 = make_workflow(tmp_path, first)
    wf1.start()
    wf1.submit("Parking, students")
    wf1.submit("Mornings")
    assert wf1.state["workflow"]["current_question"] == "user-pain-points"

    # A fresh workflow object simulates a restarted process.
    second = FakeAnalyst(responses=[answered("Long queues")])
    wf2 = make_workflow(tmp_path, second)
    start = wf2.start()
    assert start.awaiting_input
    assert start.messages[-1] == "What difficulties or challenges do users face because of this problem?"
    assert st.question_entry(wf2.state, "problem-overview")["answer"] == "Parking"
    assert st.question_entry(wf2.state, "problem-context")["answer"] == "Mornings"

    wf2.submit("Long queues")
    assert second.asked_questions == ["user-pain-points"]
    assert st.question_entry(wf2.state, "affected-users")["answer"] == "Students"


def test_state_file_records_resume_point_after_each_turn(tmp_path):
    analyst = FakeAnalyst(extractions=[extraction([("problem-overview", "P")])])
    wf = make_workflow(tmp_path, analyst)
    wf.start()
    wf.submit(DESCRIPTION)
    saved = json.loads((tmp_path / ".state" / "problem-statement.json").read_text())
    assert saved["workflow"]["resume_at"] == "process_user_response"
    assert saved["workflow"]["current_question"] == "problem-context"


def test_state_save_is_atomic_and_round_trips(tmp_path):
    s = st.new_state(SPEC)
    path = tmp_path / "x" / "state.json"
    st.save_state(path, s)
    assert st.load_state(path) == s
    assert st.load_state(tmp_path / "missing.json") is None
    assert not [p for p in path.parent.iterdir() if p.name.startswith(".tmp-")]


# ---------------------------------------------------------------- graph runner


def test_graph_rejects_unknown_route_and_detects_loops():
    from ideation_agent.core.graph import StateGraph, Turn, MAX_STEPS

    g = StateGraph()
    g.add_node("a", lambda turn: "missing")
    with pytest.raises(KeyError):
        g.run(Turn(state={}, analyst=None), "a")

    g2 = StateGraph()
    g2.add_node("a", lambda turn: "b")
    g2.add_node("b", lambda turn: "a")
    with pytest.raises(RuntimeError):
        g2.run(Turn(state={}, analyst=None), "a")
    assert MAX_STEPS > 0


def test_build_graph_registers_the_eleven_spec_nodes_and_the_two_prefill_nodes():
    from ideation_agent.core.workflow import build_graph

    assert set(build_graph().nodes) == {
        "prefill_from_background",
        "confirm_prefilled_answers",
        "initialize_artifact",
        "extract_problem_context",
        "update_question_answers",
        "check_question_completeness",
        "ask_next_question",
        "process_user_response",
        "refine_problem_statement",
        "request_approval",
        "process_improvements",
        "generate_artifact",
        "complete_workflow",
    }


# ---------------------------------------------------------------- markdown rendering


def test_markdown_marks_unknown_answers_and_escapes_table_cells():
    from ideation_agent.artifacts.problem_statement.spec import render_artifact as render_markdown

    s = st.new_state(SPEC)
    s["detail"] = "## Core problem\n\nParking is scarce."
    st.set_answer(s, "problem-overview", "Cars | bikes\nand vans", "answered")
    st.set_answer(s, "frequency", st.UNKNOWN_ANSWER, "unknown")
    out = render_markdown(s)
    assert "| What problem are you trying to solve? | Cars \\| bikes and vans |" in out
    assert "| How frequently does this problem occur? | Unknown |" in out
    assert out.count("# Problem Statement") == 1


def test_markdown_refuses_empty_statement():
    from ideation_agent.artifacts.problem_statement.spec import render_artifact as render_markdown

    with pytest.raises(ValueError):
        render_markdown(st.new_state(SPEC))
