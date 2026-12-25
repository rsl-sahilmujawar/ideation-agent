"""Where a project's files live. The only module that knows the directory names."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .spec import ArtifactSpec


@dataclass(frozen=True)
class ProjectLayout:
    root: Path

    @property
    def artifacts_dir(self) -> Path:
        return self.root / "ideation"

    @property
    def state_dir(self) -> Path:
        return self.root / ".state"

    def artifact(self, spec: ArtifactSpec) -> Path:
        return self.artifacts_dir / spec.filename

    def state(self, spec: ArtifactSpec) -> Path:
        return self.state_dir / f"{spec.name}.json"

    def history(self, spec: ArtifactSpec) -> Path:
        return self.state_dir / f"{spec.name}.history.json"
