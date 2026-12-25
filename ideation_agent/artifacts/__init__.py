"""Registry of artifact stages, in the order the pipeline runs them.

Ideation: Problem Statement -> Market Research -> Business Goals -> Product Vision ->
Feasibility Study -> Risk Assessment -> Proof of Concept.
Design: High-Level Design -> Low-Level Design -> Coding Standards.

A project that finished the ideation stages before the design stages existed resumes at High-Level Design.
"""

from . import (
    business_goals,
    coding_standards,
    feasibility_study,
    high_level_design,
    low_level_design,
    market_research,
    problem_statement,
    product_vision,
    proof_of_concept,
    risk_assessment,
)

STAGES = (
    problem_statement.SPEC,
    market_research.SPEC,
    business_goals.SPEC,
    product_vision.SPEC,
    feasibility_study.SPEC,
    risk_assessment.SPEC,
    proof_of_concept.SPEC,
    high_level_design.SPEC,
    low_level_design.SPEC,
    coding_standards.SPEC,
)
