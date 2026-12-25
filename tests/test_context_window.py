"""The context window: set explicitly on every call, and a prompt that would not fit is refused, not cut."""

import pytest

from ideation_agent.__main__ import _parse_args
from ideation_agent.artifacts.problem_statement.spec import SPEC
from ideation_agent.core.agent import StrandsArtifactAgent
from ideation_agent.core.analyst import Decision
from ideation_agent.core.errors import AnalystError
from ideation_agent.core.providers import OLLAMA


def test_every_call_asks_ollama_for_the_configured_window():
    assert StrandsArtifactAgent(SPEC)._model.config["options"] == {"num_ctx": OLLAMA.default_num_ctx}
    assert StrandsArtifactAgent(SPEC, num_ctx=32768)._model.config["options"] == {"num_ctx": 32768}


def test_cli_flag_and_environment_set_the_window(monkeypatch):
    assert _parse_args(["--project", "p"]).num_ctx == OLLAMA.default_num_ctx
    assert _parse_args(["--project", "p", "--num-ctx", "8192"]).num_ctx == 8192
    monkeypatch.setenv("IDEATION_NUM_CTX", "65536")
    assert _parse_args(["--project", "p"]).num_ctx == 65536


def test_a_prompt_too_large_for_the_window_is_refused_before_any_call(monkeypatch):
    agent = StrandsArtifactAgent(SPEC, num_ctx=4096, retry_delay=0)
    called = []
    monkeypatch.setattr(agent, "_agent", lambda tools=None: called.append(1))
    with pytest.raises(AnalystError, match=r"--num-ctx 16384"):
        agent.decide("x" * 40_000, "yes")  # about 10,000 tokens, plus the reply reserve
    assert called == []


def test_a_prompt_that_fits_goes_through(monkeypatch):
    agent = StrandsArtifactAgent(SPEC, num_ctx=4096, retry_delay=0)

    class Fake:
        def structured_output(self, model, prompt):
            return Decision(decision="approve")

    monkeypatch.setattr(agent, "_agent", lambda tools=None: Fake())
    assert agent.decide("short draft", "yes").decision == "approve"


def test_the_suggested_window_covers_what_is_needed(monkeypatch):
    agent = StrandsArtifactAgent(SPEC, num_ctx=4096, retry_delay=0)
    with pytest.raises(AnalystError, match=r"--num-ctx 65536"):
        agent.decide("x" * 200_000, "yes")  # about 50,000 tokens
