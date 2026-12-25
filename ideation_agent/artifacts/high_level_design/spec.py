"""High-Level Design artifact: the system's scope, quality targets, main parts, and how they fit together.

The sections follow common practice: a C4-style component view, quality attributes with measurable targets, and
decisions recorded with their alternatives and reasons.

The model may propose a choice the user left open. The renderer compares every item with the user's own words and
labels the rest as proposals. The component diagram is drawn in code from the component list, so the two agree.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...core.rendering import (
    PROPOSED,
    approved_document,
    design_body,
    design_bullets,
    design_line,
    design_table,
    flat,
    user_input,
)
from ...core.spec import ArtifactSpec, QuestionSpec, State

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("hld-scope", "What must the first release of the system do, and what is left out of it?"),
    QuestionSpec(
        "hld-load", "Who or what will use the system, and how much load do you expect (users, requests, data)?"
    ),
    QuestionSpec(
        "hld-quality",
        "Which qualities matter most, such as speed, availability or security, and what is the target for each?",
    ),
    QuestionSpec("hld-constraints", "Which platforms, technologies, standards or budgets are already fixed?"),
    QuestionSpec("hld-components", "What are the main parts of the system, and what is each one responsible for?"),
    QuestionSpec("hld-integrations", "Which external systems must it connect to, and what is exchanged with each?"),
    QuestionSpec(
        "hld-data", "What are the main kinds of data, where should each be stored, and how long must it be kept?"
    ),
    QuestionSpec("hld-security", "How do users sign in, who may do what, and which data is sensitive or regulated?"),
    QuestionSpec("hld-deployment", "Where will the system run, and which environments do you need?"),
    QuestionSpec("hld-operations", "How will the system be monitored, backed up and recovered after a failure?"),
    QuestionSpec(
        "hld-decisions", "Which design decisions are already made, what else was considered, and why were they chosen?"
    ),
)

SYSTEM_PROMPT = """\
You are a software architect writing the high-level design of a system, after its ideation is approved.

Describe the system at the level of its main parts: what each is responsible for, how they connect, where data
lives, and which quality targets the design must meet. Leave classes, endpoints and database fields to the
low-level design.

