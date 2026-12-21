"""Interactive Problem Statement workflow.

    python -m ideation_agent --project ./my-project [--model llama3.1:latest]

Writes <project>/ideation/problem-statement.md when approved, and saves progress to
<project>/.state/problem-statement.json after every turn. Re-running with the same
--project resumes from the saved state. Type /quit to stop; progress is kept.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .agent import DEFAULT_HOST, DEFAULT_MODEL, StrandsProblemStatementAgent
from .workflow import ProblemStatementWorkflow


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ideation_agent", description="Problem Statement workflow.")
    p.add_argument("--project", type=Path, required=True, help="Project root. Artifact goes to <project>/ideation/.")
    p.add_argument("--model", default=os.environ.get("IDEATION_MODEL", DEFAULT_MODEL), help="Ollama model name.")
    p.add_argument("--host", default=os.environ.get("OLLAMA_HOST", DEFAULT_HOST), help="Ollama host URL.")
    return p.parse_args(argv)


def _show(messages: list[str]) -> None:
    for message in messages:
        print(f"\n{message}\n")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    project: Path = args.project
    project.mkdir(parents=True, exist_ok=True)

    analyst = StrandsProblemStatementAgent(model_id=args.model, host=args.host)
    workflow = ProblemStatementWorkflow.for_project(project, analyst)
    result = workflow.start()
    _show(result.messages)

    while result.status != "done":
        try:
            text = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print("\nProgress saved. Run again with the same --project to resume.")
            return 0
        if text.strip() == "/quit":
            print("Progress saved. Run again with the same --project to resume.")
            return 0
        result = workflow.submit(text)
        _show(result.messages)

    print(f"Done. Artifact: {workflow.output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
