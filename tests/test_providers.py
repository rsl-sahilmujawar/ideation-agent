"""Choosing the model service. Groq is tested against a local stand-in for its API: real client, no key."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ideation_agent import __main__ as cli
from ideation_agent.artifacts import STAGES
from ideation_agent.artifacts.problem_statement.spec import SPEC
from ideation_agent.core.agent import StrandsArtifactAgent
from ideation_agent.core.errors import AnalystError, ProviderError
from ideation_agent.core.providers import GROQ, OLLAMA


@pytest.fixture
def groq_api(monkeypatch):
    """A local HTTP server that records requests and gives the scripted (status, body) replies in order."""
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    requests, replies = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers["Authorization"], body))
            status, reply = replies.pop(0) if len(replies) > 1 else replies[0]
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("retry-after-ms", "1")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/openai/v1", requests, replies
    server.shutdown()
    server.server_close()


def _completion(content):
    message = {"role": "assistant", "content": json.dumps(content)}
    choice = {"index": 0, "finish_reason": "stop", "message": message}
    return 200, {"id": "1", "object": "chat.completion", "created": 1, "model": "m", "choices": [choice]}


def _agent(host, spec=SPEC, retries=0):
    return StrandsArtifactAgent(spec, host=host, provider=GROQ, retries=retries, retry_delay=0)


def test_groq_is_asked_for_schema_output_and_the_reply_is_parsed(groq_api):
    host, requests, replies = groq_api
    replies.append(_completion({"decision": "approve"}))
    assert _agent(host).decide("draft", "fine by me").decision == "approve"
    path, authorization, body = requests[0]
    assert path == "/openai/v1/chat/completions"
    assert authorization == "Bearer test-key"
    assert body["model"] == GROQ.default_model
    assert body["response_format"]["type"] == "json_schema"
    assert SPEC.system_prompt in json.dumps(body["messages"], ensure_ascii=False).replace("\\n", "\n")


def _objects(schema):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            yield schema
        for value in schema.values():
            yield from _objects(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from _objects(value)


@pytest.mark.parametrize("spec", STAGES, ids=lambda s: s.name)
def test_every_draft_is_sent_as_a_schema_groq_accepts_in_strict_mode(groq_api, monkeypatch, spec):
    host, requests, replies = groq_api
    replies.append((400, {"error": {"message": "stop here"}}))
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)  # no research step
    with pytest.raises(AnalystError):
        _agent(host, spec).refine([], None)
    sent = requests[0][2]["response_format"]["json_schema"]
    assert sent["strict"] is True
    objects = list(_objects(sent["schema"]))
    assert objects
    for item in objects:
        assert item["additionalProperties"] is False
        assert set(item["required"]) == set(item["properties"])


def test_a_rate_limit_is_waited_out(groq_api):
    host, requests, replies = groq_api
    replies += [(429, {"error": {"message": "Rate limit"}}), _completion({"decision": "improve"})]
    assert _agent(host).decide("draft", "hm").decision == "improve"
    assert len(requests) == 2


@pytest.mark.parametrize(
    "status, message, expected",
    [
        (401, "Invalid API Key", "GROQ_API_KEY"),
        (404, "The model does not exist", "--model"),
        (413, "Request too large: rate_limit_exceeded", "larger than Groq accepts"),
    ],
)
def test_a_permanent_failure_is_explained_and_not_retried(groq_api, status, message, expected):
    host, requests, replies = groq_api
    replies.append((status, {"error": {"message": message}}))
    with pytest.raises(AnalystError, match=expected):
        _agent(host, retries=2).decide("draft", "fine")
    assert len(requests) == 1


def test_a_lasting_rate_limit_and_a_lost_connection_are_explained(groq_api):
    host, _, replies = groq_api
    replies.append((429, {"error": {"message": "Rate limit"}}))
    with pytest.raises(AnalystError, match="rate limit was reached"):
        _agent(host).decide("draft", "fine")

    class APIConnectionError(Exception):
        pass

    assert "internet connection" in GROQ.describe_failure(APIConnectionError("x"), "m", "h")


def test_a_missing_key_is_reported_before_anything_is_sent(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ProviderError, match="GROQ_API_KEY"):
        StrandsArtifactAgent(SPEC, provider=GROQ)


# ---------------------------------------------------------------- options


@pytest.fixture
def _clean_env(monkeypatch):
    for name in ("IDEATION_PROVIDER", "IDEATION_MODEL", "IDEATION_NUM_CTX", "OLLAMA_HOST"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.usefixtures("_clean_env")
def test_ollama_is_the_default_and_each_provider_brings_its_own_defaults(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://box:11434")
    args = cli._parse_args(["--project", "p"])
    assert (args.provider, args.model, args.host) == ("ollama", OLLAMA.default_model, "http://box:11434")
    args = cli._parse_args(["--project", "p", "--provider", "groq"])
    assert (args.model, args.host, args.num_ctx) == (GROQ.default_model, GROQ.default_host, GROQ.default_num_ctx)


@pytest.mark.usefixtures("_clean_env")
def test_the_provider_can_come_from_the_environment_and_is_checked(monkeypatch):
    monkeypatch.setenv("IDEATION_PROVIDER", "groq")
    assert cli._parse_args(["--project", "p"]).provider == "groq"
    monkeypatch.setenv("IDEATION_PROVIDER", "nope")
    with pytest.raises(SystemExit):
        cli._parse_args(["--project", "p"])


@pytest.mark.usefixtures("_clean_env")
def test_the_user_is_told_when_answers_leave_the_machine(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    out = []
    monkeypatch.setattr(cli.Terminal, "_print", lambda self, line="": out.append(line))
    monkeypatch.setattr("builtins.input", lambda prompt="": "/quit")
    cli.main(["--project", str(tmp_path), "--provider", "groq"])
    assert any("are sent to https://api.groq.com" in line for line in out)
    out.clear()
    cli.main(["--project", str(tmp_path)])
    assert not any("sent to" in line for line in out)