Prefer the simplest design that meets the stated needs. Do not add a part, service or technology that no stated
need calls for. Ask one focused question at a time, and never ask again for an answer already given.
"""

REFINE_INSTRUCTIONS = (
    "Fill the HighLevelDesignDraft fields.\n"
    "- overview: two or three sentences on what the system does and the shape of the design.\n"
    "- in_scope, out_of_scope: capabilities of the first release, and what is left out.\n"
    "- quality_attributes: one entry per quality the answers name, with its target. Copy numbers exactly. Leave "
    "target empty when none was given.\n"
    "- constraints: what the answers say is fixed.\n"
    "- components: every main part, with one responsibility each. Leave technology empty unless the answers name it "
    "or a stated need decides it. In depends_on, list the exact names of the components or integrations it calls.\n"
    "- integrations: external systems only, with what is exchanged and what happens if they are unavailable.\n"
    "- data_stores: each kind of data, where it is stored and how long it is kept.\n"
    "- security, deployment, operations: one point per line.\n"
    "- decisions: decisions the answers state, with the alternatives considered and the reason.\n"
    "- open_items: questions that must be settled before detailed design.\n"
    "Rules: keep the user's wording and names. Do not add figures. Leave a field empty rather than guess a fact."
)

APPROVAL_QUESTION = "Does this high-level design describe the system you want to build, or should anything change?"


class QualityAttribute(BaseModel):
    attribute: str = Field(description="The quality, such as availability.")
    target: str = Field(default="", description="The measurable target, copied from the answers. Empty if not given.")


class Component(BaseModel):
    name: str
    responsibility: str = ""
    technology: str = ""
    depends_on: list[str] = Field(default_factory=list, description="Exact names of components or integrations.")


class Integration(BaseModel):
    system: str = Field(description="The external system's name.")
    exchange: str = Field(default="", description="What is sent or received.")
    if_unavailable: str = Field(default="", description="What the system does when it is unavailable.")


class DataStore(BaseModel):
    data: str = Field(description="The kind of data.")
    storage: str = ""
    retention: str = ""


class DesignDecision(BaseModel):
    decision: str
    alternatives: str = ""
    reason: str = ""


class HighLevelDesignDraft(BaseModel):
    overview: str = ""
    in_scope: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    quality_attributes: list[QualityAttribute] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    components: list[Component] = Field(default_factory=list)
    integrations: list[Integration] = Field(default_factory=list)
    data_stores: list[DataStore] = Field(default_factory=list)
    security: list[str] = Field(default_factory=list)
    deployment: list[str] = Field(default_factory=list)
    operations: list[str] = Field(default_factory=list)
    decisions: list[DesignDecision] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering


# The links come from the model, and a picture has no room for a label on each.
LINKS_NOTE = f"The links in the diagram are the agent's reading of your answers. {PROPOSED}"


def _label(name: str) -> str:
    """Text that is safe inside a quoted Mermaid label."""
    return flat(name).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def _node_ids(draft: State) -> dict[str, str]:
    """Diagram node for each component and integration, by lower-case name. The first use of a name wins."""
    ids: dict[str, str] = {}
    for prefix, names in (
        ("C", [c["name"] for c in draft["components"]]),
        ("X", [i["system"] for i in draft["integrations"]]),
    ):
        for n, name in enumerate(names, start=1):
            if flat(name):
                ids.setdefault(flat(name).lower(), f"{prefix}{n}")
    return ids


def component_diagram(draft: State) -> list[str]:
    """Mermaid view of the components, the external systems, and the links between them that exist in the draft."""
    ids = _node_ids(draft)
    lines = ["```mermaid", "flowchart LR"]
    for component in draft["components"]:
        node = ids.get(flat(component["name"]).lower())
        if node and not any(line.startswith(f"    {node}[") for line in lines):
            lines.append(f'    {node}["{_label(component["name"])}"]')
    for integration in draft["integrations"]:
        node = ids.get(flat(integration["system"]).lower(), "")
        if node.startswith("X") and not any(line.startswith(f"    {node}(") for line in lines):
            lines.append(f'    {node}(["{_label(integration["system"])} (external)"])')
    links = []
    for component in draft["components"]:
        source = ids.get(flat(component["name"]).lower())
        for target in (ids.get(flat(d).lower()) for d in component["depends_on"]):
            if source and target and source != target:
                links.append(f"    {source} --> {target}")
    return [*lines, *dict.fromkeys(links), "```"]


def unknown_dependencies(draft: State) -> list[str]:
    """Links to a part the draft does not list. They are not drawn, so they are reported as open items."""
    ids = _node_ids(draft)
    return [
        f"{flat(c['name'])} depends on {flat(d)}, which is not described in this design."
        for c in draft["components"]
        for d in c["depends_on"]
        if flat(d) and flat(d).lower() not in ids
    ]


def render_body(state: State) -> str:
    draft = state.get("draft")
    if not draft or not draft.get("components"):
        raise ValueError("cannot render high-level-design.md: no components identified")
    said = user_input(state)
    open_items = [f"- {flat(item)}" for item in draft["open_items"] if flat(item)]
    open_items += [f"- {item}" for item in unknown_dependencies(draft)]

    sections: list[tuple[str, list[str]]] = [
        ("1. Overview", [design_line(draft["overview"], said)]),
        (
            "2. Scope",
            [
                "### In Scope",
                "",
                *design_bullets(draft["in_scope"], said, "Not described."),
                "",
                "### Out of Scope",
                "",
                *design_bullets(draft["out_of_scope"], said, "Not described."),
            ],
        ),
        (
            "3. Quality Attributes",
            design_table(
                ("Quality", "Target"),
                [(q["attribute"], q["target"]) for q in draft["quality_attributes"]],
                said,
                "No quality targets were given.",
            ),
        ),
        ("4. Constraints", design_bullets(draft["constraints"], said, "None were given.")),
        (
            "5. Components",
            [
                *component_diagram(draft),
                "",
                LINKS_NOTE,
                "",
                *design_table(
                    ("Component", "Responsibility", "Technology"),
                    [(c["name"], c["responsibility"], c["technology"]) for c in draft["components"]],
                    said,
                    "None were identified.",
                ),
            ],
        ),
        (
            "6. External Integrations",
            design_table(
                ("System", "Exchange", "If unavailable"),
                [(i["system"], i["exchange"], i["if_unavailable"]) for i in draft["integrations"]],
                said,
                "None were identified.",
            ),
        ),
        (
            "7. Data",
            design_table(
                ("Data", "Storage", "Retention"),
                [(d["data"], d["storage"], d["retention"]) for d in draft["data_stores"]],
                said,
                "No data was described.",
            ),
        ),
        ("8. Security", design_bullets(draft["security"], said, "Not described.")),
        ("9. Deployment", design_bullets(draft["deployment"], said, "Not described.")),
        ("10. Operations", design_bullets(draft["operations"], said, "Not described.")),
        (
            "11. Design Decisions",
            design_table(
                ("Decision", "Alternatives", "Reason"),
                [(d["decision"], d["alternatives"], d["reason"]) for d in draft["decisions"]],
                said,
                "None are recorded yet.",
            ),
        ),
        ("12. Open Items", open_items or ["- None identified"]),
    ]
    return design_body(sections)


def render_preview(state: State) -> str:
    return render_body(state).strip()


def render_artifact(state: State) -> str:
    return approved_document("High-Level Design", render_body(state))


SPEC = ArtifactSpec(
    name="high-level-design",
    title="High-Level Design",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=HighLevelDesignDraft,
    first_prompt="Describe the system you want to build: its main parts, and anything about the design already decided.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
    may_propose_design=True,
)
