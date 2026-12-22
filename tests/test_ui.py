"""Terminal display: agent text is labelled, notices are separated, colour stays off without a terminal."""

import io

from ideation_agent.ui import Terminal, is_notice


def _term(color=False):
    buf = io.StringIO()
    return Terminal(buf, color=color), buf


def test_agent_message_has_label_and_indented_continuation_lines():
    term, buf = _term()
    term.agent(["First line\nsecond line"])
    lines = buf.getvalue().splitlines()
    assert "  Agent › First line" in lines
    assert any(line.startswith(" " * 9) and "second line" in line for line in lines)


def test_notices_are_not_mistaken_for_agent_questions():
    assert is_notice("Problem Statement approved. Written to /x/ideation/problem-statement.md")
    assert is_notice("All stages are complete. Artifacts are in /x/ideation")
    assert is_notice("Not written. The existing file was kept and the workflow is still open.")
    assert is_notice("Progress saved. Run again with the same --project to resume.")
    assert not is_notice("What problem are you trying to solve?")
    assert not is_notice("Statement v1 covering 9 answers")


def test_notice_is_marked_with_a_dot():
    term, buf = _term()
    term.notice("Progress saved.")
    assert "  · Progress saved." in buf.getvalue()


def test_stage_title_is_printed_as_a_rule():
    term, buf = _term()
    term.stage("Market Research")
    assert "──── Market Research ────" in buf.getvalue()


def test_no_escape_codes_when_colour_is_off():
    term, buf = _term(color=False)
    term.stage("Business Goals")
    term.agent(["Question?"])
    term.notice("Saved.")
    assert "\033[" not in buf.getvalue()


def test_colour_adds_escape_codes_when_on():
    term, buf = _term(color=True)
    term.agent(["Question?"])
    assert "\033[" in buf.getvalue()


def test_colour_is_off_for_a_non_terminal_stream_by_default():
    buf = io.StringIO()
    term = Terminal(buf)
    term.agent(["Question?"])
    assert "\033[" not in buf.getvalue()
