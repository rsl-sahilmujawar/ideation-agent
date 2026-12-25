# Ideation Agent

A single entry point that runs the ideation pipeline for a project. Each artifact is a conversation:
the agent asks one question at a time, drafts the artifact, and writes it only after the user approves.
Artifacts run in order. The next one starts automatically when the previous one is approved and written.

The stages, in the order the pipeline runs them. Each one writes one file to `ideation/`.

Ideation: **Problem Statement** → **Market Research** → **Business Goals** → **Product Vision** → **Feasibility Study** → **Risk Assessment** → **Proof of Concept**

Design: **High-Level Design** → **Low-Level Design** → **Coding Standards**

```
ideation/
├── problem-statement.md
├── market-research.md
├── business-goals.md
├── product-vision.md
├── feasibility-study.md
├── risk-assessment.md
├── proof-of-concept.md
├── high-level-design.md
├── low-level-design.md
└── coding-standards.md
```

The order is defined by `STAGES` in `ideation_agent/artifacts/__init__.py`.

## Run it

Python 3.12 or later. Once, from the repository root:

```bash
python3.12 -m venv .venv
./.venv/bin/pip install -e ".[dev]"
```

Then:

```bash
./.venv/bin/python -m ideation_agent --project ./output/my-project
```

The model runs on Ollama by default: have `ollama serve` running and the model pulled (`ollama pull llama3.1`).
Set `IDEATION_MODEL` or pass `--model` to use another model, and `OLLAMA_HOST` or `--host` for a non-default server.
`--num-ctx` (or `IDEATION_NUM_CTX`) sets the context window in tokens; the default on Ollama is 16,384.

### Use Groq instead of Ollama

```bash
export GROQ_API_KEY=...        # from https://console.groq.com/keys
./.venv/bin/python -m ideation_agent --project ./output/my-project --provider groq
```

