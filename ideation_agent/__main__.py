"""The single entry point for the ideation agent.

    python -m ideation_agent --project ./my-project [--model llama3.1:latest] [--host http://localhost:11434]
                             [--num-ctx 16384]

Runs the whole pipeline in the order defined by artifacts.STAGES.
Artifacts go to <project>/ideation/. Progress is saved after every turn in <project>/.state/.
Re-running with the same --project resumes. Type /help for commands, /quit to stop; progress is kept.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .artifacts import STAGES
from .core.agent import DEFAULT_HOST, DEFAULT_MODEL, DEFAULT_NUM_CTX
from .pipeline import Pipeline, PipelineResult
from .ui import Terminal, is_notice


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ideation_agent", description="Run the ideation pipeline for a project.")
    p.add_argument("--project", type=Path, required=True, help="Project root. Artifacts go to <project>/ideation/.")
    p.add_argument("--model", default=os.environ.get("IDEATION_MODEL", DEFAULT_MODEL), help="Ollama model name.")
    p.add_argument("--host", default=os.environ.get("OLLAMA_HOST", DEFAULT_HOST), help="Ollama host URL.")
    p.add_argument(
        "--num-ctx",
        type=int,
        default=int(os.environ.get("IDEATION_NUM_CTX", DEFAULT_NUM_CTX)),
        help=f"Context window in tokens asked of Ollama (default {DEFAULT_NUM_CTX}). Larger uses more memory.",
    )
    return p.parse_args(argv)


HINT = "Type /help for commands: /status, /skip, /back, /redo, /quit."
SAVED = "Progress saved. Run again with the same --project to resume."
TITLES = {spec.name: spec.title for spec in STAGES}


def _show(term: Terminal, result: PipelineResult, shown_stage: str | None) -> str | None:
    """Print one result. Agent messages are grouped under one header, and a stage's title is printed
    before its first agent message, so a notice about the finished stage stays above the next title.
    Returns the stage shown last."""
    pending: list[str] = []

    def flush() -> None:
        nonlocal shown_stage
        if not pending:
            return
        if result.stage is not None and result.stage != shown_stage:
            term.stage(TITLES.get(result.stage, result.stage))
            shown_stage = result.stage
        term.agent(pending)
        pending.clear()

    for message in result.messages:
        if is_notice(message):
            flush()
            term.notice(message)
        else:
            pending.append(message)
    flush()
    return shown_stage


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    args.project.mkdir(parents=True, exist_ok=True)

    term = Terminal()
    pipeline = Pipeline(
        args.project,
        analyst_factory=lambda stage: stage.make_analyst(
            model_id=args.model, host=args.host, status=term.status, num_ctx=args.num_ctx
        ),
    )
    result = pipeline.start()
    if result.status != "done":
        term.notice(HINT)
    shown = _show(term, result, None)

    while result.status != "done":
        try:
            text = term.ask()
        except (EOFError, KeyboardInterrupt):
            term.notice(SAVED)
            return 0
        if text.strip() == "/quit":
            term.notice(SAVED)
            return 0
        try:
            with term.working():
                result = pipeline.submit(text)
        except KeyboardInterrupt:
            # State is saved only at the end of a turn, so the interrupted turn is simply not recorded.
            term.notice(f"{SAVED} Your last message was not recorded.")
            return 0
        shown = _show(term, result, shown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
