"""The shared language-model agent. One class serves every artifact; each artifact supplies its
prompts and draft shape through an ArtifactSpec.

The agent does language work only. It extracts answers, interprets replies, drafts the artifact
body and reads approval text. It never decides routing or writes to state; the workflow validates
every result.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, Field

from .spec import ArtifactSpec

DEFAULT_MODEL = "llama3.1:latest"
DEFAULT_HOST = "http://localhost:11434"
# Context window, in tokens, asked of Ollama for every call. Ollama's own default is small (2,048 or 4,096,
# depending on version and free memory) and it cuts longer prompts from the start without an error, which drops
# the system prompt. llama3.1 supports 131,072; 16,384 fits every prompt this pipeline makes, with room for output.
DEFAULT_NUM_CTX = 16384
CHARS_PER_TOKEN = 4.0  # measured about 4.8 for llama3.1 on these prompts; lower, so the estimate errs high
OUTPUT_RESERVE = 2048  # tokens kept free for the reply
MAX_TOOL_CALLS = 6  # per research step; llama3.1 otherwise retries a failing tool without end
DEFAULT_RETRIES = 2  # extra attempts after the first, for each model call
RETRY_DELAY = 1.0  # seconds before the first retry; doubles on each further retry

T = TypeVar("T")
StatusFn = Callable[[str], None]


class AnalystError(Exception):
    """A model call failed after every retry. The message is written for the user."""


def _is_missing_model(exc: BaseException) -> bool:
    text = str(exc).lower()
    return getattr(exc, "status_code", None) == 404 or ("model" in text and "not found" in text)


def _is_connection_error(exc: BaseException) -> bool:
    names = {cls.__name__ for cls in type(exc).__mro__}
    return (
        bool(names & {"ConnectError", "ConnectionError", "ConnectTimeout"}) or "connection refused" in str(exc).lower()
    )


def describe_failure(exc: BaseException, model_id: str, host: str) -> str:
    """A short, actionable explanation of why a model call failed."""
    if _is_missing_model(exc):
        return f"The model '{model_id}' is not available on {host}. Run `ollama pull {model_id}`, or pass --model."
    if _is_connection_error(exc):
        return f"Could not reach Ollama at {host}. Check that `ollama serve` is running."
    detail = " ".join(str(exc).split())[:200] or type(exc).__name__
    return f"The model did not return a usable reply ({detail})."


# Rules every artifact shares. Artifact-specific rules live in the spec's system prompt.
COMMON_RULES = (
    "Use only the user's own words as facts. Never invent facts, figures, names or sources. "
    "Unknown answers stay unknown. Do not suggest solutions, technologies, architectures or implementation details."
)


class QuestionAnswer(BaseModel):
    question_id: str = Field(description="One of the question IDs given in the prompt.")
    answer: str = Field(description="The answer, in the user's meaning. Do not infer unsupported facts.")


class ExtractionResult(BaseModel):
    answers: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Only the questions the text clearly answers. Omit the rest.",
    )


class PrefillAnswer(BaseModel):
    question_id: str = Field(description="One of the question IDs given in the prompt.")
    answer: str = Field(description="The answer, stated only as far as the background supports it.")
    quote: str = Field(description="The exact words from the background that support the answer, copied verbatim.")


class PrefillResult(BaseModel):
    answers: list[PrefillAnswer] = Field(
        default_factory=list,
        description="Only questions the background answers directly. Omit the rest. Empty if none.",
    )


class ResponseInterpretation(BaseModel):
    status: Literal["answered", "unknown", "ambiguous"] = Field(
        description="answered: the reply sufficiently answers the current question. "
        "unknown: the user says they do not know. ambiguous: the reply is unclear or incomplete."
    )
    answer: str | None = Field(default=None, description="The answer to the current question, if answered.")
    clarification: str | None = Field(default=None, description="One short clarification question, if ambiguous.")
    corrections: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Changes the user made to OTHER, previously answered questions.",
    )


class Decision(BaseModel):
    decision: Literal["approve", "improve", "reject"] = Field(
        description="approve: the user accepts the draft. improve: the user asks for changes. "
        "reject: the user says the draft is wrong without saying what to change."
    )


class ImprovementInterpretation(BaseModel):
    status: Literal["clear", "ambiguous", "no_details"] = Field(
        description="clear: the changes map to question IDs. ambiguous: unclear what to change. "
        "no_details: the user rejected the draft but gave no details."
    )
    updates: list[QuestionAnswer] = Field(
        default_factory=list,
        description="Replacement answers for affected existing question IDs only.",
    )
    clarification: str | None = Field(default=None, description="One clarification question, if ambiguous.")


# What the user sees while each kind of call runs.
_LABELS = {
    ExtractionResult: "Reading your description",
    PrefillResult: "Checking your earlier documents",
    ResponseInterpretation: "Reading your answer",
    Decision: "Reading your reply",
    ImprovementInterpretation: "Reading your changes",
}


class ArtifactAnalyst(Protocol):
    """What the workflow needs from the language model. Tests supply a fake."""

    def extract_context(self, description: str, questions: list[dict], background: str | None) -> ExtractionResult: ...

    def prefill(self, questions: list[dict], background: str) -> PrefillResult: ...

    def interpret_response(
        self, question: dict, user_text: str, questions: list[dict], background: str | None
    ) -> ResponseInterpretation: ...

    def refine(self, questions: list[dict], background: str | None) -> BaseModel: ...

    def decide(self, preview: str, user_text: str) -> Decision: ...

    def interpret_improvement(
        self, questions: list[dict], preview: str, user_text: str, background: str | None
    ) -> ImprovementInterpretation: ...


def format_questions(questions: list[dict]) -> str:
    lines = []
    for q in questions:
        if q["status"] == "pending":
            value = "(not yet answered)"
        elif q["status"] == "unknown":
            value = "(user does not know)"
        else:
            value = q["answer"]
        lines.append(f"- id: {q['id']}\n  question: {q['question']}\n  current answer: {value}")
    return "\n".join(lines)


def background_block(background: str | None) -> str:
    if not background:
        return ""
    return (
        "Background from earlier approved artifacts (read-only). It is context only. Do not treat it as a "
        "source of facts for this artifact.\n"
        f"{background}\n\n"
    )


class ToolBudget:
    """Strands hook: allows `limit` tool calls in one invocation, then cancels further calls and ends the loop."""

    def __init__(self, limit: int):
        self.limit = limit
        self.calls = 0
        self.exhausted = False

    def register_hooks(self, registry, **_kwargs) -> None:
        from strands.hooks import BeforeToolCallEvent

        registry.add_callback(BeforeToolCallEvent, self.before_tool_call)

    def before_tool_call(self, event) -> None:
        self.calls += 1
        if self.calls > self.limit:
            self.exhausted = True
            event.cancel_tool = f"Tool limit of {self.limit} calls reached."
            event.agent.cancel(after_current_tools=True)


def estimate_tokens(*texts: str) -> int:
    return int(sum(len(t) for t in texts) / CHARS_PER_TOKEN)


class StrandsArtifactAgent:
    """Strands Agent on Ollama, configured for one artifact. A fresh Agent per call, so no history leaks."""

    def __init__(
        self,
        spec: ArtifactSpec,
        model_id: str = DEFAULT_MODEL,
        host: str = DEFAULT_HOST,
        status: StatusFn | None = None,
        retries: int = DEFAULT_RETRIES,
        retry_delay: float = RETRY_DELAY,
        num_ctx: int = DEFAULT_NUM_CTX,
    ):
        from strands.models.ollama import OllamaModel

        self.spec = spec
        self.model_id = model_id
        self.host = host
        self.status: StatusFn = status or (lambda _label: None)
        self.retries = retries
        self.retry_delay = retry_delay
        self.num_ctx = num_ctx
        self._model = OllamaModel(host=host, model_id=model_id, temperature=0.2, options={"num_ctx": num_ctx})

    def _check_fits(self, prompt: str, output_model=None) -> None:
        """Ollama cuts a prompt that is too long from the start, without an error, and the system prompt is lost.
        Refuse instead, with the fix."""
        schema = json.dumps(output_model.model_json_schema()) if output_model is not None else ""
        system = f"{self.spec.system_prompt}\n\n{COMMON_RULES}"
        needed = estimate_tokens(system, prompt, schema) + OUTPUT_RESERVE
        if needed > self.num_ctx:
            suggestion = max(self.num_ctx * 2, 1 << (needed - 1).bit_length())
            raise AnalystError(
                f"This step needs about {needed:,} tokens of context, more than the {self.num_ctx:,} set. "
                f"Run again with --num-ctx {suggestion} (uses more memory)."
            )

    def _call(self, label: str, fn: Callable[[], T]) -> T:
        """Run one model call with retries. Reports progress through `status`.
        Raises AnalystError, with a message for the user, once every attempt has failed."""
        delay = self.retry_delay
        for attempt in range(self.retries + 1):
            self.status(label if attempt == 0 else f"{label} (retry {attempt} of {self.retries})")
            try:
                return fn()
            except Exception as exc:  # the model, the HTTP client or output validation
                if attempt == self.retries or _is_missing_model(exc):
                    raise AnalystError(describe_failure(exc, self.model_id, self.host)) from exc
                time.sleep(delay)
                delay *= 2
        raise AssertionError("unreachable")

    def _agent(self, tools: list | None = None, hooks: list | None = None):
        from strands import Agent

        system = f"{self.spec.system_prompt}\n\n{COMMON_RULES}"
        return Agent(model=self._model, system_prompt=system, tools=tools or None, hooks=hooks, callback_handler=None)

    def _research(self, questions, background) -> str:
        """Tool-using step, run before drafting when the spec has tools. Returns findings as plain text.
        Each finding must carry the URL it came from; the renderer drops any that do not."""
        prompt = (
            f"Research the {self.spec.title} for the initiative below using your tools. "
            "Search first, then read only the pages that look relevant. "
            "Reply with one line per finding: the finding in one sentence, then its source URL. "
            "Include only facts a page states. If nothing useful is found, say so.\n\n"
            f"{background_block(background)}"
            f"Known answers:\n{format_questions(questions)}"
        )
        self._check_fits(prompt)

        def run() -> str:
            budget = ToolBudget(MAX_TOOL_CALLS)
            result = self._agent(tools=list(self.spec.tools), hooks=[budget])(prompt)
            # Stopped at the limit: the last message is a tool request, not findings. Draft without research.
            return "" if budget.exhausted else str(result)

        return self._call("Researching the web", run)

    def _label(self, output_model) -> str:
        if output_model is self.spec.draft_model:
            return f"Drafting the {self.spec.title}"
        return _LABELS.get(output_model, "Thinking")

    def _structured(self, output_model, prompt: str):
        # Agent.structured_output is deprecated in Strands, but the replacement
        # (structured_output_model on the call) failed to produce output with llama3.1 in testing.
        self._check_fits(prompt, output_model)
        return self._call(self._label(output_model), lambda: self._agent().structured_output(output_model, prompt))

    def extract_context(self, description, questions, background):
        prompt = (
            "Map the user's description onto the question IDs below. Include only questions the description "
            "clearly answers. Preserve the user's meaning.\n\n"
            f"{background_block(background)}"
            f"Questions:\n{format_questions(questions)}\n\n"
            f"User description:\n{description}"
        )
        return self._structured(ExtractionResult, prompt)

    def prefill(self, questions, background):
        prompt = (
            "Earlier approved documents for this initiative are below. For each question, check whether the "
            "documents already answer it directly. If they do, give the answer and copy the exact supporting words "
            "from the documents into quote. Do not guess, combine or extend what the documents say. "
            "Leave out every question the documents do not answer directly.\n\n"
            f"Earlier approved documents:\n{background}\n\n"
            f"Questions:\n{format_questions(questions)}"
        )
        return self._structured(PrefillResult, prompt)

    def interpret_response(self, question, user_text, questions, background):
        prompt = (
            f'You asked the user: "{question["question"]}" (id: {question["id"]}).\n'
            "Decide whether the reply answers it sufficiently. If it does not, mark it ambiguous and write one "
            "clarification question. If the user says they do not know, mark it unknown. "
            "If the reply also corrects an earlier answer, list that under corrections using its question ID.\n\n"
            f"{background_block(background)}"
            f"Known answers:\n{format_questions(questions)}\n\n"
            f"User reply:\n{user_text}"
        )
        return self._structured(ResponseInterpretation, prompt)

    def refine(self, questions, background):
        research = self._research(questions, background) if self.spec.tools and self.spec.research_ready() else ""
        research_block = (
            f"Web research findings (each with its source URL; use only these for web facts):\n{research}\n\n"
            if research
            else ""
        )
        prompt = (
            f"Draft the {self.spec.title} from the answers below.\n"
            f"{self.spec.refine_instructions}\n\n"
            f"{background_block(background)}"
            f"{research_block}"
            f"Answers:\n{format_questions(questions)}"
        )
        return self._structured(self.spec.draft_model, prompt)

    def decide(self, preview, user_text):
        prompt = (
            f"The user was asked whether this {self.spec.title} accurately represents what they want.\n\n"
            f"{self.spec.title}:\n{preview}\n\nUser reply:\n{user_text}"
        )
        return self._structured(Decision, prompt)

    def interpret_improvement(self, questions, preview, user_text, background):
        prompt = (
            "The user does not accept the draft yet. Map their requested change onto EXISTING question IDs only; "
            "do not create new IDs. Put the replacement answer for each affected question in updates. "
            "Leave unaffected questions out. If the request is unclear, set status to ambiguous and write one "
            "clarification question. If they only rejected it without saying what to change, set no_details.\n\n"
            f"{background_block(background)}"
            f"Current answers:\n{format_questions(questions)}\n\n"
            f"Current {self.spec.title}:\n{preview}\n\nUser reply:\n{user_text}"
        )
        return self._structured(ImprovementInterpretation, prompt)
