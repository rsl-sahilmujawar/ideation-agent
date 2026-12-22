"""Terminal output that shows who is speaking.

- Agent text (questions, drafts, approval requests) starts with a cyan "Agent ›" label.
- Your input is marked with a "You" prompt.
- Notices from the tool (progress saved, stage approved and written) are dimmed and marked with "·".
- Each stage starts with a titled rule, so the change of stage is visible.

Colour is used only on a terminal, and only if NO_COLOR is not set. Without colour the labels and bars remain,
so the output is still readable in a log or a pipe.
"""

from __future__ import annotations

import os
import sys
from typing import TextIO

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"

AGENT_LABEL = "Agent"
YOU_LABEL = "You"


def is_notice(text: str) -> bool:
    """Notices from the tool itself, not questions or drafts from the agent."""
    return (
        text.startswith(("All stages are complete", "Not written.", "Progress saved"))
        or " approved. Written to " in text
        or text.endswith("is already approved and written.")
    )


class Terminal:
    def __init__(self, out: TextIO = sys.stdout, color: bool | None = None):
        self.out = out
        if color is None:
            color = out.isatty() and "NO_COLOR" not in os.environ
        self.color = color

    def _style(self, code: str, text: str) -> str:
        return f"{code}{text}{RESET}" if self.color else text

    def _print(self, line: str = "") -> None:
        self.out.write(line + "\n")

    def stage(self, title: str) -> None:
        self._print()
        self._print(self._style(BOLD, f"──── {title} ────"))

    def agent(self, messages: list[str]) -> None:
        """Each agent message starts with an inline "Agent ›" label; continuation lines are indented under it."""
        label = self._style(CYAN + BOLD, AGENT_LABEL)
        indent = " " * (len(AGENT_LABEL) + 4)
        for message in messages:
            self._print()
            for n, line in enumerate(message.splitlines() or [""]):
                if n == 0:
                    self._print(f"  {label} {self._style(CYAN, '›')} {line}".rstrip())
                else:
                    self._print(f"  {indent}{line}".rstrip())

    def notice(self, message: str) -> None:
        self._print()
        for line in message.splitlines() or [""]:
            self._print(f"  {self._style(DIM, '· ' + line)}")

    def ask(self) -> str:
        """Prompt for the user's reply. Raises EOFError or KeyboardInterrupt as input() does."""
        label = self._style(GREEN + BOLD, YOU_LABEL)
        return input(f"\n  {label} › ")
