"""Low-Level Design artifact: the modules, operations, data and rules a developer needs to start building.

As in the High-Level Design, the model may propose what the user left open, and the renderer labels it.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...core.rendering import (
    approved_document,
    design_body,
    design_bullets,
    design_line,
    design_table,
    flat,
    is_stated,
    user_input,
)
from ...core.spec import ArtifactSpec, QuestionSpec, State

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("lld-modules", "Which modules or services make up each main part, and what does each one do?"),
    QuestionSpec(
        "lld-operations", "What operations or API endpoints are needed, and what goes in and comes out of each?"
    ),
    QuestionSpec("lld-data-model", "What are the main records, and which fields does each one have?"),
    QuestionSpec("lld-rules", "Which business rules, calculations or status changes must the code apply?"),
    QuestionSpec("lld-flows", "Walk through the most important flow, step by step. What happens in what order?"),
    QuestionSpec("lld-validation", "Which inputs must be checked, and what makes each one valid?"),
    QuestionSpec(
        "lld-errors", "What can fail, and what should the system do each time: retry, stop, or tell the user?"
    ),
    QuestionSpec(
        "lld-concurrency", "What may happen at the same time or twice, such as two people changing one record?"
    ),
    QuestionSpec("lld-access", "Which roles may perform each operation?"),
    QuestionSpec("lld-observability", "What must be logged or measured, and what must never be logged?"),
    QuestionSpec("lld-testing", "Which behaviours must be covered by tests before release?"),
)

SYSTEM_PROMPT = """\
You are a senior software engineer writing the low-level design of a system from its high-level design.

Give developers enough to start building: modules, operations with their inputs, outputs and errors, records and
their fields, and the rules the code must apply. Stay within the parts the high-level design describes.

Prefer the simplest design that meets the stated needs. Do not write code. Ask one focused question at a time, and
never ask again for an answer already given.
"""

REFINE_INSTRUCTIONS = (
    "Fill the LowLevelDesignDraft fields.\n"
    "- overview: two or three sentences on what this design covers.\n"
    "- modules: each module, its single responsibility, and the high-level component it belongs to.\n"
    "- operations: each operation or endpoint, with its input, output, errors and the roles allowed to use it.\n"
    "- records: each record and its fields. For a field, give its type and rule only if the answers support them.\n"
    "- flows: the flows the answers describe, as ordered steps.\n"
    "- business_rules, validation, error_handling, concurrency, observability, testing: one point per line.\n"
    "- open_items: questions that must be settled before coding.\n"
    "Rules: keep the user's wording and names. Do not add figures. Leave a field empty rather than guess a fact."
)

APPROVAL_QUESTION = "Is this low-level design correct and detailed enough to start building, or should anything change?"


class Module(BaseModel):
    name: str
    responsibility: str = ""
    component: str = Field(default="", description="The high-level component it belongs to.")


class Operation(BaseModel):
    name: str = Field(description='The operation or endpoint, such as "POST /bookings".')
    input: str = ""
    output: str = ""
    errors: str = ""
    allowed_roles: str = ""


class RecordField(BaseModel):
    name: str
    type: str = ""
    rule: str = Field(default="", description="Such as required, unique, or a limit.")


class Record(BaseModel):
    name: str
    fields: list[RecordField] = Field(default_factory=list)


class Flow(BaseModel):
    name: str
    steps: list[str] = Field(default_factory=list)


class LowLevelDesignDraft(BaseModel):
    overview: str = ""
    modules: list[Module] = Field(default_factory=list)
    operations: list[Operation] = Field(default_factory=list)
    records: list[Record] = Field(default_factory=list)
    flows: list[Flow] = Field(default_factory=list)
    business_rules: list[str] = Field(default_factory=list)
    validation: list[str] = Field(default_factory=list)
    error_handling: list[str] = Field(default_factory=list)
    concurrency: list[str] = Field(default_factory=list)
    observability: list[str] = Field(default_factory=list)
    testing: list[str] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering


def _records(records: list[State], said: str) -> list[str]:
    lines: list[str] = []
    for record in records:
        lines += [
            f"### {design_line(record['name'], said)}",
            "",
            *design_table(
                ("Field", "Type", "Rule"),
                [(f["name"], f["type"], f["rule"]) for f in record["fields"]],
                said,
                "No fields were described.",
            ),
            "",
        ]
    return lines[:-1] or design_bullets([], said, "No records were described.")


def _flows(flows: list[State], said: str) -> list[str]:
    lines: list[str] = []
    for flow in flows:
        steps = [step for step in flow["steps"] if flat(step)]
        lines += [
            f"### {design_line(flow['name'], said)}",
            "",
            *(
                [f"{n}. {design_line(step, said)}" for n, step in enumerate(steps, start=1)]
                or design_bullets([], said, "No steps.")
            ),
            "",
        ]
    return lines[:-1] or design_bullets([], said, "No flows were described.")


def _operations_without_roles(operations: list[State], said: str) -> list[str]:
    """An operation with no agreed role is a security gap, so it is always listed, whatever the model wrote."""
    return [
        f"- Decide who may use {flat(op['name'])}."
        for op in operations
        if not flat(op["allowed_roles"]) or not is_stated(op["allowed_roles"], said)
    ]


def render_body(state: State) -> str:
    draft = state.get("draft")
    if not draft or not (draft.get("modules") or draft.get("operations")):
        raise ValueError("cannot render low-level-design.md: no modules or operations identified")
    said = user_input(state)
    open_items = [f"- {flat(item)}" for item in draft["open_items"] if flat(item)]
    open_items += _operations_without_roles(draft["operations"], said)
    return design_body(
        [
            ("1. Overview", [design_line(draft["overview"], said)]),
            (
                "2. Modules",
                design_table(
                    ("Module", "Responsibility", "Component"),
                    [(m["name"], m["responsibility"], m["component"]) for m in draft["modules"]],
                    said,
                    "No modules were described.",
                ),
            ),
            (
                "3. Operations",
                design_table(
                    ("Operation", "Input", "Output", "Errors", "Allowed roles"),
                    [
                        (o["name"], o["input"], o["output"], o["errors"], o["allowed_roles"])
                        for o in draft["operations"]
                    ],
                    said,
                    "No operations were described.",
                ),
            ),
            ("4. Data Model", _records(draft["records"], said)),
            ("5. Key Flows", _flows(draft["flows"], said)),
            ("6. Business Rules", design_bullets(draft["business_rules"], said, "None were described.")),
            ("7. Validation", design_bullets(draft["validation"], said, "Not described.")),
            ("8. Error Handling", design_bullets(draft["error_handling"], said, "Not described.")),
            ("9. Concurrency", design_bullets(draft["concurrency"], said, "Not described.")),
            ("10. Observability", design_bullets(draft["observability"], said, "Not described.")),
            ("11. Testing", design_bullets(draft["testing"], said, "Not described.")),
            ("12. Open Items", open_items or ["- None identified"]),
        ]
    )


def render_preview(state: State) -> str:
    return render_body(state).strip()


def render_artifact(state: State) -> str:
    return approved_document("Low-Level Design", render_body(state))


SPEC = ArtifactSpec(
    name="low-level-design",
    title="Low-Level Design",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=LowLevelDesignDraft,
    first_prompt="Describe how the system should work inside: its modules, operations and main records.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
    may_propose_design=True,
)
