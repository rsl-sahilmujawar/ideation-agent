"""The single entry point for the ideation agent.

    python -m ideation_agent --project ./my-project [--model llama3.1:latest] [--host http://localhost:11434]

Runs the whole pipeline: Problem Statement first, then Market Research once the first is approved.
Artifacts go to <project>/ideation/. Progress is saved after every turn in <project>/.state/.
Re-running with the same --project resumes. Type /quit to stop; progress is kept.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .core.agent import DEFAULT_HOST, DEFAULT_MODEL, StrandsArtifactAgent
from .pipeline import Pipeline, PipelineResult


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ideation_agent", description="Run the ideation pipeline for a project.")
    p.add_argument("--project", type=Path, required=True, help="Project root. Artifacts go to <project>/ideation/.")
    p.add_argument("--model", default=os.environ.get("IDEATION_MODEL", DEFAULT_MODEL), help="Ollama model name.")
    p.add_argument("--host", default=os.environ.get("OLLAMA_HOST", DEFAULT_HOST), help="Ollama host URL.")
    return p.parse_args(argv)


def _show(result: PipelineResult) -> None:
    for message in result.messages:
        print(f"\n{message}\n")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    args.project.mkdir(parents=True, exist_ok=True)

    pipeline = Pipeline(
        args.project,
        analyst_factory=lambda spec: StrandsArtifactAgent(spec, model_id=args.model, host=args.host),
    )
    result = pipeline.start()
    _show(result)

    while result.status != "done":
        try:
            text = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print("\nProgress saved. Run again with the same --project to resume.")
            return 0
        if text.strip() == "/quit":
            print("Progress saved. Run again with the same --project to resume.")
            return 0
        result = pipeline.submit(text)
        _show(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
