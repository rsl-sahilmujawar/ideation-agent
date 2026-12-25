"""The single entry point for the ideation agent.

    python -m ideation_agent --project ./my-project [--provider ollama|groq] [--model NAME] [--host URL]
                             [--num-ctx 16384] [--log-file run.log]

Runs the whole pipeline in the order defined by artifacts.STAGES.
Artifacts go to <project>/ideation/. Progress is saved after every turn in <project>/.state/.
Re-running with the same --project resumes. Type /help for commands, /quit to stop; progress is kept.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from .artifacts import STAGES
from .core.agent import StrandsArtifactAgent
from .core.errors import IdeationError
from .core.messages import ErrorNotice, Notice
from .core.providers import OLLAMA, PROVIDERS
from .core.spec import ArtifactSpec
from .pipeline import Pipeline, PipelineResult
from .ui import Terminal


def _token_count(text: str) -> int:
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ideation_agent", description="Run the ideation pipeline for a project.")
    p.add_argument("--project", type=Path, required=True, help="Project root. Artifacts go to <project>/ideation/.")
    p.add_argument(
        "--provider",
        type=str.lower,
        choices=sorted(PROVIDERS),
        default=os.environ.get("IDEATION_PROVIDER", OLLAMA.name),
        help="Service that runs the model (default ollama). groq sends your answers to Groq.",
    )
    p.add_argument("--model", default=os.environ.get("IDEATION_MODEL"), help="Model name. Default: the provider's.")
    p.add_argument("--host", help="URL of the provider's API. Default: OLLAMA_HOST for ollama, or the provider's own.")
    p.add_argument(
        "--num-ctx",
        type=_token_count,
        # Kept as text, so argparse checks the environment's value as it does the flag's.
        default=os.environ.get("IDEATION_NUM_CTX"),
        help="Longest prompt plus reply, in tokens. "
        f"Default: {', '.join(f'{x.default_num_ctx} for {x.name}' for x in PROVIDERS.values())}. "
        "On ollama, a larger value uses more memory.",
    )
    p.add_argument("--log-file", type=Path, help="Append model call timings and failures here. Holds no answers.")
    args = p.parse_args(argv)
    if args.provider not in PROVIDERS:  # argparse does not check a default against the choices
        p.error(f"IDEATION_PROVIDER must be one of: {', '.join(sorted(PROVIDERS))}")
    provider = PROVIDERS[args.provider]
    env_host = os.environ.get(provider.host_env) if provider.host_env else None
    args.model = args.model or provider.default_model
    args.host = args.host or env_host or provider.default_host
    args.num_ctx = args.num_ctx or provider.default_num_ctx
    return args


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
        if isinstance(message, Notice):
            flush()
            term.notice(message)
        else:
            pending.append(message)
    flush()
    return shown_stage


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    if args.log_file:
        _log_to(args.log_file)
    term = Terminal()
    try:
        return _run(args, term)
    except IdeationError as exc:
        term.notice(ErrorNotice(f"Error: {exc}"))
        return 1


def _log_to(path: Path) -> None:
    """Log this package only. Its messages hold no user text; a dependency's might."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    package = logging.getLogger("ideation_agent")
    package.addHandler(handler)
    package.setLevel(logging.INFO)
    package.propagate = False


def _run(args: argparse.Namespace, term: Terminal) -> int:
    args.project.mkdir(parents=True, exist_ok=True)

    provider = PROVIDERS[args.provider]
    if provider.remote:
        term.notice(f"Using {provider.title}. Your answers and earlier documents are sent to {args.host}.")

    def analyst_for(spec: ArtifactSpec) -> StrandsArtifactAgent:
        return StrandsArtifactAgent(
            spec, model_id=args.model, host=args.host, status=term.status, num_ctx=args.num_ctx, provider=provider
        )

    pipeline = Pipeline(args.project, analyst_for)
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
