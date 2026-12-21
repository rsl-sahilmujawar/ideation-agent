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
from .business_goals_agent import DEFAULT_HOST as BUSINESS_GOALS_DEFAULT_HOST
from .business_goals_agent import DEFAULT_MODEL as BUSINESS_GOALS_DEFAULT_MODEL
from .business_goals_agent import StrandsBusinessGoalsAgent
from .business_goals_workflow import BusinessGoalsWorkflow
from .workflow import ProblemStatementWorkflow


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ideation_agent", description="Problem Statement workflow.")
    p.add_argument("--project", type=Path, required=True, help="Project root. Artifact goes to <project>/ideation/.")
    p.add_argument("--model", default=os.environ.get("IDEATION_MODEL", DEFAULT_MODEL), help="Ollama model name.")
    p.add_argument("--host", default=os.environ.get("OLLAMA_HOST", DEFAULT_HOST), help="Ollama host URL.")
    p.add_argument(
        "--phase",
        choices=("problem-statement", "business-goals"),
        default="problem-statement",
        help="AIDLC Inception workflow phase.",
    )
    return p.parse_args(argv)


def _show(messages: list[str]) -> None:
    for message in messages:
        print(f"\n{message}\n")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    project: Path = args.project
    project.mkdir(parents=True, exist_ok=True)

    if args.phase == "business-goals":
        analyst = StrandsBusinessGoalsAgent(
            model_id=os.environ.get("IDEATION_MODEL", BUSINESS_GOALS_DEFAULT_MODEL)
            if args.model == DEFAULT_MODEL
            else args.model,
            host=args.host,
        )
        workflow = BusinessGoalsWorkflow.for_project(project, analyst)
        completed_message = "Business goals approved"
    else:
        analyst = StrandsProblemStatementAgent(model_id=args.model, host=args.host)
        workflow = ProblemStatementWorkflow.for_project(project, analyst)
        completed_message = "Problem statement approved"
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

    print(f"Done. {completed_message}. Artifact: {workflow.output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
