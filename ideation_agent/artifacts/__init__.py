"""Registry of artifact stages, in the order the pipeline runs them.

Final Inception order:
Problem Statement -> Market Research -> Business Goals -> Product Vision ->
Feasibility Study -> Risk Assessment -> Proof of Concept.

Specs must be appended here only after their implementation is available.
"""

from . import (
    business_goals,
    feasibility_study,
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
)
