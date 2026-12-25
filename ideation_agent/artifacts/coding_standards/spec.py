"""Coding Standards artifact: the rules the team's code must follow, and what enforces each one.

Rules are numbered and grouped in code. A rule is shown as enforced by a tool only if the user said so, because a
rule that nobody checks is easy to mistake for one that is.
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, Field

from ...core.rendering import (
    TBD,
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

Area = Literal[
    "Style and Naming",
    "Code Structure",
    "Error Handling and Logging",
    "Security",
    "Testing",
    "Documentation",
    "Version Control and Review",
    "Dependencies",
    "Other",
]

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec("cs-languages", "Which programming languages, versions and frameworks will the team use?"),
    QuestionSpec("cs-style", "Which style guide, formatter and linter should the code follow?"),
    QuestionSpec(
        "cs-structure", "How should code be organised, and which limits matter, such as layering or function size?"
    ),
    QuestionSpec("cs-errors", "How should code handle errors and write logs?"),
    QuestionSpec("cs-security", "Which security rules must code follow, such as for secrets, input and personal data?"),
    QuestionSpec("cs-testing", "Which kinds of tests are required, and what coverage must be reached?"),
    QuestionSpec("cs-docs", "What must be documented, and where?"),
    QuestionSpec("cs-review", "How are branches, commits and code reviews handled?"),
    QuestionSpec("cs-dependencies", "How are third-party packages chosen, approved and updated?"),
    QuestionSpec("cs-gates", "Which checks must pass before code is merged or released?"),
)

SYSTEM_PROMPT = """\
You are a technical lead writing the coding standards for a project's team.

Write rules that a reviewer or a tool can check: one requirement each, in plain words, starting with a verb. Prefer
a few rules that matter to a long list. Where the answers name a published style guide, refer to it and do not
restate it.

Ask one focused question at a time, and never ask again for an answer already given.
"""

REFINE_INSTRUCTIONS = (
    "Fill the CodingStandardsDraft fields.\n"
    "- overview: one or two sentences on what the standards cover.\n"
    "- languages: each language with its version, style guide, formatter and linter. Leave a value empty if the "
    "answers do not name it and it is not the usual choice for that language.\n"
    "- rules: one entry per rule, with its area. In enforced_by, name the tool or step that checks it, or leave it "
    "empty.\n"
    "- quality_gates: the checks that must pass before merging or releasing.\n"
    "- open_items: choices the team still has to make.\n"
    "Rules: keep the user's wording. Copy numbers exactly and do not add any, such as a coverage target."
)

APPROVAL_QUESTION = "Are these the standards your team should follow, or should anything change?"


class LanguageStandard(BaseModel):
    language: str
    version: str = ""
    style_guide: str = ""
    formatter: str = ""
    linter: str = ""


class CodingRule(BaseModel):
    area: Area = "Other"
    rule: str = Field(description="One requirement that can be checked, starting with a verb.")
    enforced_by: str = Field(default="", description="The tool or step that checks it. Empty if not known.")


class CodingStandardsDraft(BaseModel):
    overview: str = ""
    languages: list[LanguageStandard] = Field(default_factory=list)
    rules: list[CodingRule] = Field(default_factory=list)
    quality_gates: list[str] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- rendering


def _enforcement(rule: State, said: str) -> str:
    """How the rule is checked. Code review is the honest default when the user named no tool."""
    tool = flat(rule["enforced_by"])
    return tool if tool and is_stated(tool, said) else "Code review"


def _rules(rules: list[State], said: str) -> list[str]:
    """Rules grouped by area and numbered in the order shown. An area with no rule says so."""
    lines: list[str] = []
    number = 0
    for area in get_args(Area):
        in_area = [r for r in rules if r["area"] == area and flat(r["rule"])]
        if area == "Other" and not in_area:
            continue
        lines += [f"### {area}", ""]
        for rule in in_area:
            number += 1
            lines.append(
                f"- **CS-{number:02d}** {design_line(rule['rule'], said)} *Checked by: {_enforcement(rule, said)}.*"
            )
        if not in_area:
            lines.append(f"- {TBD} No rules yet.")
        lines.append("")
    return lines[:-1]


def render_body(state: State) -> str:
    draft = state.get("draft")
    if not draft or not any(flat(r["rule"]) for r in draft.get("rules") or []):
        raise ValueError("cannot render coding-standards.md: no rules identified")
    said = user_input(state)
    return design_body(
        [
            ("1. Overview", [design_line(draft["overview"], said)]),
            (
                "2. Languages and Tools",
                design_table(
                    ("Language", "Version", "Style guide", "Formatter", "Linter"),
                    [
                        (x["language"], x["version"], x["style_guide"], x["formatter"], x["linter"])
                        for x in draft["languages"]
                    ],
                    said,
                    "No languages were named.",
                ),
            ),
            ("3. Rules", _rules(draft["rules"], said)),
            ("4. Quality Gates", design_bullets(draft["quality_gates"], said, "None were described.")),
            ("5. Open Items", [f"- {flat(i)}" for i in draft["open_items"] if flat(i)] or ["- None identified"]),
        ]
    )


def render_preview(state: State) -> str:
    return render_body(state).strip()


def render_artifact(state: State) -> str:
    return approved_document("Coding Standards", render_body(state))


SPEC = ArtifactSpec(
    name="coding-standards",
    title="Coding Standards",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=CodingStandardsDraft,
    first_prompt="Describe the languages and tools your team uses, and any coding rules you already follow.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
    may_propose_design=True,
)
