"""Market Research with web tools: findings need a URL, the research step feeds the draft, and tools are wired."""

from ideation_agent.artifacts.market_research.spec import SPEC, MarketDraft, WebFinding, render_body
from ideation_agent.core import state as st
from ideation_agent.core.agent import StrandsArtifactAgent
from ideation_agent.tools import web_fetch, web_search


def _state(draft: dict) -> dict:
    s = st.new_state(SPEC)
    st.set_answer(s, "market-definition", "Campus parking", st.ANSWERED)
    s["draft"] = draft
    return s


def _draft(findings: list[dict]) -> dict:
    return MarketDraft(definition="Campus parking.", web_findings=[WebFinding(**f) for f in findings]).model_dump()


def test_spec_declares_the_two_web_tools():
    assert SPEC.tools == (web_search, web_fetch)


def test_finding_with_a_url_is_shown_with_its_source():
    body = render_body(
        _state(
            _draft(
                [
                    {
                        "statement": "Students spend 30 minutes a day searching.",
                        "url": "https://example.com/study",
                        "kind": "trend",
                    }
                ]
            )
        )
    )
    assert "- Students spend 30 minutes a day searching. (trend) Source: https://example.com/study" in body
    assert "- Web: https://example.com/study" in body


def test_finding_without_a_url_is_dropped():
    body = render_body(_state(_draft([{"statement": "Parking demand doubled.", "url": "", "kind": "market_size"}])))
    assert "Parking demand doubled." not in body
    assert "No web findings with a source were recorded." in body


def test_finding_with_a_non_web_url_is_dropped():
    body = render_body(_state(_draft([{"statement": "Local figure.", "url": "file:///tmp/x.txt", "kind": "other"}])))
    assert "Local figure." not in body


def test_model_numbers_in_a_web_finding_are_not_marked_unverified():
    body = render_body(
        _state(
            _draft(
                [{"statement": "About 12000 students commute.", "url": "https://example.com/a", "kind": "market_size"}]
            )
        )
    )
    assert "About 12000 students commute. (market_size) Source: https://example.com/a" in body
    assert "[UNVERIFIED]" not in body.split("## Web Findings")[1].split("## Sources")[0]


def test_research_findings_reach_the_draft_prompt(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "test-key")
    agent = StrandsArtifactAgent(SPEC)
    seen = {}
    monkeypatch.setattr(agent, "_research", lambda questions, background: "- Finding one | https://example.com/1")

    def fake_structured(model, prompt):
        seen["prompt"] = prompt
        return MarketDraft(definition="x")

    monkeypatch.setattr(agent, "_structured", fake_structured)
    agent.refine([{"id": "market-definition", "question": "q", "answer": "a", "status": "answered"}], None)
    assert "Web research findings" in seen["prompt"]
    assert "- Finding one | https://example.com/1" in seen["prompt"]


def test_specs_without_tools_skip_the_research_step(monkeypatch):
    from ideation_agent.artifacts.problem_statement.spec import SPEC as PS

    agent = StrandsArtifactAgent(PS)
    called = []
    monkeypatch.setattr(agent, "_research", lambda *a: called.append(1) or "")
    monkeypatch.setattr(agent, "_structured", lambda model, prompt: PS.draft_model(statement="x"))
    agent.refine([], None)
    assert called == []


def test_without_a_search_key_research_is_skipped(monkeypatch):
    # Every search would fail, and llama3.1 retried the failing search more than 50 times in one step.
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    agent = StrandsArtifactAgent(SPEC)
    called = []
    monkeypatch.setattr(agent, "_research", lambda *a: called.append(1) or "")
    monkeypatch.setattr(agent, "_structured", lambda model, prompt: MarketDraft(definition="x"))
    agent.refine([], None)
    assert called == []


def test_with_a_search_key_research_runs(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "test-key")
    agent = StrandsArtifactAgent(SPEC)
    called = []
    monkeypatch.setattr(agent, "_research", lambda *a: called.append(1) or "")
    monkeypatch.setattr(agent, "_structured", lambda model, prompt: MarketDraft(definition="x"))
    agent.refine([], None)
    assert called == [1]


class _Event:
    def __init__(self, agent):
        self.agent = agent
        self.cancel_tool = False


class _Agent:
    def __init__(self):
        self.cancelled = []

    def cancel(self, **kwargs):
        self.cancelled.append(kwargs)


def test_tool_budget_allows_the_limit_then_cancels_and_stops_the_loop():
    from ideation_agent.core.agent import ToolBudget

    budget, agent = ToolBudget(limit=2), _Agent()
    events = [_Event(agent) for _ in range(3)]
    for event in events:
        budget.before_tool_call(event)
    assert [e.cancel_tool for e in events[:2]] == [False, False]
    assert events[2].cancel_tool.startswith("Tool limit of 2 calls reached")
    assert agent.cancelled == [{"after_current_tools": True}]
    assert budget.exhausted


def test_tool_budget_registers_for_tool_calls():
    from strands.hooks import BeforeToolCallEvent

    from ideation_agent.core.agent import ToolBudget

    registered = []

    class Registry:
        def add_callback(self, event_type, callback):
            registered.append(event_type)

    ToolBudget(3).register_hooks(Registry())
    assert registered == [BeforeToolCallEvent]
