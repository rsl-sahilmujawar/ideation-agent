"""Registry of artifact stages, in the order the pipeline runs them."""

from . import market_research, problem_statement, proof_of_concept

STAGES = (problem_statement.SPEC, market_research.SPEC, proof_of_concept.SPEC)
