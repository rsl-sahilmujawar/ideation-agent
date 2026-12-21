"""A minimal StateGraph runner: named nodes, conditional routing, pause and resume.

Each node is a function `node(turn) -> next_node_name`. The returned name is the
conditional edge. Two sentinels end a run:

- PAUSE: the workflow needs a user reply. The node has already stored
  `workflow.resume_at` (the node to run next turn) and the prompt to show.
- END: the workflow has finished.

A run starts at `resume_at` and receives the user's text, if any, on the entry
node only. Nodes that need text call `turn.consume()`; if there is none they pause.
Only the state dict is persisted between turns, so an interrupted process resumes
from the saved `resume_at`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

PAUSE = "__pause__"
END = "__end__"
MAX_STEPS = 50  # guard against a routing loop; a healthy run takes a handful of steps per turn


@dataclass
class Turn:
    """Everything a node may read or write during one user turn."""

    state: dict[str, Any]
    analyst: Any
    user_text: str | None = None
    messages: list[str] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)

    def consume(self) -> str | None:
        text, self.user_text = self.user_text, None
        return text

    def say(self, message: str) -> None:
        self.messages.append(message)

    def pause(self, resume_at: str, prompt: str | None = None) -> str:
        """Record where to resume and what to ask; return the PAUSE sentinel."""
        self.state["workflow"]["resume_at"] = resume_at
        if prompt is not None:
            self.state["workflow"]["prompt"] = prompt
            self.say(prompt)
        return PAUSE


NodeFn = Callable[[Turn], str]


class StateGraph:
    def __init__(self) -> None:
        self._nodes: dict[str, NodeFn] = {}

    def add_node(self, name: str, fn: NodeFn) -> None:
        if name in self._nodes:
            raise ValueError(f"duplicate node: {name}")
        self._nodes[name] = fn

    @property
    def nodes(self) -> tuple[str, ...]:
        return tuple(self._nodes)

    def run(self, turn: Turn, start: str) -> str:
        """Run nodes from `start` until PAUSE or END. Returns the sentinel reached."""
        if start not in self._nodes:
            raise KeyError(f"unknown node: {start}")
        current = start
        for _ in range(MAX_STEPS):
            next_name = self._nodes[current](turn)
            if next_name in (PAUSE, END):
                return next_name
            if next_name not in self._nodes:
                raise KeyError(f"node {current!r} routed to unknown node {next_name!r}")
            current = next_name
        raise RuntimeError(f"workflow exceeded {MAX_STEPS} steps; possible routing loop at {current!r}")
