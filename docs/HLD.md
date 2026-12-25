# High-Level Design

What the system is, its parts, and why it is built this way. [LLD.md](LLD.md) has the module-level detail.

## 1. Purpose and scope

The ideation agent interviews one user in a terminal and writes a project's ideation and design documents, one at a
time. Each document ("artifact") is written only after the user approves its draft.

**In scope:** a single-user command-line program, a fixed order of artifacts, a local or hosted model, files
on disk.

**Out of scope:** a server or web UI, several users on one project, editing artifacts after they are
written (other than `/redo`).

## 2. Quality goals

In order of priority. When two conflict, the higher one wins.

| # | Goal | How the design meets it |
|---|---|---|
| 1 | **No invented facts** in an artifact | Code, not the model, decides what is stored; answers must be grounded in the user's words; unsupported numbers are marked `[UNVERIFIED]`, and design the user did not state is marked `[PROPOSED]` |
| 2 | **No lost work** | State is saved after every turn, in one step; a failed turn is undone; an existing file is replaced only on `overwrite` |
| 3 | **Works with a small local model** | One narrow, structured question per model call; prompt size checked before sending; retries |
| 4 | **Easy to add an artifact** | An artifact is data (`ArtifactSpec`); the engine does not change |
| 5 | **Testable without a model** | The workflow depends on a protocol, which tests fake |

## 3. Context

```mermaid
flowchart LR
    user([User]) <-->|terminal| agent[Ideation agent]
    agent <-->|default| ollama[(Ollama, local)]
    agent <-->|--provider groq| groq[(Groq API)]
    agent -->|optional: search query| brave[Brave Search API]
    agent -->|optional: page URL| web[Public web pages]
    agent <-->|Markdown and JSON| disk[(Project folder)]
```

| External part | Needed? | If it fails |
|---|---|---|
| Ollama or Groq | One of them | Three tries, then the turn is undone and the user is told what to fix |
| Brave Search | No; needs `BRAVE_API_KEY` | Market Research is drafted from the user's answers only |
| Web pages | No | The tool returns the reason as text and the model carries on |

## 4. Containers and components

One Python process. Dependencies point downwards only; `tests/test_architecture.py` fails the build otherwise.

```mermaid
flowchart TD
    main["__main__<br/>options, wiring, session loop"] --> ui["ui<br/>terminal output"]
    main --> pipeline["pipeline<br/>stage order, session commands"]
    main --> adapter["core.agent<br/>Strands adapter"]
    pipeline --> views["background, status<br/>read-only views of saved state"]
    pipeline --> artifacts["artifacts/*<br/>one spec per document"]
    pipeline --> workflow["core.workflow<br/>one conversation: save, undo, reopen"]
    workflow --> nodes["core.nodes + core.graph<br/>the steps and their routing"]
    nodes --> port{{"core.analyst<br/>ArtifactAnalyst protocol"}}
    adapter -. implements .-> port
    adapter --> providers["core.providers<br/>Ollama, Groq"]
    artifacts --> foundation["core.spec, state, rendering"]
    artifacts --> tools["tools.web"]
    nodes --> foundation
```

This is ports and adapters: `core.analyst` is the port, `core.agent` the only adapter in production, and
`tests/fakes.py` the adapter in tests. `__main__` is the only module that joins the two sides.

## 5. Main flow

```mermaid
sequenceDiagram
    actor U as User
    participant P as Pipeline
    participant W as ArtifactWorkflow
    participant A as ArtifactAnalyst
    participant D as Disk
    U->>P: reply
    P->>W: submit(reply)
    W->>A: interpret, one narrow question
    A-->>W: structured result
    W->>W: validate, choose the next step in code
    W->>D: save state and undo history
    W-->>U: next question, or the draft
    U->>P: yes
    P->>W: submit("yes")
    W->>D: write artifact, save state as done
    P->>W: start the next stage in the same turn
    W-->>U: first question of the next stage
```

## 6. Data

Everything belongs to one project folder. There is no database.

| Path | Holds | Written |
|---|---|---|
| `ideation/<artifact>.md` | The approved document | On approval |
| `.state/<artifact>.json` | Answers, draft, where to resume | After every turn |
| `.state/<artifact>.history.json` | Up to 30 earlier states, for `/back` | After every turn |

The current stage is worked out from these files, so no separate pipeline state can disagree with them.

## 7. Cross-cutting concerns

- **Trust.** Model output is untrusted input. It cannot choose the next step, write a file, or approve a draft.
- **Security.** The model picks the URLs `web_fetch` reads, and a page can suggest one. Only public http(s) addresses
  are read, on redirects too. Known gap: a host that changes its DNS answer between the check and the connection.
- **Privacy.** On Ollama, the default, the model is local. On Groq, answers and earlier documents are sent to Groq, and
  the session says so when it starts. Otherwise only search queries and page URLs leave the machine, and only when a search key is
  set. The model writes those queries, so they can contain project details. State files are readable by their owner
  only.
- **Errors.** Expected failures are `IdeationError`s with a message for the user. Anything else is a bug and keeps its
  traceback.
- **Logging.** Off by default. `--log-file` records each model call's label, duration and error type, never its text.
- **Concurrency.** One session per project at a time. This is not enforced: with two, the last save wins.

## 8. Decisions

| Decision | Alternative | Why |
|---|---|---|
| Small in-house graph runner | LangGraph | Ruled out by the project's spec; the need is about 80 lines |
| Ollama by default, hosted model by choice | Hosted by default | Ideas stay on the machine unless the user decides otherwise; no key or cost to start |
| JSON files | SQLite | One user, small data, readable and easy to repair |
| Deprecated `Agent.structured_output` | `structured_output_model` on the call | The replacement gave no output with llama3.1 in testing |
| Design stages may propose, with labels | Record only what the user says | A design of the user's words alone is too thin to use; labels keep the author clear |
| Routing in code | Let the model choose | Small models route unreliably; rules can be tested |
