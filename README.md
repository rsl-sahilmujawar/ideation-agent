# Ideation Agent: Problem Statement workflow

A conversational workflow that turns a business problem description into an approved
`problem-statement.md`. It uses a Strands agent on a local Ollama model, with a
deterministic state graph deciding every transition.

## Run it

```bash
python3 -m venv .venv && ./.venv/bin/pip install strands-agents ollama pydantic
ollama serve            # in another terminal, if not already running
ollama pull llama3.1    # or set IDEATION_MODEL to a model you have

./.venv/bin/python -m ideation_agent --project ./output/my-project
```

Run the Business Goals phase after `ideation/problem-statement.md` and
`ideation/market-research.md` exist:

```bash
./.venv/bin/python -m ideation_agent --phase business-goals --project ./output/my-project
```

- Describe the problem, answer the follow-up questions, review the statement, then approve.
- On approval the file is written to `<project>/ideation/problem-statement.md`.
- Progress is saved to `<project>/.state/problem-statement.json` after every turn.
  Re-run with the same `--project` to resume. `/quit` stops without losing progress.
- If the file already exists, the workflow asks before replacing it (`overwrite` or `cancel`).

Options: `--model` (default `llama3.1:latest`, or `IDEATION_MODEL`), `--host` (or `OLLAMA_HOST`).

## Layout

| Path | Role |
|---|---|
| `ideation_agent/questions.py` | The nine generic questions and their stable IDs. Config, separate from the prompt. |
| `ideation_agent/prompts.py` | The Product Owner / Business Analyst system prompt. |
| `ideation_agent/agent.py` | `StrandsProblemStatementAgent` (Strands + Ollama) and the structured-output models. The agent does language work only. |
| `ideation_agent/graph.py` | A small state-graph runner: named nodes, conditional routes, pause and resume. |
| `ideation_agent/workflow.py` | The eleven nodes, their routes, and `ProblemStatementWorkflow` (persistence and resume). |
| `ideation_agent/state.py` | State schema, question helpers, atomic JSON save and load. |
| `ideation_agent/artifact.py` | Renders and writes the Markdown artifact. |
| `ideation_agent/__main__.py` | The interactive command-line loop. |
| `tests/` | Deterministic workflow tests (`fakes.py` scripts the agent) and an Ollama integration test. |

## State

```json
{
  "name": "problem-statement",
  "status": "in_progress | done",
  "detail": "<consolidated statement>",
  "questions": [{"id", "question", "answer", "status": "pending | answered | unknown"}],
  "workflow": {"resume_at", "current_question", "approved", "prompt", "initial_description"}
}
```

`resume_at` is the node that runs on the next user message. It is what makes a
restarted process pick up where it stopped.

## Workflow

```
initialize_artifact -> (wait: description)
extract_problem_context -> update_question_answers -> check_question_completeness
   pending questions? -> ask_next_question -> (wait) process_user_response -> update_question_answers ...
   none pending       -> refine_problem_statement -> request_approval -> (wait)
       approve        -> generate_artifact -> complete_workflow -> END
       improve/reject -> process_improvements -> (wait if unclear) -> update_question_answers -> check ...
```

Transition rules:

- **Who decides:** nodes choose every route. The agent returns text or validated structured
  results only. Unknown question IDs and empty answers from the model are dropped.
- **Sequential questions:** one question per message. Only the first still-pending question is asked.
- **Ambiguity:** the question stays pending and the agent's clarification is asked.
- **Unknown:** stored as `unknown` with the answer `Unknown`. The question is not asked again.
- **Corrections:** may overwrite an answer that is already given. Corrections to pending questions are ignored.
- **Approval:** never assumed. `generate_artifact` refuses to run unless `workflow.approved` is true.
- **Overwrites:** an existing `problem-statement.md` is replaced only after the user replies `overwrite`.

## Tests

```bash
./.venv/bin/python -m pytest tests/test_workflow.py          # deterministic, no model needed
./.venv/bin/python -m pytest -m integration -s               # real Ollama model
```

## Decisions

- **Orchestration:** the repo had no StateGraph of its own, and the spec rules out LangGraph. So
  `graph.py` is a small in-house runner with the same shape: named nodes, conditional edges and
  explicit state. It has no dependency beyond the standard library.
- **Output location:** `<project>/ideation/` and `<project>/.state/`, following the earlier
  `ideation_agent` and campus-parking run layout.
