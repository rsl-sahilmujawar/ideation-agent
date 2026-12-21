"""The ideation pipeline: runs the artifact stages in order, one conversation at a time.

- A stage is complete only when its state is `done`, which happens only after the user approves
  and the file is written. Nothing is chained from a draft.
- When a stage completes during a turn, the next stage starts in the same turn.
- The current stage is derived from saved state, so a restart resumes the right stage and skips
  completed ones. No separate pipeline state is kept.
- Each stage receives the text of earlier approved artifacts as read-only background.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .artifacts import STAGES
from .core import state as st
from .core.spec import ArtifactSpec
from .core.workflow import ArtifactWorkflow


@dataclass
class PipelineResult:
    messages: list[str]
    status: str  # "in_progress" or "done"
    awaiting_input: bool
    stage: str | None = None
    state: dict | None = field(default=None, repr=False)


AnalystFactory = Callable[[ArtifactSpec], object]


class Pipeline:
    def __init__(
        self,
        project_dir: Path,
        analyst_factory: AnalystFactory,
        stages: tuple[ArtifactSpec, ...] = STAGES,
    ):
        self.project_dir = project_dir
        self.analyst_factory = analyst_factory
        self.stages = stages
        self.index = 0
        self.current: ArtifactWorkflow | None = None

    # ------------------------------------------------------------ helpers

    def _artifact_path(self, spec: ArtifactSpec) -> Path:
        return self.project_dir / "ideation" / spec.filename

    def _is_done(self, spec: ArtifactSpec) -> bool:
        saved = st.load_state(self.project_dir / ".state" / f"{spec.name}.json")
        return saved is not None and saved["status"] == st.DONE

    def _background(self, index: int) -> str | None:
        """Approved text of every earlier stage, read from disk. Only completed artifacts are used."""
        parts = []
        for spec in self.stages[:index]:
            path = self._artifact_path(spec)
            if path.is_file():
                parts.append(f"### {spec.title}\n\n{path.read_text(encoding='utf-8').strip()}")
        return "\n\n".join(parts) or None

    def _open(self, index: int) -> ArtifactWorkflow:
        spec = self.stages[index]
        return ArtifactWorkflow(
            spec,
            self.analyst_factory(spec),
            self.project_dir,
            background=self._background(index),
        )

    def _all_done_message(self) -> str:
        return f"All stages are complete. Artifacts are in {self.project_dir / 'ideation'}"

    # ------------------------------------------------------------ public

    def start(self) -> PipelineResult:
        """Resume at the first stage that is not done, or report that everything is complete."""
        self.index = next(
            (i for i, spec in enumerate(self.stages) if not self._is_done(spec)),
            len(self.stages),
        )
        return self._enter(messages=[])

    def submit(self, text: str) -> PipelineResult:
        if self.index >= len(self.stages):
            return PipelineResult([self._all_done_message()], "done", False)
        if self.current is None:
            self.start()
            if self.index >= len(self.stages):
                return PipelineResult([self._all_done_message()], "done", False)

        messages: list[str] = []
        result = self.current.submit(text)
        messages.extend(result.messages)
        if not self.current.done:
            return PipelineResult(messages, "in_progress", True, self.stages[self.index].name, result.state)

        # The stage is approved and written. Start the next one in the same turn.
        self.index += 1
        return self._enter(messages)

    def _enter(self, messages: list[str]) -> PipelineResult:
        """Open the current stage and show its prompt. Skips stages that are already done."""
        while self.index < len(self.stages):
            self.current = self._open(self.index)
            result = self.current.start()
            messages.extend(result.messages)
            if not self.current.done:
                return PipelineResult(messages, "in_progress", True, self.stages[self.index].name, result.state)
            self.index += 1
        self.current = None
        messages.append(self._all_done_message())
        return PipelineResult(messages, "done", False)
