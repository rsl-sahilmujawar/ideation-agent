# Low-Level Design

Module contracts, data shapes and rules. Read [HLD.md](HLD.md) first.

## 1. Modules

| Module | Responsibility | Main names |
|---|---|---|
| `__main__` | Options, logging, wiring, session loop | `main` |
| `ui` | Terminal output, spinner | `Terminal` |
| `pipeline` | Stage order, session commands | `Pipeline`, `PipelineResult` |
| `background` | What a stage is told about earlier ones | `full_text`, `digest` |
| `status` | The text of `/status` | `status_text` |
| `core.workflow` | One artifact's turns: save, undo, reopen | `ArtifactWorkflow` |
| `core.nodes` | Steps of the conversation and their routing | `ArtifactTurn`, `build_graph` |
| `core.graph` | Runs named nodes until a pause or the end | `StateGraph`, `Turn` |
| `core.analyst` | Port to the model, and its result types | `ArtifactAnalyst` |
| `core.agent` | Strands adapter: prompts, retries, size check | `StrandsArtifactAgent` |
| `core.providers` | The model services: defaults, keys, error messages | `Provider`, `PROVIDERS` |
| `core.grounding` | Does an answer rest on the user's words? | `is_grounded` |
| `core.rendering` | Markdown helpers; `[TBD]`, `[UNVERIFIED]` and `[PROPOSED]` rules | `checked_line`, `design_line`, `design_table` |
| `core.state` | State shape, atomic files | `save_state`, `load_state` |
| `core.layout` | Every path in a project | `ProjectLayout` |
| `core.spec` | Definition of an artifact | `ArtifactSpec` |
| `core.messages`, `core.errors` | `Notice` types; `IdeationError` types | |
| `tools.web` | Search and page reading | `web_search`, `web_fetch` |

## 2. Main types

```mermaid
classDiagram
    class Pipeline {
        +start() PipelineResult
        +submit(text) PipelineResult
        +command(text) PipelineResult
    }
    class ArtifactWorkflow {
        +start() WorkflowResult
        +submit(text) WorkflowResult
        +skip() WorkflowResult
        +back() WorkflowResult | None
        +reopen()
    }
    class ArtifactAnalyst {
        <<protocol>>
        +extract_context()
        +prefill()
        +interpret_response()
        +refine()
        +decide()
        +interpret_improvement()
    }
    class ArtifactSpec {
        <<frozen>>
        +name, title, questions
        +system_prompt, refine_instructions
        +draft_model
        +render_preview(state) str
        +render_artifact(state) str
    }
    Pipeline o-- ArtifactWorkflow : current stage
    Pipeline --> ArtifactSpec : in order
    ArtifactWorkflow --> ArtifactSpec
    ArtifactWorkflow --> ArtifactAnalyst
    StrandsArtifactAgent ..|> ArtifactAnalyst
```

## 3. State file

```json
{
  "name": "problem-statement",
  "status": "in_progress | done",
  "detail": "preview shown for approval",
  "draft": null,
  "questions": [{"id": "...", "question": "...", "answer": null, "status": "pending | answered | unknown"}],
  "workflow": {
    "resume_at": "node to run on the next turn",
    "current_question": null,
    "approved": false,
    "prompt": "last prompt shown",
    "initial_description": "added after the first reply",
    "prefilled": [],
    "prefill_quotes": {}
  }
}
```

**Compatibility.** Node names (`resume_at`), artifact names and question IDs are saved here. Renaming one breaks
projects in progress, which is why two nodes keep a name from when Problem Statement was the only artifact.

## 4. Conversation graph

```mermaid
stateDiagram-v2
    [*] --> initialize_artifact
    initialize_artifact --> extract_problem_context: description
    extract_problem_context --> prefill_from_background
    prefill_from_background --> confirm_prefilled_answers: answers offered
    prefill_from_background --> check_question_completeness: none offered
    confirm_prefilled_answers --> check_question_completeness: ok / ask me
    confirm_prefilled_answers --> update_question_answers: change
    check_question_completeness --> ask_next_question: pending
    check_question_completeness --> refine_problem_statement: none pending
    ask_next_question --> process_user_response: reply
    process_user_response --> process_user_response: unclear
    process_user_response --> update_question_answers
    update_question_answers --> check_question_completeness
    refine_problem_statement --> request_approval
    request_approval --> generate_artifact: approve
    request_approval --> process_improvements: change
    process_improvements --> update_question_answers
    generate_artifact --> generate_artifact: file exists, ask
    generate_artifact --> complete_workflow
    complete_workflow --> [*]
```

A node returns the next node's name, `PAUSE` (wait for a reply) or `END`. A run stops with an error after 50 steps.

## 5. One turn

`ArtifactWorkflow._run`:

1. Copy the state, then run the graph on it.
2. On `AnalystError`, restore the copy and return an `ErrorNotice`. Nothing is saved.
3. Otherwise save the state, then add the copy to the undo history (30 at most).

The artifact is written in step 1, before the state is saved. If the process dies in between, the file exists and the
stage is still open; the next approval asks before overwriting it.

## 6. Rules for model results

| Result | Kept only if |
|---|---|
| Answer read from the description | Known question ID; not a non-answer; grounded in the description |
| Pre-filled answer | Pending question; the quote (12 or more characters) occurs in the background; grounded in the quote |
| Correction to an earlier answer | That question already has an answer; grounded in the reply |
| Requested change | Known question ID; not empty |
| Approval | A plain yes is decided in code; the model is asked only about other replies |

*Grounded*: every number, and at least 80% of the content words added beyond the question's wording, occur in the
source.

## 7. Model calls

- A new Strands agent per call, so no history carries over.
- `_check_fits` estimates tokens (4 characters each) and refuses a prompt that leaves under 2,048 for the reply.
- Up to 3 tries, waiting 1s then 2s. A missing model, a refused key or an oversized request is not retried. On Groq the
  client also waits as long as the service asks after a rate limit, up to 4 times in each try.
- A research step may make at most 6 tool calls. At the limit its findings are dropped.

## 8. Errors

| Error | Raised when | Result |
|---|---|---|
| `AnalystError` | A model call failed after every try, the prompt is too long, or the draft lacks its core content | Turn undone, notice shown, session goes on |
| `ProviderError` | The chosen service has no API key or its package is missing | Message, exit code 1 |
| `StateError` | A saved file is damaged | Message naming the file, exit code 1; the file is not changed |
| Any other | A bug | Traceback |

## 9. Adding an artifact

1. Create `artifacts/<name>/spec.py` with the question bank, prompts, draft model and renderers, and a `SPEC`.
2. Export `SPEC` from `artifacts/<name>/__init__.py` and add it to `STAGES`.
3. Add a scripted analyst to `tests/fakes.py`, map it in `tests/test_pipeline_full_chain.py`, and write
   `tests/test_<name>.py`.

Render rules: mark missing information `[TBD]`; pass model text through `checked_line` or `checked_bullets`; compute
in code anything that can be computed, such as a risk's rating. Raise `ValueError` if the draft lacks what the
document is about; the engine then undoes the turn.

A design stage sets `may_propose_design=True`, and must then pass every model-written design item through
`design_line`, `design_bullets` or `design_table`, so that proposals are labelled.
