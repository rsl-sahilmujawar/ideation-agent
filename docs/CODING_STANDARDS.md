# Coding Standards

Rules marked ⚙ are checked by CI. The others are for review.

## Checks

```bash
ruff check .                        # lint
ruff format --check .               # format
mypy                                # types, strict
pytest -m "not integration" --cov   # tests, at least 90% coverage
```

`ruff check --fix . && ruff format .` fixes most findings.

## Style

- ⚙ PEP 8, formatted by ruff, 120 columns. Do not format by hand.
- ⚙ Every function in the package has full type annotations. Avoid `Any` outside JSON-shaped state.
- ⚙ Cyclomatic complexity is at most 10 per function.
- Names say what a thing is for. No abbreviations beyond those in use (`st` for `core.state`, `qid`).
- Comments and docstrings say *why*, or state a rule the code cannot show. Do not restate the code.
- A `noqa` names its rule and gives the reason.

## Design

- ⚙ Dependencies point inwards (see [HLD.md](HLD.md)). `core` never imports `artifacts`, `tools` or `pipeline`.
- Pass collaborators in. Only `__main__` builds the real model adapter.
- One reason to change per module. Split a module when it gains a second one, not at a line count.
- Prefer a function to a class with one method, and a frozen dataclass to a dict for new structures.
- Share code when the *rule* is the same, not when two lines merely look alike.
- Do not add a layer, option or abstraction until something uses it.

## Model output

- Treat it as untrusted input: validate with Pydantic, then check it against the user's words.
- The model never routes, approves or writes files.
- Anything computable is computed in code.
- Prompts, node names and question IDs are behaviour. Change them as deliberately as code, and test prompts on the
  real model.

## Errors and logging

- Raise an `IdeationError` subclass for an expected failure, with a message that tells the user what to do.
- Catch the narrowest type you can handle. Let bugs surface.
- Log through `logging.getLogger(__name__)`. Never log user text, prompts, replies or keys.

## Security

- No secrets in code, state or logs. Read them from the environment.
- Validate an address before opening it, and again on each redirect.
- Write files through `write_text_atomic`, at paths from `ProjectLayout`.

## Tests

- Every behaviour change comes with a test; every fixed bug with one that failed before.
- Name a test after the behaviour: `test_a_missing_model_is_not_retried`.
- Unit tests need no network or model. Those that do are marked `integration`.
- Fake at the port (`ArtifactAnalyst`), not inside the workflow.

## Git

- One topic per branch and pull request. Keep formatting-only changes in their own commit.
- Commit subject: imperative, under 72 characters. The body says why.
