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

from .artifacts import STAGES
from .core.spec import ArtifactSpec  # noqa: F401  (type hints)
from .core import state as st


COMMANDS_HELP = """\
Commands:
  /status         where you are: stages, and this stage's answers
  /skip           don't answer the current question (it is recorded as unknown)
  /back           undo your last reply and show that step again
  /redo <stage>   reopen an approved stage, e.g. /redo problem-statement or /redo 1
  /help           this list
  /quit           stop; progress is kept"""

STATUS_HEADER = "Stages:"
REOPENED_PREFIX = "Reopened"
UNKNOWN_COMMAND_PREFIX = "Unknown command"
MAX_ANSWER_SHOWN = 70


@dataclass
class PipelineResult:
    messages: list[str]
    status: str  # "in_progress" or "done"
    awaiting_input: bool
    stage: str | None = None
    state: dict | None = field(default=None, repr=False)


AnalystFactory = Callable[[object], object]  # takes a stage, returns its analyst


class Pipeline:
    def __init__(
        self,
        project_dir: Path,
        analyst_factory: AnalystFactory,
        stages: tuple = STAGES,
    ):
        self.project_dir = project_dir
        self.analyst_factory = analyst_factory
        self.stages = stages
        self.index = 0
        self.current = None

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

    def _digest(self, index: int) -> str | None:
        """Short background for calls that only interpret a reply: each approved earlier stage's questions and
        the user's confirmed answers, taken from saved state. Built in code, so it holds nothing the model wrote.
        Unknown and unanswered questions are left out."""
        parts = []
        for spec in self.stages[:index]:
            saved = st.load_state(self.project_dir / ".state" / f"{spec.name}.json")
            if not (saved and saved.get("status") == st.DONE and self._artifact_path(spec).is_file()):
                continue
            lines = [
                f"- {q['question']} {' '.join(str(q['answer']).split())}"
                for q in saved.get("questions", [])
                if q.get("status") == st.ANSWERED and q.get("answer")
            ]
            if lines:
                parts.append(f"### {spec.title} (the user's answers)\n" + "\n".join(lines))
        return "\n\n".join(parts) or None

    def _open(self, index: int):
        stage = self.stages[index]
        return stage.open(
            self.project_dir, self.analyst_factory(stage), self._background(index), self._digest(index)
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
        if text.strip().startswith("/"):
            return self.command(text.strip())
        if self.index >= len(self.stages):
            return PipelineResult([self._all_done_message()], "done", False)
        if self.current is None:
            self.start()
            if self.index >= len(self.stages):
                return PipelineResult([self._all_done_message()], "done", False)

        result = self.current.submit(text)
        # If the stage was approved and written, the next one starts in the same turn.
        return self._after_stage_turn(list(result.messages), result)

    # ------------------------------------------------------------ session commands

    def command(self, text: str) -> PipelineResult:
        name, _, arg = text.partition(" ")
        name, arg = name.lower(), arg.strip()
        if name == "/help":
            return self._notice([COMMANDS_HELP])
        if name == "/status":
            return self._notice([self._status_text()])
        if name == "/redo":
            return self._redo(arg)
        if name in ("/skip", "/back"):
            if self.index >= len(self.stages):
                return self._notice([self._all_done_message()], done=True)
            if self.current is None:
                self.start()
            stage_result = self.current.skip() if name == "/skip" else self.current.back()
            if stage_result is None:
                return self._notice([self._nothing_to_undo()])
            return self._after_stage_turn(list(stage_result.messages), stage_result)
        return self._notice([f"{UNKNOWN_COMMAND_PREFIX} {name}. Type /help to see the commands."])

    def _after_stage_turn(self, messages: list[str], result) -> PipelineResult:
        if not self.current.done:
            return PipelineResult(messages, "in_progress", True, self.stages[self.index].name, result.state)
        self.index += 1
        return self._enter(messages)

    def _notice(self, messages: list[str], done: bool = False) -> PipelineResult:
        stage = self.stages[self.index].name if self.index < len(self.stages) else None
        return PipelineResult(messages, "done" if done else "in_progress", not done, stage)

    def _nothing_to_undo(self) -> str:
        title = self.stages[self.index].title
        earlier = [s for s in self.stages[: self.index] if self._is_done(s)]
        hint = f" To change an approved stage, use /redo {earlier[-1].name}." if earlier else ""
        return f"Nothing to undo in {title} yet.{hint}"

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
            return self._notice(["Nothing to reopen yet: no stage has been approved."])
        if not arg:
            return self._notice([f"Which stage? Approved stages: {choices}. Example: /redo {done[0][1].name}"])
        index = self._find_stage(arg)
        if index is None or not self._is_done(self.stages[index]):
            return self._notice([f"Nothing to reopen called '{arg}'. Approved stages: {choices}."])

        stage = self.stages[index]
        workflow = self._open(index)
        try:
            workflow.reopen()
        except ValueError as exc:
            return self._notice([f"Nothing to reopen: {exc}."])
        later = [s.title for s in self.stages[index + 1 :] if self._is_done(s)]
        note = (
            f"{REOPENED_PREFIX} {stage.title}. Its file is replaced only after you approve and reply 'overwrite'."
        )
        if later:
            note += f"\nApproved later stages were written from the old version: {', '.join(later)}. Use /redo on them if they need to change."
        self.index, self.current = index, workflow
        result = workflow.start()
        return PipelineResult([note, *result.messages], "in_progress", True, stage.name, result.state)

    def _status_text(self) -> str:
        lines = [STATUS_HEADER]
        for i, spec in enumerate(self.stages):
            if self._is_done(spec) and i != self.index:
                mark = "✓"
            elif i == self.index:
                mark = "▸"
            else:
                mark = " "
            lines.append(f"  {mark} {i + 1}. {spec.title}")
        if self.current is None or self.current.state is None or self.index >= len(self.stages):
            return "\n".join(lines)

        state = self.current.state
        questions = state["questions"]
        answered = sum(q["status"] == st.ANSWERED for q in questions)
        unknown = sum(q["status"] == st.UNKNOWN for q in questions)
        lines += ["", f"{self.stages[self.index].title}: {answered} answered, {unknown} unknown, "
                      f"{len(questions) - answered - unknown} to go"]
        current = self.current.current_question
        for q in questions:
            if q["status"] == st.ANSWERED:
                answer = " ".join(q["answer"].split())
                if len(answer) > MAX_ANSWER_SHOWN:
                    answer = answer[: MAX_ANSWER_SHOWN - 1] + "…"
                lines.append(f"  ✓ {q['question']}\n      {answer}")
            elif q["status"] == st.UNKNOWN:
                lines.append(f"  ? {q['question']}\n      Unknown")
            else:
                lines.append(f"  {'▸' if q['id'] == current else '○'} {q['question']}")
        return "\n".join(lines)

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
