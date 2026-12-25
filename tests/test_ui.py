"""Terminal display: agent text is labelled, notices are separated, colour stays off without a terminal."""

import io

from ideation_agent.core.messages import ErrorNotice, Notice
from ideation_agent.ui import DIM, YELLOW, Terminal


def _term(color=False):
    buf = io.StringIO()
    return Terminal(buf, color=color), buf


def test_agent_message_has_label_and_indented_continuation_lines():
    term, buf = _term()
    term.agent(["First line\nsecond line"])
    lines = buf.getvalue().splitlines()
    assert "  Agent › First line" in lines
    assert any(line.startswith(" " * 9) and "second line" in line for line in lines)


def test_error_notice_is_yellow_and_other_notices_are_dim():
    term, buf = _term(color=True)
    term.notice(ErrorNotice("Model error: x"))
    term.notice(Notice("Progress saved."))
    assert f"{YELLOW}· Model error: x" in buf.getvalue()
    assert f"{DIM}· Progress saved." in buf.getvalue()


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
