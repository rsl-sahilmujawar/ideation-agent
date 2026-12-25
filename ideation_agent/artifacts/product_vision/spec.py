"""Product Vision artifact: what the product is for, who it serves, the value it gives, and its boundaries.

Business-level only. The vision says what the product should become, not how it is built.
Numbers and success measures come only from the user's answers; anything else is marked [UNVERIFIED].

Inputs: the pipeline gives this stage every approved earlier artifact (including business-goals.md) as
read-only background, so it runs after Business Goals.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from ...core import state as st
from ...core.spec import ArtifactSpec, QuestionSpec

UNVERIFIED = "[UNVERIFIED]"
TBD = "[TBD]"
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
_NO_ANSWER = re.compile(
    r"^\s*(not yet known|not known|unknown|not sure|no idea|don'?t know|i don'?t know|n/?a|none|"
    r"not provided|not applicable|tbd)\.?\s*$",
    re.IGNORECASE,
)

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("vision-purpose", "In one sentence, what is the product for?"),
    QuestionSpec("vision-users", "Who will the product mainly serve?"),
    QuestionSpec("vision-value", "What lasting value should those users get from it?"),
    QuestionSpec("vision-differentiator", "What should make it different from what people use today?"),
    QuestionSpec(
        "vision-success", "What would success look like in two to three years? Include numbers only if you know them."
    ),
    QuestionSpec("vision-principles", "Which principles should guide decisions about the product?"),
    QuestionSpec("vision-boundaries", "What should the product explicitly not try to do?"),
    QuestionSpec(
        "vision-constraints", "What constraints must it respect, such as budget, timing, regulation or policy?"
    ),
)

SYSTEM_PROMPT = """\
You are a product strategist writing a product vision for a business idea.

Describe what the product is for, who it serves, the lasting value it gives, what makes it different, and what it
should not do. Describe the product, not its architecture or technology. Never mention programming languages,
frameworks, APIs, databases or infrastructure.

Use only the user's words as facts. Never invent figures, targets, customers or competitors. If an answer is
unknown, keep it unknown rather than guessing.

Ask one question at a time, and never ask again for an answer already given.
"""

REFINE_INSTRUCTIONS = (
    "Fill the draft fields:\n"
    "- vision: one or two sentences stating what the product is for and who it serves.\n"
    "- target_users: one line per user group the answers name.\n"
    "- value: the lasting value each user group gets, one line each.\n"
    "- differentiators: what sets it apart, phrased as a hypothesis unless the user stated it as fact.\n"
    "- success_measures: only success measures the answers state. Copy any numbers exactly; do not add figures.\n"
    "- principles: the guiding principles the answers name.\n"
    "- out_of_scope: what the product should not do, as the answers state it.\n"
    "- constraints: the constraints the answers name.\n"
    "Rules: use only the answers. Questions marked as unknown must not appear as content. No technology or "
    "implementation detail."
)

APPROVAL_QUESTION = (
    "Does this product vision describe what you want the product to be, or would you like to change anything?"
)


class ProductVisionDraft(BaseModel):
    vision: str = Field(default="", description="One or two sentences: what the product is for and who it serves.")
    target_users: list[str] = Field(default_factory=list)
    value: list[str] = Field(default_factory=list, description="The lasting value each user group gets.")
    differentiators: list[str] = Field(default_factory=list)
    success_measures: list[str] = Field(default_factory=list)
    principles: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering


def _flat(text: str | None) -> str:
    return " ".join((text or "").split())


def _answer(state: dict, qid: str) -> str | None:
    entry = st.question_entry(state, qid)
    if entry["status"] != st.ANSWERED or not entry["answer"]:
        return None
    text = _flat(entry["answer"])
    return None if _NO_ANSWER.match(text) else text


def _user_input(state: dict) -> str:
    parts = [state["workflow"].get("initial_description") or ""]
    parts += [q["answer"] or "" for q in state["questions"] if q["status"] == st.ANSWERED]
    return " ".join(parts)


def _line(text: str, user_input: str) -> str:
    """A model line is kept only if every number in it appears in the user's input; otherwise it is marked."""
    text = _flat(text)
    supplied = set(_NUMBER.findall(user_input))
    if any(tok not in supplied for tok in _NUMBER.findall(text)):
        return f"{text} {UNVERIFIED}"
    return text


def _items(values: list[str], user_input: str, empty: str) -> list[str]:
    lines = [f"- {_line(v, user_input)}" for v in values if _flat(v)]
    return lines or [f"- {empty}"]


def _differentiation(state: dict, draft: dict, user_input: str) -> list[str]:
    """Differentiators come only from the user's own answer. Without one, nothing is stated."""
    if _answer(state, "vision-differentiator") is None:
        return [f"- {TBD} The user did not describe a differentiator."]
    return _items(draft.get("differentiators") or [], user_input, f"{TBD} No differentiators were drafted.")


def render_body(state: dict) -> str:
    draft = state.get("draft")
    if not draft:
        raise ValueError("cannot render product-vision.md: no draft yet")
    user_input = _user_input(state)
    vision = _flat(draft.get("vision"))
    vision_line = _line(vision, user_input) if vision else f"{TBD} The user did not describe the product's purpose."
    body = [
        "## Vision",
        "",
        vision_line,
        "",
        "## Target Users and Value",
        "",
        *_items(draft.get("target_users") or [], user_input, f"{TBD} No target users were described."),
        "",
        *_items(draft.get("value") or [], user_input, f"{TBD} No lasting value was described."),
        "",
        "## Differentiation",
        "",
        *_differentiation(state, draft, user_input),
        "",
        "## Success Measures",
        "",
        *_items(
            draft.get("success_measures") or [], user_input, f"{TBD} No success measures were provided by the user."
        ),
        "",
        "## Guiding Principles",
        "",
        *_items(draft.get("principles") or [], user_input, f"{TBD} No guiding principles were described."),
        "",
        "## Boundaries and Constraints",
        "",
        *_items(draft.get("out_of_scope") or [], user_input, f"{TBD} No boundaries were described."),
        *_items(draft.get("constraints") or [], user_input, f"{TBD} No constraints were described."),
    ]
    return "\n".join(body) + "\n"


def render_preview(state: dict) -> str:
    return render_body(state).strip()


def render_artifact(state: dict) -> str:
    return "\n".join(["# Product Vision", "", "Status: Approved", "", render_body(state)])


SPEC = ArtifactSpec(
    name="product-vision",
    title="Product Vision",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=ProductVisionDraft,
    first_prompt="Describe the product you have in mind, and why it should exist.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
)
