"""The ideation pipeline: runs the artifact stages in order, one conversation at a time.

- A stage is complete only when its state is `done`, which happens only after the user approves
  and the file is written. Nothing is chained from a draft.
- When a stage completes during a turn, the next stage starts in the same turn.
- The current stage is derived from saved state, so a restart resumes the right stage and skips
  completed ones. No separate pipeline state is kept.
- Each stage receives the text of earlier approved artifacts as read-only background: in full for drafting and
  pre-filling, and as a digest of the user's answers for the calls that interpret a reply.
- A reply that starts with "/" is a session command (/help, /status, /skip, /back, /redo), handled here
  without a model call, except that /skip may lead on to drafting.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import background
from .artifacts import STAGES
from .core import state as st
from .core.analyst import ArtifactAnalyst
from .core.layout import ProjectLayout
from .core.messages import Notice
from .core.spec import ArtifactSpec, State
from .core.workflow import ArtifactWorkflow, WorkflowResult
from .status import status_text

COMMANDS_HELP = """\
Commands:
  /status         where you are: stages, and this stage's answers
  /skip           don't answer the current question (it is recorded as unknown)
  /back           undo your last reply and show that step again
  /redo <stage>   reopen an approved stage, e.g. /redo problem-statement or /redo 1
  /help           this list
  /quit           stop; progress is kept"""


@dataclass
class PipelineResult:
    messages: list[str]
    status: str  # "in_progress" or "done"
    awaiting_input: bool
    stage: str | None = None
    state: State | None = field(default=None, repr=False)


AnalystFactory = Callable[[ArtifactSpec], ArtifactAnalyst]


class Pipeline:
    def __init__(
        self,
        project_dir: Path,
        analyst_factory: AnalystFactory,
        stages: tuple[ArtifactSpec, ...] = STAGES,
    ) -> None:
        self.project_dir = project_dir
        self.layout = ProjectLayout(project_dir)
        self.analyst_factory = analyst_factory
        self.stages = stages
        self.index = 0  # the current stage; len(stages) once every stage is done
        self.current: ArtifactWorkflow | None = None

    # ------------------------------------------------------------ public

    def start(self) -> PipelineResult:
        """Resume at the first stage that is not done, or report that everything is complete."""
        self.index = next((i for i, spec in enumerate(self.stages) if not self._is_done(spec)), len(self.stages))
        return self._enter([])

    def submit(self, text: str) -> PipelineResult:
        if text.strip().startswith("/"):
            return self.command(text.strip())
        workflow = self._workflow()
        if workflow is None:
            return self._all_done([])
        return self._after_stage_turn(workflow, workflow.submit(text))

    def command(self, text: str) -> PipelineResult:
        """Run a session command, e.g. "/redo 2"."""
        name, _, arg = text.partition(" ")
        match name.lower():
            case "/help":
                return self._notice(COMMANDS_HELP)
            case "/status":
                done = {spec.name for spec in self.stages if self._is_done(spec)}
                return self._notice(status_text(self.stages, done, self.index, self.current))
            case "/redo":
                return self._redo(arg.strip())
            case "/skip":
                workflow = self._workflow()
                return self._after_stage_turn(workflow, workflow.skip()) if workflow else self._all_done([])
            case "/back":
                return self._back()
            case unknown:
                return self._notice(f"Unknown command {unknown}. Type /help to see the commands.")

    # ------------------------------------------------------------ stages

    def _is_done(self, spec: ArtifactSpec) -> bool:
        saved = st.load_state(self.layout.state(spec))
        return saved is not None and saved["status"] == st.DONE

    def _open(self, index: int) -> ArtifactWorkflow:
        spec, earlier = self.stages[index], self.stages[:index]
        return ArtifactWorkflow(
            spec,
            self.analyst_factory(spec),
            self.project_dir,
            background=background.full_text(self.layout, earlier),
            digest=background.digest(self.layout, earlier),
        )

    def _workflow(self) -> ArtifactWorkflow | None:
        """The current stage's workflow, started if needed. None once every stage is done."""
        if self.current is None and self.index < len(self.stages):
            self.start()
        return self.current

    def _enter(self, messages: list[str]) -> PipelineResult:
        """Open the current stage and show its prompt. Skips stages that are already done."""
        while self.index < len(self.stages):
            self.current = self._open(self.index)
            result = self.current.start()
            messages.extend(result.messages)
            if not self.current.done:
                return self._in_progress(messages, result.state)
            self.index += 1
        self.current = None
        return self._all_done(messages)

    def _after_stage_turn(self, workflow: ArtifactWorkflow, result: WorkflowResult) -> PipelineResult:
        """If the stage was approved and written, the next one starts in the same turn."""
        messages = list(result.messages)
        if not workflow.done:
            return self._in_progress(messages, result.state)
        self.index += 1
        return self._enter(messages)

    # ------------------------------------------------------------ results

    def _in_progress(self, messages: list[str], state: State) -> PipelineResult:
        return PipelineResult(messages, "in_progress", True, self.stages[self.index].name, state)

    def _all_done(self, messages: list[str]) -> PipelineResult:
        notice = Notice(f"All stages are complete. Artifacts are in {self.layout.artifacts_dir}")
        return PipelineResult([*messages, notice], "done", False)

    def _notice(self, message: str) -> PipelineResult:
        """The tool's own reply to a command. The stage stays where it is."""
        stage = self.stages[self.index].name if self.index < len(self.stages) else None
        return PipelineResult([Notice(message)], "in_progress", True, stage)

    # ------------------------------------------------------------ /back and /redo

    def _back(self) -> PipelineResult:
        workflow = self._workflow()
        if workflow is None:
            return self._all_done([])
        result = workflow.back()
        if result is not None:
            return self._after_stage_turn(workflow, result)
        earlier = [s for s in self.stages[: self.index] if self._is_done(s)]
        hint = f" To change an approved stage, use /redo {earlier[-1].name}." if earlier else ""
        return self._notice(f"Nothing to undo in {workflow.spec.title} yet.{hint}")

    def _find_stage(self, arg: str) -> int | None:
        key = " ".join(arg.lower().replace("-", " ").split())
        for i, spec in enumerate(self.stages):
            if key in (str(i + 1), spec.title.lower(), spec.name.replace("-", " ")):
                return i
        return None

    def _redo(self, arg: str) -> PipelineResult:
        done = [(i, s) for i, s in enumerate(self.stages) if self._is_done(s)]
        choices = ", ".join(f"{i + 1} {s.name}" for i, s in done)
        if not done:
            return self._notice("Nothing to reopen yet: no stage has been approved.")
        if not arg:
            return self._notice(f"Which stage? Approved stages: {choices}. Example: /redo {done[0][1].name}")
        index = self._find_stage(arg)
        if index is None or not self._is_done(self.stages[index]):
            return self._notice(f"Nothing to reopen called '{arg}'. Approved stages: {choices}.")

        workflow = self._open(index)
        try:
            workflow.reopen()
        except ValueError as exc:
            return self._notice(f"Nothing to reopen: {exc}.")
        self.index, self.current = index, workflow
        result = workflow.start()
        return self._in_progress([self._reopened_notice(index), *result.messages], result.state)

    def _reopened_notice(self, index: int) -> Notice:
        note = (
            f"Reopened {self.stages[index].title}. Its file is replaced only after you approve and reply 'overwrite'."
        )
        later = [s.title for s in self.stages[index + 1 :] if self._is_done(s)]
        if later:
            note += (
                f"\nApproved later stages were written from the old version: {', '.join(later)}. "
                "Use /redo on them if they need to change."
            )
        return Notice(note)
