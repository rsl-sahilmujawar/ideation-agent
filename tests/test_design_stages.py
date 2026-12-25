"""High-Level Design, Low-Level Design and Coding Standards: what is stated, what is proposed, what is missing."""

import pytest

from ideation_agent.artifacts.coding_standards.spec import SPEC as CS
from ideation_agent.artifacts.coding_standards.spec import CodingRule, CodingStandardsDraft, LanguageStandard
from ideation_agent.artifacts.high_level_design.spec import SPEC as HLD
from ideation_agent.artifacts.high_level_design.spec import (
    Component,
    HighLevelDesignDraft,
    Integration,
    QualityAttribute,
)
from ideation_agent.artifacts.low_level_design.spec import SPEC as LLD
from ideation_agent.artifacts.low_level_design.spec import (
    Flow,
    LowLevelDesignDraft,
    Module,
    Operation,
    Record,
    RecordField,
)
from ideation_agent.artifacts.problem_statement.spec import SPEC as PS
from ideation_agent.core import state as st
from ideation_agent.core.agent import DESIGN_RULE, NO_DESIGN_RULE, StrandsArtifactAgent
from ideation_agent.core.messages import ErrorNotice
from ideation_agent.core.workflow import ArtifactWorkflow
from tests.fakes import FakeHighLevelDesignAnalyst

DESIGN = (HLD, LLD, CS)


def _render(spec, draft, said=""):
    state = st.new_state(spec)
    state["workflow"]["initial_description"] = said
    state["draft"] = draft.model_dump()
    return spec.render_artifact(state)


@pytest.mark.parametrize("spec", DESIGN, ids=lambda s: s.name)
def test_question_ids_are_unique_and_only_design_stages_may_propose(spec):
    assert len(set(spec.question_ids)) == len(spec.questions)
    assert DESIGN_RULE in StrandsArtifactAgent(spec)._system_prompt
    assert NO_DESIGN_RULE not in StrandsArtifactAgent(spec)._system_prompt


def test_ideation_stages_still_forbid_design():
    prompt = StrandsArtifactAgent(PS)._system_prompt
    assert NO_DESIGN_RULE in prompt and DESIGN_RULE not in prompt


@pytest.mark.parametrize("spec", DESIGN, ids=lambda s: s.name)
def test_an_empty_draft_is_refused(spec):
    with pytest.raises(ValueError, match="cannot render"):
        _render(spec, spec.draft_model())


# ---------------------------------------------------------------- high-level design


def test_a_row_is_stated_only_if_every_cell_is():
    draft = HighLevelDesignDraft(
        components=[
            Component(name="Parking API", responsibility="Stores reports of free spaces"),
            Component(name="Parking API", responsibility="Stores reports of free spaces", technology="Kafka"),
        ]
    )
    out = _render(HLD, draft, said="A parking API stores reports of free spaces")
    assert "| Parking API | Stores reports of free spaces | TBD | Stated |" in out
    assert "| Parking API | Stores reports of free spaces | Kafka | Proposed |" in out


def test_a_number_the_user_did_not_give_is_a_proposal():
    draft = HighLevelDesignDraft(
        components=[Component(name="API")],
        quality_attributes=[
            QualityAttribute(attribute="Availability", target="99.5%"),
            QualityAttribute(attribute="Availability", target="99.99%"),
        ],
    )
    out = _render(HLD, draft, said="Availability of 99.5% in term time")
    assert "| Availability | 99.5% | Stated |" in out
    assert "| Availability | 99.99% | Proposed |" in out


def test_the_diagram_links_only_parts_that_exist_and_reports_the_rest():
    draft = HighLevelDesignDraft(
        components=[
            Component(name='Web "app"', depends_on=["parking api", "Cache", 'Web "app"']),
            Component(name="Parking API", depends_on=["Single sign-on"]),
        ],
        integrations=[Integration(system="Single sign-on")],
    )
    out = _render(HLD, draft)
    assert 'C1["Web &quot;app&quot;"]' in out
    assert 'X1(["Single sign-on (external)"])' in out
    assert "C1 --> C2" in out and "C2 --> X1" in out
    assert "C1 --> C1" not in out
    assert "The links in the diagram are the agent's reading of your answers. [PROPOSED]" in out
    assert 'Web "app" depends on Cache, which is not described in this design.' in out


# ---------------------------------------------------------------- low-level design


def test_an_operation_without_an_agreed_role_is_an_open_item():
    draft = LowLevelDesignDraft(
        operations=[
            Operation(name="GET /car-parks", allowed_roles="students"),
            Operation(name="POST /reports"),
            Operation(name="DELETE /reports", allowed_roles="administrators"),
        ]
    )
    out = _render(LLD, draft, said="students may call GET /car-parks")
    assert "Decide who may use GET /car-parks." not in out
    assert "Decide who may use POST /reports." in out
    assert "Decide who may use DELETE /reports." in out


def test_records_and_flows_are_rendered_in_order_with_proposals_marked():
    draft = LowLevelDesignDraft(
        modules=[Module(name="Reports")],
        records=[Record(name="Report", fields=[RecordField(name="status", type="uuid")]), Record(name="Car park")],
        flows=[Flow(name="Report", steps=["Student reports status", " ", "Send an email"])],
    )
    out = _render(LLD, draft, said="A student reports the status of a car park")
    assert "| status | uuid | TBD | Proposed |" in out
    assert "- [TBD] No fields were described." in out
    assert "1. Student reports status\n2. Send an email [PROPOSED]" in out


# ---------------------------------------------------------------- coding standards


def test_rules_are_numbered_by_area_and_empty_areas_say_so():
    draft = CodingStandardsDraft(
        rules=[
            CodingRule(area="Testing", rule="Write unit tests", enforced_by="pytest"),
            CodingRule(area="Style and Naming", rule="Follow PEP 8", enforced_by="Checkstyle"),
        ]
    )
    out = _render(CS, draft, said="Follow PEP 8. Write unit tests with pytest")
    assert "**CS-01** Follow PEP 8 *Checked by: Code review.*" in out  # Checkstyle was not the user's word
    assert "**CS-02** Write unit tests *Checked by: pytest.*" in out
    assert "### Security\n\n- [TBD] No rules yet." in out
    assert "### Other" not in out


def test_a_suggested_tool_makes_the_language_row_a_proposal():
    draft = CodingStandardsDraft(
        languages=[LanguageStandard(language="Python", linter="ruff")], rules=[CodingRule(rule="Test")]
    )
    assert "| Python | TBD | TBD | TBD | ruff | Proposed |" in _render(CS, draft, said="We use Python")


# ---------------------------------------------------------------- in the workflow


def test_an_incomplete_draft_undoes_the_turn_instead_of_ending_the_session(tmp_path):
    analyst = FakeHighLevelDesignAnalyst(draft=HighLevelDesignDraft(overview="No parts"))
    wf = ArtifactWorkflow(HLD, analyst, tmp_path)
    wf.start()
    wf.submit("A parking system")
    for _ in HLD.questions[:-1]:
        wf.skip()
    last = wf.current_question
    result = wf.skip()
    assert isinstance(result.messages[0], ErrorNotice)
    assert "The draft was incomplete" in result.messages[0]
    assert wf.current_question == last

    analyst.draft = FakeHighLevelDesignAnalyst.default_draft
    assert wf.skip().state["workflow"]["resume_at"] == "request_approval"
