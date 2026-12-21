"""Registry of artifact stages, in the order the pipeline runs them."""

from . import feasibility_study, market_research, problem_statement

STAGES = (problem_statement.SPEC, market_research.SPEC, feasibility_study.SPEC)
