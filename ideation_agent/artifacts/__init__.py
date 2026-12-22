"""Registry of artifact stages, in the order the pipeline runs them.

Final Inception order:
Problem Statement -> Market Research -> Business Goals -> Product Vision ->
Feasibility Study -> Risk Assessment -> Proof of Concept.

Specs must be appended here only after their implementation is available.
"""

from . import business_goals, market_research, problem_statement, product_vision, risk_assessment

STAGES = (
    problem_statement.SPEC,
    market_research.SPEC,
    business_goals.SPEC,
    product_vision.SPEC,
    risk_assessment.SPEC,
)