- **Your answers and earlier documents are sent to Groq.** On Ollama they stay on your machine.
- The default model is `openai/gpt-oss-120b`. Another one must support
  [structured outputs](https://console.groq.com/docs/structured-outputs). `IDEATION_MODEL` applies to every provider,
  so unset it if it names an Ollama model.
- `IDEATION_PROVIDER=groq` makes Groq the default. A project can change provider between runs.
- Check your account's [limits](https://console.groq.com/settings/limits). Late stages send prompts of 6,000 tokens or
  more, and a full run takes over 100 calls, so a plan limited to 8,000 tokens a minute or 100 requests a day is not
  enough for one. Short waits are handled; a request over the limit is reported.

Services are defined in `core/providers.py`. One with an OpenAI-compatible API needs only a new entry there.


- `--log-file run.log` records each model call's duration and any failure, without your text.
- Type your message at the `You ›` prompt. Type `/quit` to stop. Progress is kept.
- Re-running with the same `--project` resumes at the stage and question where you stopped.
- Output follows the target sequence. Intermediate artifact files are generated as their specs are merged.
- Progress: `<project>/.state/<artifact>.json`, saved after every turn.

## Commands

Type these at the `You ›` prompt. None of them calls the model, except that skipping the last question leads on
to drafting.

| Command | What it does |
|---|---|
| `/status` | Lists the stages (✓ approved, ▸ current) and this stage's questions with their answers. |
| `/skip` | Records the current question as unknown and asks the next. At the opening prompt, skips the description and asks each question in turn. |
| `/back` | Undoes your last reply (or skip) and shows that step again. Repeatable, up to 30 steps per stage. Kept across restarts in `.state/<artifact>.history.json`. |
| `/redo <stage>` | Reopens an approved stage at its approval step, with its answers and draft. Takes a name, title or number: `/redo problem-statement`, `/redo 1`. The file is replaced only after you approve and reply `overwrite`. Then the pipeline returns to the stage you were on. Approved later stages are not changed; you are told which ones used the old version. |
| `/help` | Lists the commands. |
| `/quit` | Stops. Progress is kept. |

## Layout

```
ideation_agent/
  __main__.py     entry point: options, wiring, session loop
  pipeline.py     runs the stages in order; session commands
  background.py   what a stage is told about earlier ones
  status.py       the text of /status
  ui.py           terminal output
  core/           shared engine, used by every artifact
  artifacts/      one folder per artifact, each with a SPEC; STAGES sets the order
  tools/          web search and page reading for Market Research
tests/
docs/
```

Design and rules:

- [High-Level Design](docs/HLD.md): parts, flows and decisions
- [Low-Level Design](docs/LLD.md): modules, state file, conversation graph and validation rules
- [Coding Standards](docs/CODING_STANDARDS.md): what CI and reviewers check

**Adding an artifact:** create `artifacts/<name>/spec.py` with questions, prompts, a draft model and renderers,
expose `SPEC`, and append it to `STAGES` in `artifacts/__init__.py`. No engine code changes are needed.

## How the pipeline runs

1. On start, the pipeline finds the first stage whose state is not `done`. Completed stages are skipped.
2. A stage is `done` only after the user approves and its file is written.
3. When a stage completes during a turn, the next stage starts in the same turn and shows its first question.
4. Each stage gets earlier approved artifacts as read-only background, in two forms:
   - the **full text** of the files, for the draft and for pre-filling (whose quotes are checked against it);
   - a **digest**, for the calls that only interpret a reply (description, answers, changes, web research): each
     earlier stage's questions and the user's confirmed answers, built from saved state in code. It holds no
     model-written text, and unknown answers are left out.

   Market Research does not treat either as a source of market facts.
5. Nothing is chained from a draft. Approval is never assumed.

## Workflow (per artifact)

```
initialize -> (wait: description) -> extract -> prefill from earlier artifacts
  offered answers? -> (wait) confirm: ok / ask me / change -> update -> check
  none offered     -> check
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
- **Grounding** (`core/grounding.py`): an answer the model reads out of your description, a correction it
  picks out of a reply, and a pre-filled answer (against its quote) are kept only if they add nothing you did not
  say. Every number must appear in your text, and at least 80% of the content words the answer adds beyond the
  question's own wording must too (compared by stem). An answer made only of the question's words, such as
  "High" for "high, medium or low?", is dropped. A dropped answer is not lost: its question is asked.
- **Non-answers:** an extracted "Unknown", "N/A", "TBD" or similar is not stored as an answer, so the question
  is still asked.
- **Overwrite:** an existing artifact file is replaced only after the user replies `overwrite`.
- **Approval:** `generate_artifact` refuses to run unless the user approved.
- **Pre-filled answers:** after the description, pending questions may be answered from earlier approved
  artifacts. Each answer must come with a quote that occurs in those artifacts (case, spacing and Markdown marks
  ignored, at least 12 characters); others are dropped. Answers from the description are never replaced. The
  offered answers are shown together, each with its quote, and the user replies `ok` to keep them, `ask me` to
  answer those questions instead, or describes a change. Market Research does not pre-fill, because its facts
  must come from the user or a sourced web finding (`prefill_from_background=False` in its spec).

### Model errors and progress

- Each model call is tried up to three times, waiting 1s and then 2s between tries. A model that is not
  pulled is reported at once, without retries.
- A draft without its core content, such as a risk assessment with no risks, counts as a failed turn.
- If every try fails, the turn is undone: the saved state is not changed, the agent shows a `Model error:`
  notice with the cause (service not reachable, model missing, key refused, rate limit reached, no usable reply, or an incomplete draft), and you can send the same
  message again.
- While the model works, the terminal shows a spinner with the step and the elapsed time, for example
  `⠹ Drafting the Problem Statement… 12s`. It is drawn only on a terminal, not in a pipe or a log.
- Ctrl-C during a model call exits cleanly. The interrupted turn is not recorded.

### Market Research guard

The renderer applies the rules, not the model:

- Market size, trends and sources come from the user's answers, or from a web finding that has a source URL. Otherwise they are `[TBD]`.
- A web finding without an `http`/`https` URL is dropped.
- A competitor is stated as sourced only if the user's own words name it. Otherwise it is marked `[UNVERIFIED]`.
- A number in model-written text that the user did not supply is marked `[UNVERIFIED]`.
- The status quo comes from the user's answer, not from the model.
- Differentiation hypotheses are stated only when the user described a differentiation. A reply such as "Not yet known" or an unknown answer yields a `[TBD]` line instead.
- Replies that mean no answer ("not known", "not provided", "unknown", "n/a") are treated as unanswered for market size, trends, sources and the status quo.

### Design stages: stated or proposed

The seven ideation stages may not suggest a solution. The three design stages may propose what you left open, and
code labels each proposal by comparing it with your words in that stage:

- Tables have a **Basis** column: *Stated*, or *Proposed* if any cell in the row is not yours.
- Other lines you did not state end in `[PROPOSED]`. Missing information is `[TBD]`.
- The High-Level Design's component diagram is drawn in code from the component list. Its links are always labelled
  as proposed. A dependency on a part that is
  not described is listed as an open item.
- In the Low-Level Design, an operation whose allowed roles you did not state is always an open item.
- In the Coding Standards, a rule is shown as checked by a tool only if you named the tool. Otherwise it says code
  review.

The comparison is by words, not meaning. In testing, llama3.1 applied a 30-day limit given for reports to car parks
as well, and the row still counted as stated, so read the draft before approving. In the other direction, a fair rewording can be labelled as a proposal, and something you approved in an
earlier document counts as proposed until you state or confirm it in this one.

A project that finished the ideation stages before these existed continues at High-Level Design. To stop earlier,
type `/quit`; the documents already approved are complete.

## Prompt size and the context window

Measured on a full seven-stage run with llama3.1 (`qwen2.5:3b` playing the user), exact token counts from Ollama.
The largest prompt of each stage:

| Stage | Read a reply | Draft |
|---|---:|---:|
| Problem Statement | 1,128 | 892 |
| Market Research | 1,627 | 1,856 |
| Business Goals | 2,105 | 2,709 |
| Product Vision | 2,498 | 3,046 |
| Feasibility Study | 3,152 | 3,790 |
| Risk Assessment | 3,579 | 4,185 |
| Proof of Concept | 4,732 | 6,372 |

- Ollama's own default window is 2,048 or 4,096 tokens, depending on version and free memory. A longer prompt is
  cut from the start without an error, and the system prompt goes first. Every call therefore asks for
  `--num-ctx` tokens (default 16,384), and a prompt estimated not to fit, with 2,048 tokens left for the reply,
  is refused with an `--num-ctx` suggestion instead of being sent.
- The digest saves 400 to 650 tokens a call (12–21%) over the full text. Most of an approved artifact is the
  user's answers, which the digest keeps.

## Tools

Market Research is the only stage with tools. Before drafting, it runs a research step with two read-only tools
(`ideation_agent/tools/web.py`):

- `web_search` uses the Brave Search API. Set `BRAVE_API_KEY` to enable it. Without the key the research step
  is skipped, and the stage drafts from the user's answers only. (Given a search that cannot work, llama3.1
  retried it more than 50 times in one step.)
- `web_fetch` reads one `http`/`https` page as text, shortened to about 6,000 characters. Binary files, other
  addresses, and hosts on this machine or a private network are refused, on redirects too.

A research step may make at most 6 tool calls. At the limit the step stops and the draft is written without
research findings, so a model that keeps retrying a failing tool cannot hang the stage.

Each finding must come with its URL. The research step is slow on the local model: one call took about 140 seconds
in testing, and the result depends on the search key being set.

## Future improvements

- **Pre-fill stretches.** The quote check proves the words exist, not that they answer the question. In testing,
  llama3.1 sometimes turned a business goal into a PoC objective. The quote shown under each answer is there so
  the user can spot this; a stricter check (or a stronger model) could catch more.
- **Research step.** Test the Market Research research step with a real search key and the real model. Check how
  often the model calls the tools, and how long each call takes.
- **Feasibility Study.** It has its own "Risk Assessment" section that overlaps with the Risk Assessment stage.
  Decide which one owns the risks.

## Tests

```bash
./.venv/bin/python -m pytest -m "not integration"   # deterministic, no model needed
./.venv/bin/python -m pytest -m integration -s      # real Ollama model; several minutes
./.venv/bin/ruff check . && ./.venv/bin/ruff format --check . && ./.venv/bin/mypy
```

CI runs all of these except the integration tests on every pull request.
