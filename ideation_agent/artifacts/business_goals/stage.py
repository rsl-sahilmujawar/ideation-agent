"""Business Goals as a pipeline stage.

It runs after Market Research and reads the approved Problem Statement and Market Research files
from disk, so it cannot start before they exist. The pipeline treats it like any other stage through
the same interface as ArtifactSpec: name, title, filename, make_analyst and open.
"""

from __future__ import annotations

from pathlib import Path

from .agent import DEFAULT_HOST, DEFAULT_MODEL, StrandsBusinessGoalsAgent
from .workflow import BusinessGoalsWorkflow


class BusinessGoalsStage:
    name = "business-goals"
    title = "Business Goals"
    filename = "business-goals.md"

    def make_analyst(self, model_id: str = DEFAULT_MODEL, host: str = DEFAULT_HOST) -> StrandsBusinessGoalsAgent:
        return StrandsBusinessGoalsAgent(model_id=model_id, host=host)

    def open(self, project_dir: Path, analyst, background: str | None = None) -> BusinessGoalsWorkflow:
        wf = BusinessGoalsWorkflow.for_project(project_dir, analyst)
        wf.background = background
        return wf


SPEC = BusinessGoalsStage()
