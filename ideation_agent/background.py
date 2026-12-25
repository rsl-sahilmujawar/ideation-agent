"""What a stage is told about the earlier ones. Only approved artifacts are used, and only read."""

from __future__ import annotations

from collections.abc import Iterable

from .core import state as st
from .core.layout import ProjectLayout
from .core.spec import ArtifactSpec


def full_text(layout: ProjectLayout, earlier: Iterable[ArtifactSpec]) -> str | None:
    """The approved text of every earlier stage, for the calls that draft or quote."""
    parts = []
    for spec in earlier:
        path = layout.artifact(spec)
        if path.is_file():
            parts.append(f"### {spec.title}\n\n{path.read_text(encoding='utf-8').strip()}")
    return "\n\n".join(parts) or None


def digest(layout: ProjectLayout, earlier: Iterable[ArtifactSpec]) -> str | None:
    """Short background for calls that only interpret a reply: each approved earlier stage's questions and the
    user's confirmed answers, taken from saved state. Built in code, so it holds nothing the model wrote.
    Unknown and unanswered questions are left out."""
    parts = []
    for spec in earlier:
        saved = st.load_state(layout.state(spec))
        if not (saved and saved.get("status") == st.DONE and layout.artifact(spec).is_file()):
            continue
        lines = [
            f"- {q['question']} {' '.join(str(q['answer']).split())}"
            for q in saved.get("questions", [])
            if q.get("status") == st.ANSWERED and q.get("answer")
        ]
        if lines:
            parts.append(f"### {spec.title} (the user's answers)\n" + "\n".join(lines))
    return "\n\n".join(parts) or None
