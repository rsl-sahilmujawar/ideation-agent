"""Product Vision artifact: what the product is for, who it serves, the value it gives, and its boundaries.

Business-level only. The vision says what the product should become, not how it is built.
Numbers and success measures come only from the user's answers; anything else is marked [UNVERIFIED].

Inputs: the pipeline gives this stage every approved earlier artifact (including business-goals.md) as
read-only background, so it runs after Business Goals.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...core.rendering import TBD, approved_document, checked_bullets, checked_line, flat, user_answer, user_input
from ...core.spec import ArtifactSpec, QuestionSpec, State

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


def _differentiation(state: State, draft: State, said: str) -> list[str]:
    """Differentiators come only from the user's own answer. Without one, nothing is stated."""
    if user_answer(state, "vision-differentiator") is None:
        return [f"- {TBD} The user did not describe a differentiator."]
    return checked_bullets(draft.get("differentiators") or [], said, f"{TBD} No differentiators were drafted.")


def render_body(state: State) -> str:
    draft = state.get("draft")
    if not draft:
        raise ValueError("cannot render product-vision.md: no draft yet")
    said = user_input(state)
    vision = flat(draft.get("vision"))
    vision_line = checked_line(vision, said) if vision else f"{TBD} The user did not describe the product's purpose."
    body = [
        "## Vision",
        "",
        vision_line,
        "",
        "## Target Users and Value",
        "",
        *checked_bullets(draft.get("target_users") or [], said, f"{TBD} No target users were described."),
        "",
        *checked_bullets(draft.get("value") or [], said, f"{TBD} No lasting value was described."),
        "",
        "## Differentiation",
        "",
        *_differentiation(state, draft, said),
        "",
        "## Success Measures",
        "",
        *checked_bullets(
            draft.get("success_measures") or [], said, f"{TBD} No success measures were provided by the user."
        ),
        "",
        "## Guiding Principles",
        "",
        *checked_bullets(draft.get("principles") or [], said, f"{TBD} No guiding principles were described."),
        "",
        "## Boundaries and Constraints",
        "",
        *checked_bullets(draft.get("out_of_scope") or [], said, f"{TBD} No boundaries were described."),
        *checked_bullets(draft.get("constraints") or [], said, f"{TBD} No constraints were described."),
    ]
    return "\n".join(body) + "\n"


def render_preview(state: State) -> str:
    return render_body(state).strip()


def render_artifact(state: State) -> str:
    return approved_document("Product Vision", render_body(state))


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
