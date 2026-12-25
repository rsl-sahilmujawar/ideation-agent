"""Session commands: /help, /status, /skip, /back, /redo. None of them needs a model call of its own."""

import json

from ideation_agent.artifacts.market_research.spec import SPEC as MR
from ideation_agent.artifacts.problem_statement.spec import QUESTION_IDS
from ideation_agent.artifacts.problem_statement.spec import SPEC as PS
from ideation_agent.core.messages import Notice
from ideation_agent.core.workflow import ArtifactWorkflow
from ideation_agent.pipeline import COMMANDS_HELP, Pipeline
from tests.fakes import FakeAnalyst, FakeMarketAnalyst, answered, extraction


def ps_analyst(n=20):
    return FakeAnalyst(
        extractions=[extraction([("problem-overview", "Parking chaos")])],
        responses=[answered(f"ps answer {i}") for i in range(n)],
        decisions=["approve", "approve"],
    )


def mr_analyst():
    return FakeMarketAnalyst(responses=[answered(f"mr answer {i}") for i in range(20)], decisions=["approve"])


def pipe_with(tmp_path, ps=None, mr=None):
    analysts = {PS.name: ps or ps_analyst(), MR.name: mr or mr_analyst()}
    pipe = Pipeline(tmp_path, lambda spec: analysts[spec.name], stages=(PS, MR))
    pipe.start()
    return pipe


def entry(state, qid):
    return next(q for q in state["questions"] if q["id"] == qid)


def approve_problem_statement(pipe):
    pipe.submit("Parking is chaos")
    for _ in range(len(QUESTION_IDS) - 1):
        pipe.submit("reply")
    return pipe.submit("yes")  # approves, writes the file, starts Market Research


# ---------------------------------------------------------------- help and unknown commands


def test_help_lists_every_command(tmp_path):
    result = pipe_with(tmp_path).submit("/help")
    assert result.messages == [COMMANDS_HELP]
    for command in ("/status", "/skip", "/back", "/redo", "/help", "/quit"):
        assert command in COMMANDS_HELP
    assert isinstance(result.messages[0], Notice)
    assert result.awaiting_input


def test_an_unknown_command_does_not_reach_the_model(tmp_path):
    ps = ps_analyst()
    pipe = pipe_with(tmp_path, ps=ps)
    result = pipe.submit("/frobnicate")
    assert result.messages[0].startswith("Unknown command /frobnicate")
    assert isinstance(result.messages[0], Notice)
    assert pipe.current.state["workflow"]["resume_at"] == "extract_problem_context"


# ---------------------------------------------------------------- status


