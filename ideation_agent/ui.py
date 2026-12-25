"""Terminal output that shows who is speaking.

- Agent text (questions, drafts, approval requests) starts with a cyan "Agent ›" label.
- Your input is marked with a "You" prompt.
- Notices from the tool (progress saved, stage approved and written) are dimmed and marked with "·".
- Each stage starts with a titled rule, so the change of stage is visible.
- Model errors are notices too, in yellow, so they stand apart from the agent's questions.
- While the model works, a spinner shows what it is doing and for how long. It is drawn only on a terminal.

Colour is used only on a terminal, and only if NO_COLOR is not set. Without colour the labels and bars remain,
so the output is still readable in a log or a pipe.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TextIO

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
CLEAR_LINE = "\r\033[K"

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPINNER_DELAY = 0.3  # seconds before the spinner appears, so instant turns do not flicker
SPINNER_INTERVAL = 0.1
MODEL_ERROR_PREFIX = "Model error:"  # kept in step with core.workflow.MODEL_ERROR_PREFIX
# Output of session commands (/help, /status, /skip, /back, /redo), kept in step with core.workflow and pipeline.
COMMAND_PREFIXES = (
    "Commands:",
    "Stages:",
    "Skipped:",
    "Nothing to",
    "Undone.",
    "Reopened",
    "Unknown command",
    "Which stage?",
)

AGENT_LABEL = "Agent"
YOU_LABEL = "You"


def is_notice(text: str) -> bool:
    """Notices from the tool itself, not questions or drafts from the agent."""
    return (
        text.startswith(
            ("All stages are complete", "Not written.", "Progress saved", MODEL_ERROR_PREFIX) + COMMAND_PREFIXES
        )
        or " approved. Written to " in text
        or text.endswith("is already approved and written.")
    )


class Spinner:
    """Redraws one line ("⠋ Drafting the Problem Statement… 12s") from a background thread until stopped."""

    def __init__(self, out: TextIO, style, label: str = "Thinking"):
        self.out = out
        self.style = style
        self.label = label
        self._stop = threading.Event()
        self._drawn = False
        self._started = time.monotonic()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()
        if self._drawn:
            self.out.write(CLEAR_LINE)
            self.out.flush()

    def _run(self) -> None:
        if self._stop.wait(SPINNER_DELAY):
            return
        frame = 0
        while not self._stop.is_set():
            elapsed = int(time.monotonic() - self._started)
            glyph = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]
            self.out.write(f"{CLEAR_LINE}  {self.style(CYAN, glyph)} {self.style(DIM, f'{self.label}… {elapsed}s')}")
            self.out.flush()
            self._drawn = True
            frame += 1
            self._stop.wait(SPINNER_INTERVAL)


class Terminal:
    def __init__(self, out: TextIO = sys.stdout, color: bool | None = None, animate: bool | None = None):
        self.out = out
        if color is None:
            color = out.isatty() and "NO_COLOR" not in os.environ
        self.color = color
        self.animate = out.isatty() if animate is None else animate
        self._spinner: Spinner | None = None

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
        code = YELLOW if message.startswith(MODEL_ERROR_PREFIX) else DIM
        self._print()
        for line in message.splitlines() or [""]:
            self._print(f"  {self._style(code, '· ' + line)}")

    @contextmanager
    def working(self, label: str = "Thinking") -> Iterator[None]:
        """Show a spinner while the block runs. Does nothing when output is not a terminal."""
        if not self.animate:
            yield
            return
        self._spinner = Spinner(self.out, self._style, label)
        self._spinner.start()
        try:
            yield
        finally:
            self._spinner.stop()
            self._spinner = None

    def status(self, label: str) -> None:
        """Change the spinner's label, e.g. to the step the model is on. Safe to call with no spinner running."""
        if self._spinner is not None:
            self._spinner.label = label

    def ask(self) -> str:
        """Prompt for the user's reply. Raises EOFError or KeyboardInterrupt as input() does."""
        label = self._style(GREEN + BOLD, YOU_LABEL)
        return input(f"\n  {label} › ")
