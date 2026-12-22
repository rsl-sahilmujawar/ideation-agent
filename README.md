# Ideation Agent

A single entry point that runs the ideation pipeline for a project. Each artifact is a conversation:
the agent asks one question at a time, drafts the artifact, and writes it only after the user approves.
Artifacts run in order. The next one starts automatically when the previous one is approved and written.

Stages: **Problem Statement** → **Market Research** → **Business Goals** → **Product Vision** → **Risk Assessment**.

## Run it

```bash
cd ~/Downloads/ideation-agent
./.venv/bin/python -m ideation_agent --project ./output/my-project
```

Requirements: `ollama serve` running, and the model pulled (`ollama pull llama3.1`).
Set `IDEATION_MODEL` or pass `--model` to use another model, and `OLLAMA_HOST` or `--host` for a non-default server.

- Type your message at the `you>` prompt. Type `/quit` to stop. Progress is kept.
- Re-running with the same `--project` resumes at the stage and question where you stopped.
- Output: `<project>/ideation/problem-statement.md`, `market-research.md`, `business-goals.md`, `product-vision.md`, then `risk-assessment.md`.
Business Goals reads the approved Problem Statement and Market Research from disk, so it cannot start before they exist.
Run it in the same command; there is no separate `--phase` flag.
- Progress: `<project>/.state/<artifact>.json`, saved after every turn.

## Layout

```
ideation_agent/
  __main__.py              single entry point (python -m ideation_agent)
  pipeline.py              runs the stages in order; chains them on approval; restart-safe
  core/                    shared engine, used by every artifact
    spec.py                ArtifactSpec: what defines one artifact (questions, prompts, draft shape, renderers)
    graph.py               small StateGraph runner: named nodes, conditional routes, pause and resume
    workflow.py            the eleven workflow nodes, and ArtifactWorkflow (persistence and resume)
    state.py               state schema, question helpers, atomic JSON save and load
    agent.py               the Strands agent on Ollama, configured from a spec; structured-output models
  artifacts/               one folder per artifact; each defines a SPEC
    __init__.py            STAGES: the pipeline order
    problem_statement/spec.py
    market_research/spec.py
    business_goals/spec.py     business goals: outcomes, priority, timing, dependencies, constraints
    product_vision/spec.py     product vision; receives every approved earlier artifact as background
    risk_assessment/spec.py    business risks; ratings and mitigations shown only when the user gave them
tests/
  fakes.py                 scripted analysts for deterministic tests
  test_workflow.py         Problem Statement workflow
  test_market_research.py  Market Research render guard and workflow
  test_business_goals.py   Business Goals render rules and workflow
  test_product_vision.py   Product Vision render rules and workflow
  test_pipeline.py         chaining, restart, skipping, background context
  test_integration_ollama.py   real-model tests (marked `integration`)
```

**Adding an artifact:** create `artifacts/<name>/spec.py` with questions, prompts, a draft model and renderers,
expose `SPEC`, and append it to `STAGES` in `artifacts/__init__.py`. No engine code changes are needed.

## How the pipeline runs

1. On start, the pipeline finds the first stage whose state is not `done`. Completed stages are skipped.
2. A stage is `done` only after the user approves and its file is written.
3. When a stage completes during a turn, the next stage starts in the same turn and shows its first question.
4. Each stage gets the text of earlier approved artifacts as read-only background. Market Research does not
   treat that background as a source of market facts.
5. Nothing is chained from a draft. Approval is never assumed.

## Risk Assessment

Risk Assessment runs last. A risk's likelihood, impact, mitigation and owner appear only when the user gave them. Anything else is `[TBD]`. Model-written ratings that are not High, Medium or Low are discarded.

## Product Vision and its inputs

Product Vision runs last. The pipeline hands it the approved text of every earlier artifact (Problem Statement,
Market Research and Business Goals) as read-only background. It does not treat that background as a source of facts
unless the user supplied them.

## Workflow (per artifact)

```
initialize -> (wait: description) -> extract -> update answers -> check
  pending questions? -> ask next -> (wait) process reply -> update -> check ...
  none pending       -> refine -> request approval -> (wait)
     approve         -> generate artifact -> complete
     improve/reject  -> process improvements -> (wait if unclear) -> update -> check ...
```

Rules the engine enforces, whatever the model returns:

- **One question at a time**, in the order of the spec's question bank.
- **Ambiguity:** the question stays pending and the agent's clarification is asked.
- **Unknown:** stored as `unknown` with the answer `Unknown`. The question is not asked again.
- **Corrections:** may overwrite an answer the user already gave. Corrections to pending questions are ignored.
- **Unknown question IDs** from the model are dropped. Empty answers are never stored.
- **Overwrite:** an existing artifact file is replaced only after the user replies `overwrite`.
- **Approval:** `generate_artifact` refuses to run unless the user approved.

### Market Research guard

The agent has no web access, so the renderer applies the rules, not the model:

- Market size, trends and sources come only from the user's answers. Otherwise they are `[TBD]`.
- A competitor is stated as sourced only if the user's own words name it. Otherwise it is marked `[UNVERIFIED]`.
- A number in model-written text that the user did not supply is marked `[UNVERIFIED]`.
- The status quo comes from the user's answer, not from the model.
- Differentiation hypotheses are stated only when the user described a differentiation. A reply such as "Not yet known" or an unknown answer yields a `[TBD]` line instead.
- Replies that mean no answer ("not known", "not provided", "unknown", "n/a") are treated as unanswered for market size, trends, sources and the status quo.

## Tests

```bash
./.venv/bin/python -m pytest -m "not integration"   # deterministic, no model needed
./.venv/bin/python -m pytest -m integration -s      # real Ollama model; several minutes
```

## Decisions

- **Orchestration:** the repo had no StateGraph of its own, and the spec rules out LangGraph. `core/graph.py` is a
  small in-house runner with the same shape: named nodes, conditional edges, explicit state. It uses only the standard library.
- **Structured output:** Strands' `Agent.structured_output` is deprecated, but the non-deprecated call on invocation
  failed to produce output with llama3.1 during testing. `core/agent.py` keeps the working call.
- **Output layout:** `<project>/ideation/` and `<project>/.state/`, following the earlier layout.
