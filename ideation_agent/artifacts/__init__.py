"""Registry of artifact stages, in the order the pipeline runs them."""

from . import business_goals, market_research, problem_statement

STAGES = (problem_statement.SPEC, market_research.SPEC, business_goals.SPEC)
