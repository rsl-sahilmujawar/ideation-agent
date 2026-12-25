"""The entry point: options, clean errors, the log file, and one short session with a scripted analyst."""

import logging

import pytest

from ideation_agent import __main__ as cli
from tests.fakes import FakeAnalyst


@pytest.fixture(autouse=True)
def _restore_logging():
    package = logging.getLogger("ideation_agent")
    before = (package.handlers[:], package.level, package.propagate)
    yield
    for handler in set(package.handlers) - set(before[0]):
        handler.close()
    package.handlers, package.level, package.propagate = before


def _session(monkeypatch, *replies):
    remaining = list(replies)

    def ask(prompt=""):
        if not remaining:
            raise EOFError
        return remaining.pop(0)

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr(cli, "StrandsArtifactAgent", lambda *a, **k: FakeAnalyst())


@pytest.mark.parametrize("value", ["abc", "0", "-5"])
def test_a_bad_context_window_in_the_environment_is_a_usage_error(monkeypatch, capsys, value):
    monkeypatch.setenv("IDEATION_NUM_CTX", value)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--project", "p"])
    assert exc.value.code == 2
    assert "--num-ctx" in capsys.readouterr().err


def test_a_session_shows_the_stage_and_saves_on_quit(monkeypatch, tmp_path):
    out = []
    monkeypatch.setattr(cli.Terminal, "_print", lambda self, line="": out.append(line))
    _session(monkeypatch, "/status", "/quit")
    assert cli.main(["--project", str(tmp_path)]) == 0
    text = "\n".join(out)
    assert "Problem Statement" in text and "Stages:" in text and cli.SAVED in text


def test_damaged_progress_is_reported_without_a_traceback(monkeypatch, tmp_path):
    out = []
    monkeypatch.setattr(cli.Terminal, "_print", lambda self, line="": out.append(line))
    _session(monkeypatch)
    state = tmp_path / ".state" / "problem-statement.json"
    state.parent.mkdir()
    state.write_text("{broken", encoding="utf-8")
    assert cli.main(["--project", str(tmp_path)]) == 1
    assert "Error: Cannot read saved progress" in "\n".join(out)
    assert state.read_text(encoding="utf-8") == "{broken"


def test_the_log_file_gets_failures_but_not_their_text(monkeypatch, tmp_path):
    from ideation_agent.artifacts.problem_statement.spec import SPEC
    from ideation_agent.core.agent import StrandsArtifactAgent
    from ideation_agent.core.errors import AnalystError

    log = tmp_path / "logs" / "run.log"
    cli._log_to(log)
    agent = StrandsArtifactAgent(SPEC, retries=0)

    def fail():
        raise ValueError("the user's private words")

    with pytest.raises(AnalystError):
        agent._call("Reading your answer", fail)
    text = log.read_text(encoding="utf-8")
    assert "Reading your answer: attempt 1 failed (ValueError)" in text
    assert "private words" not in text
