"""Model failures: the agent retries, then raises AnalystError; the workflow keeps the user where they were.
Also the terminal spinner that shows what the model is doing."""

import io
import json
import time

import pytest

from ideation_agent.artifacts.problem_statement.spec import QUESTION_IDS, SPEC
from ideation_agent.core.agent import StrandsArtifactAgent
from ideation_agent.core.analyst import Decision, ExtractionResult
from ideation_agent.core.errors import AnalystError
from ideation_agent.core.messages import ErrorNotice
from ideation_agent.core.providers import OLLAMA
from ideation_agent.core.workflow import ArtifactWorkflow
from ideation_agent.ui import Terminal
from tests.fakes import FakeAnalyst, answered, extraction

# ---------------------------------------------------------------- agent retries


class _FlakyAgent:
    """Stands in for a Strands Agent: fails `failures` times, then returns `result`."""

    def __init__(self, failures, result, error=None):
        self.failures = failures
        self.result = result
        self.error = error or RuntimeError("bad JSON")
        self.calls = 0

    def structured_output(self, model, prompt):
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error
        return self.result


def _agent(monkeypatch, fake, retries=2):
    labels = []
    agent = StrandsArtifactAgent(SPEC, status=labels.append, retries=retries, retry_delay=0)
    monkeypatch.setattr(agent, "_agent", lambda tools=None: fake)
    return agent, labels


def test_a_failed_call_is_retried_and_then_succeeds(monkeypatch):
    fake = _FlakyAgent(failures=2, result=Decision(decision="approve"))
    agent, labels = _agent(monkeypatch, fake)
    assert agent.decide("preview", "fine").decision == "approve"
    assert fake.calls == 3
    assert labels == ["Reading your reply", "Reading your reply (retry 1 of 2)", "Reading your reply (retry 2 of 2)"]


def test_after_every_retry_fails_an_analyst_error_is_raised(monkeypatch):
    fake = _FlakyAgent(failures=99, result=None)
    agent, _ = _agent(monkeypatch, fake)
    with pytest.raises(AnalystError, match="did not return a usable reply"):
        agent.extract_context("text", [], None)
    assert fake.calls == 3


def test_a_missing_model_is_not_retried(monkeypatch):
    class ResponseError(Exception):
        status_code = 404

    fake = _FlakyAgent(failures=99, result=None, error=ResponseError("model 'x' not found"))
    agent, _ = _agent(monkeypatch, fake)
    with pytest.raises(AnalystError, match="ollama pull"):
        agent.decide("preview", "ok")
    assert fake.calls == 1


def test_status_labels_name_the_step(monkeypatch):
    fake = _FlakyAgent(failures=0, result=SPEC.draft_model(statement="x"))
    agent, labels = _agent(monkeypatch, fake)
    agent.refine([], None)
    fake.result = ExtractionResult()
    agent.extract_context("text", [], None)
    assert labels == ["Drafting the Problem Statement", "Reading your description"]


def test_connection_failures_point_at_ollama_serve():
    class ConnectError(Exception):
        pass

    message = OLLAMA.describe_failure(ConnectError("boom"), "llama3.1", "http://localhost:11434")
    assert "ollama serve" in message and "http://localhost:11434" in message
    assert "ollama serve" in OLLAMA.describe_failure(ConnectionRefusedError("refused"), "m", "h")


# ---------------------------------------------------------------- workflow recovery


class _FailingAnalyst(FakeAnalyst):
    """Raises AnalystError from interpret_response while `failing` is set."""

    failing = False

    def interpret_response(self, question, user_text, questions, background=None):
        if self.failing:
            raise AnalystError("Could not reach Ollama at http://localhost:11434.")
        return super().interpret_response(question, user_text, questions, background)


def test_a_model_failure_keeps_the_user_at_the_same_question(tmp_path):
    analyst = _FailingAnalyst(
        extractions=[extraction([("problem-overview", "Parking is hard to find")])],
        responses=[answered("Mornings on campus")],
    )
    wf = ArtifactWorkflow(SPEC, analyst, tmp_path)
    wf.start()
    wf.submit("Parking is hard to find")
    state_file = tmp_path / ".state" / "problem-statement.json"
    before = json.loads(state_file.read_text())
    assert before["workflow"]["current_question"] == QUESTION_IDS[1]

    analyst.failing = True
    result = wf.submit("Mornings on campus")
    assert result.awaiting_input
    assert result.messages[0].startswith("Model error: Could not reach Ollama")
    assert "Send it again" in result.messages[0]
    assert isinstance(result.messages[0], ErrorNotice)
    assert wf.state == before
    assert json.loads(state_file.read_text()) == before

    analyst.failing = False
    result = wf.submit("Mornings on campus")
    assert wf.state["questions"][1]["answer"] == "Mornings on campus"
    assert wf.state["workflow"]["current_question"] == QUESTION_IDS[2]


# ---------------------------------------------------------------- spinner


def test_no_spinner_when_output_is_not_a_terminal():
    buf = io.StringIO()
    term = Terminal(buf)
    with term.working():
        time.sleep(0.4)
    assert buf.getvalue() == ""


def test_spinner_shows_the_current_step_and_clears_its_line():
    buf = io.StringIO()
    term = Terminal(buf, color=False, animate=True)
    with term.working():
        term.status("Drafting the Problem Statement")
        time.sleep(0.5)
    out = buf.getvalue()
    assert "Drafting the Problem Statement… 0s" in out
    assert out.endswith("\r\033[K")


def test_status_without_a_spinner_does_nothing():
    buf = io.StringIO()
    Terminal(buf, animate=True).status("Reading your answer")
    assert buf.getvalue() == ""


def test_model_errors_are_shown_in_yellow():
    buf = io.StringIO()
    Terminal(buf, color=True).notice(ErrorNotice("Model error: boom"))
    assert "\033[33m" in buf.getvalue()