def test_status_shows_stages_and_this_stages_answers(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    pipe.submit("/skip")
    text = pipe.submit("/status").messages[0]
    assert isinstance(text, Notice)
    assert "  ▸ 1. Problem Statement" in text
    assert "    2. Market Research" in text
    assert "Problem Statement: 1 answered, 1 unknown, 7 to go" in text
    assert "  ✓ What problem are you trying to solve?\n      Parking chaos" in text
    assert "  ? In what situation or circumstances does this problem occur?\n      Unknown" in text
    assert "  ▸ Who experiences this problem?" in text  # the question being asked now
    assert "  ○ How frequently does this problem occur?" in text


def test_status_marks_approved_stages(tmp_path):
    pipe = pipe_with(tmp_path)
    approve_problem_statement(pipe)
    text = pipe.submit("/status").messages[0]
    assert "  ✓ 1. Problem Statement" in text
    assert "  ▸ 2. Market Research" in text


# ---------------------------------------------------------------- skip


def test_skip_records_the_question_as_unknown_and_asks_the_next(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    result = pipe.submit("/skip")
    assert result.messages[0] == "Skipped: In what situation or circumstances does this problem occur?"
    assert isinstance(result.messages[0], Notice)
    assert result.messages[-1] == "Who experiences this problem?"
    assert entry(pipe.current.state, "problem-context") == {
        "id": "problem-context",
        "question": "In what situation or circumstances does this problem occur?",
        "answer": "Unknown",
        "status": "unknown",
    }


def test_skip_at_the_opening_prompt_goes_straight_to_the_questions(tmp_path):
    ps = ps_analyst()
    pipe = pipe_with(tmp_path, ps=ps)
    result = pipe.submit("/skip")
    assert result.messages[0].startswith("Skipped: the description")
    assert result.messages[-1] == "What problem are you trying to solve?"
    assert ps.extractions  # the description extraction was never called


def test_skip_on_the_last_question_moves_on_to_the_draft(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    for _ in range(len(QUESTION_IDS) - 2):
        pipe.submit("reply")
    result = pipe.submit("/skip")
    assert "Statement v1" in result.messages[-1]
    assert pipe.current.state["workflow"]["resume_at"] == "request_approval"


def test_skip_at_the_approval_step_says_there_is_nothing_to_skip(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    for _ in range(len(QUESTION_IDS) - 1):
        pipe.submit("reply")
    result = pipe.submit("/skip")
    assert result.messages[0].startswith("Nothing to skip here")
    assert pipe.current.state["workflow"]["resume_at"] == "request_approval"


# ---------------------------------------------------------------- back


def test_back_undoes_the_last_answer_and_asks_it_again(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    pipe.submit("On campus, mornings")
    assert entry(pipe.current.state, "problem-context")["status"] == "answered"

    result = pipe.submit("/back")
    assert result.messages == [
        "Undone. Back to the previous step.",
        "In what situation or circumstances does this problem occur?",
    ]
    assert isinstance(result.messages[0], Notice) and not isinstance(result.messages[1], Notice)
    assert entry(pipe.current.state, "problem-context")["status"] == "pending"
    saved = json.loads((tmp_path / ".state" / "problem-statement.json").read_text())
    assert entry(saved, "problem-context")["status"] == "pending"


def test_back_undoes_a_skip(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    pipe.submit("/skip")
    pipe.submit("/back")
    assert entry(pipe.current.state, "problem-context")["status"] == "pending"
    assert pipe.current.current_question == "problem-context"


def test_back_steps_back_repeatedly_to_the_opening_prompt(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    pipe.submit("a")
    pipe.submit("/back")
    result = pipe.submit("/back")
    assert result.messages[-1] == PS.first_prompt
    assert all(q["status"] == "pending" for q in pipe.current.state["questions"])
    result = pipe.submit("/back")
    assert result.messages[0] == "Nothing to undo in Problem Statement yet."


def test_back_survives_a_restart(tmp_path):
    pipe = pipe_with(tmp_path)
    pipe.submit("Parking is chaos")
    pipe.submit("On campus")
    pipe2 = pipe_with(tmp_path)
    pipe2.submit("/back")
    assert entry(pipe2.current.state, "problem-context")["status"] == "pending"


def test_back_at_the_start_of_a_stage_points_to_redo(tmp_path):
    pipe = pipe_with(tmp_path)
    approve_problem_statement(pipe)
    result = pipe.submit("/back")
    assert result.messages == [
        "Nothing to undo in Market Research yet. To change an approved stage, use /redo problem-statement."
    ]


def test_history_is_capped(tmp_path):
    from ideation_agent.core.workflow import MAX_HISTORY

    analyst = FakeAnalyst(extractions=[extraction([])])
    wf = ArtifactWorkflow(PS, analyst, tmp_path)
    wf.start()
    for _ in range(MAX_HISTORY + 5):
        wf.submit("")  # blank replies re-ask; each is still a recorded turn
    assert len(wf.history) == MAX_HISTORY


# ---------------------------------------------------------------- redo


def test_redo_reopens_an_approved_stage_at_its_approval_step(tmp_path):
    pipe = pipe_with(tmp_path)
    approve_problem_statement(pipe)
    pipe.submit("A parking app for campus")  # some Market Research progress

    result = pipe.submit("/redo 1")
    assert result.stage == "problem-statement"
    assert result.messages[0].startswith("Reopened Problem Statement.")
    assert "Statement v1" in result.messages[-1]
    assert result.messages[-1].endswith(PS.approval_question)
    state = pipe.current.state
    assert state["status"] == "in_progress" and not state["workflow"]["approved"]
    assert entry(state, "problem-overview")["answer"] == "Parking chaos"


def test_redo_then_approve_asks_before_overwriting_and_returns_to_the_open_stage(tmp_path):
    pipe = pipe_with(tmp_path)
    approve_problem_statement(pipe)
    pipe.submit("A parking app for campus")
    pipe.submit("/redo problem statement")

    result = pipe.submit("yes")
    assert "Reply 'overwrite'" in result.messages[-1]
    result = pipe.submit("overwrite")
    assert result.stage == "market-research"
    # Market Research picks up where it was, not from the beginning.
    assert pipe.current.state["workflow"]["initial_description"] == "A parking app for campus"


def test_redo_accepts_names_titles_and_numbers(tmp_path):
    pipe = pipe_with(tmp_path)
    approve_problem_statement(pipe)
    for arg in ("problem-statement", "Problem Statement", "1"):
        assert pipe._find_stage(arg) == 0


def test_redo_rejects_a_stage_that_is_not_approved(tmp_path):
    pipe = pipe_with(tmp_path)
    result = pipe.submit("/redo 1")
    assert result.messages[0] == "Nothing to reopen yet: no stage has been approved."
    approve_problem_statement(pipe)
    result = pipe.submit("/redo market-research")
    assert result.messages[0] == "Nothing to reopen called 'market-research'. Approved stages: 1 problem-statement."
    result = pipe.submit("/redo")
    assert result.messages[0] == "Which stage? Approved stages: 1 problem-statement. Example: /redo problem-statement"
    assert isinstance(result.messages[0], Notice)


def test_redo_warns_about_approved_later_stages(tmp_path):
    pipe = pipe_with(tmp_path)
    approve_problem_statement(pipe)
    mr_state = tmp_path / ".state" / "market-research.json"
    saved = json.loads(mr_state.read_text())
    saved["status"] = "done"
    mr_state.write_text(json.dumps(saved))
    result = pipe.submit("/redo 1")
    assert "written from the old version: Market Research" in result.messages[0]
