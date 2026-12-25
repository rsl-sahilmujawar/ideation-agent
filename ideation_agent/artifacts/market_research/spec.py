"""Market Research artifact: the market, its users and the alternatives.

The agent has two web tools (web_search, web_fetch) in a research step before drafting. The renderer is
the no-fabrication guard. Whatever the model wrote, these rules hold:
- Market size, trends and sources come from the user's answers, or from a web finding that has a URL.
  Otherwise they render as [TBD]. A web finding without an http(s) URL is dropped.
- A competitor is stated as sourced only if the user's own input names it. Otherwise it gets [UNVERIFIED].
- A number in model-written text that the user did not supply gets [UNVERIFIED], unless it is in a web
  finding, which is shown with its URL.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ...core.rendering import TBD, UNVERIFIED, approved_document, checked_line, flat, user_answer, user_input
from ...core.spec import ArtifactSpec, QuestionSpec, State
from ...tools import search_configured, web_fetch, web_search

QUESTION_BANK: tuple[QuestionSpec, ...] = (
    QuestionSpec(
        "market-definition",
        "Which market or product category are you looking at, and how is it divided into segments or customer groups?",
    ),
    QuestionSpec("target-users", "Who are the target users or customers within those segments?"),
    QuestionSpec("user-jobs", "What jobs are those users trying to get done, and what outcomes do they want?"),
    QuestionSpec(
        "current-alternatives", "How do those users get the job done today, and what do they use or do instead?"
    ),
    QuestionSpec(
        "competitors",
        "Which companies or products compete directly with your idea, and which are indirect substitutes?",
    ),
    QuestionSpec("differentiation", "What do you believe would set your offering apart from these alternatives?"),
    QuestionSpec(
        "market-size",
        "What is known about the size of this market? Include figures only if you have a source for them.",
    ),
    QuestionSpec("trends", "What trends are affecting this market? Include evidence only if you have a source for it."),
    QuestionSpec(
        "sources",
        "What sources do you have for this research, such as reports, studies, data or interviews? List them.",
    ),
)

SYSTEM_PROMPT = """\
You are a market research analyst documenting a market, its users and its alternatives for a business idea.

You can search the web (web_search) and read pages (web_fetch) during research. You have no reliable memory of
current market statistics, company facts or trends, so never recall figures from memory.
Use the user's answers as facts. Use a web finding as a fact only when a page you read states it, and always keep
its source URL. Never invent a finding, a figure or a URL.

Ask one question at a time. Use information the user has already given; never ask again for an answer that is
already known. If the user does not know an answer, keep it as unknown rather than guessing.

Focus on the market, the users and the alternatives. Do not suggest solutions, technologies, architectures,
programming languages, frameworks, APIs or databases.

Background context, when given, is read-only. It describes the business problem. It is not a source of market
facts, so never cite it as evidence.
"""

REFINE_INSTRUCTIONS = (
    "Fill the draft fields:\n"
    "- definition: the market and its segments, in two to five sentences.\n"
    "- users_and_jobs: one line per user group, with the job each is trying to get done.\n"
    "- competitors: only the companies or products the answers name; category direct, indirect or do_nothing.\n"
    "- differentiation: hypotheses only, each phrased as a hypothesis.\n"
    "- web_findings: only findings from the web research block, each with its statement, its URL and its kind "
    "(market_size, trend, competitor or other). Copy the URL exactly. Do not add a finding that is not in that block.\n"
    "Rules: use the answers as facts. Do not state market size, trends, statistics or company facts that are not in "
    "the answers or in a web finding. Do not add a competitor to competitors that the answers do not name; a competitor "
    "found on the web goes in web_findings instead. Questions marked as unknown must not appear as content."
)

APPROVAL_QUESTION = "Does this market research accurately describe the market, the users and the alternatives?"


class Competitor(BaseModel):
    name: str = Field(description="Name of a company, product or substitute that the user mentioned.")
    category: Literal["direct", "indirect", "do_nothing"] = Field(
        description="direct: same job, same customers. indirect: a substitute that gets the job done another way. "
        "do_nothing: the user's current workaround or the status quo."
    )
    note: str = Field(default="", description="One short sentence on how it competes, using only the user's input.")


class WebFinding(BaseModel):
    statement: str = Field(description="One sentence that a web page states, in the page's meaning.")
    url: str = Field(description="The full http or https address the statement came from.")
    kind: Literal["market_size", "trend", "competitor", "other"] = "other"


class MarketDraft(BaseModel):
    definition: str = Field(default="", description="The market definition and its segments, from the answers only.")
    users_and_jobs: list[str] = Field(default_factory=list, description="One line per target user group and its job.")
    competitors: list[Competitor] = Field(
        default_factory=list,
        description="Competitors and alternatives named in the answers. Do not add any the user did not name.",
    )
    differentiation: list[str] = Field(
        default_factory=list, description="Hypotheses about what could set the offering apart."
    )
    web_findings: list[WebFinding] = Field(
        default_factory=list,
        description="Facts found by the web research step, each with its URL. Empty when there is no research.",
    )


# ---------------------------------------------------------------- rendering


def _model_line(text: str, said: str, sourced: bool = True) -> str:
    return checked_line(text, said) if sourced else f"{flat(text)} {UNVERIFIED}"


def _name_in_input(name: str, said: str) -> bool:
    return bool(flat(name)) and flat(name).lower() in said.lower()


def _definition(draft: State, said: str) -> str:
    text = flat(draft.get("definition"))
    return _model_line(text, said) if text else f"{TBD} No market definition was drafted."


def _users(draft: State, said: str) -> list[str]:
    lines = [_model_line(u, said) for u in draft.get("users_and_jobs") or [] if flat(u)]
    return [f"- {line}" for line in lines] or [f"- {TBD} No target users were described."]


def _competitors(state: State, draft: State, said: str) -> list[str]:
    lines = []
    for comp in draft.get("competitors") or []:
        if comp.get("category") == "do_nothing" or not flat(comp.get("name")):
            continue  # the status quo is rendered below, from the user's answer
        label = "direct" if comp.get("category") == "direct" else "indirect"
        sourced = _name_in_input(comp["name"], said)
        note = flat(comp.get("note"))
        body = f"**{flat(comp['name'])}** ({label})" + (f": {note}" if note else "")
        lines.append(f"- {_model_line(body, said, sourced)}")

    alternatives = user_answer(state, "current-alternatives")
    if alternatives:
        lines.append(f"- **Do nothing (status quo)**: {alternatives}")
    else:
        lines.append(f"- **Do nothing (status quo)**: {TBD} No current alternatives were described. {UNVERIFIED}")
    if not lines[:-1]:
        lines.insert(0, f"- {TBD} No direct or indirect competitors were named in the input. {UNVERIFIED}")
    return lines


def _hypotheses(state: State, draft: State, said: str) -> list[str]:
    """Hypotheses are drafted only from the user's own differentiation answer. Without one, nothing is stated."""
    if user_answer(state, "differentiation") is None:
        return [f"- {TBD} The user did not describe how the offering would differ. No hypotheses are stated."]
    lines = [f"- Hypothesis: {_model_line(h, said)}" for h in draft.get("differentiation") or [] if flat(h)]
    return lines or [f"- {TBD} No differentiation hypotheses were drafted."]


def _is_http_url(url: str) -> bool:
    return url.strip().lower().startswith(("http://", "https://")) and len(url.split()) == 1


def _web_findings(draft: State) -> list[str]:
    """Web findings are kept only with a real http(s) URL. Anything without one is dropped, not shown."""
    lines = []
    for finding in draft.get("web_findings") or []:
        statement, url = flat(finding.get("statement")), (finding.get("url") or "").strip()
        if statement and _is_http_url(url):
            lines.append(f"- {statement} ({finding.get('kind') or 'other'}) Source: {url}")
    return lines


def _provided(state: State, qid: str) -> str:
    answer = user_answer(state, qid)
    return f"{answer} (as provided by the user)" if answer else f"{TBD} Not provided by the user."


def render_body(state: State) -> str:
    """The sections without the title. Used for the approval preview and inside the artifact."""
    draft = state.get("draft")
    if not draft:
        raise ValueError("cannot render market-research.md: no draft yet")
    said = user_input(state)
    body = [
        "## Market Definition and Segments",
        "",
        _definition(draft, said),
        "",
        "## Target Users and Jobs-to-be-Done",
        "",
        *_users(draft, said),
        "",
        "## Competitors and Alternatives",
        "",
        "Competitors are marked [UNVERIFIED] unless the user's own input names them.",
        "",
        *_competitors(state, draft, said),
        "",
        "## Differentiation Hypotheses",
        "",
        *_hypotheses(state, draft, said),
        "",
        "## Market Size and Trends",
        "",
        f"- Market size: {_provided(state, 'market-size')}",
        f"- Trends: {_provided(state, 'trends')}",
        "",
        "## Web Findings",
        "",
        *(_web_findings(draft) or [f"- {TBD} No web findings with a source were recorded."]),
        "",
        "## Sources",
        "",
    ]
    sources = user_answer(state, "sources")
    body.append(f"- Provided by the user: {sources}" if sources else f"- {TBD} No sources were provided by the user.")
    for url in dict.fromkeys(
        f["url"].strip() for f in draft.get("web_findings") or [] if _is_http_url(f.get("url") or "")
    ):
        body.append(f"- Web: {url}")
    return "\n".join(body) + "\n"


def render_preview(state: State) -> str:
    return render_body(state).strip()


def render_artifact(state: State) -> str:
    return approved_document("Market Research", render_body(state))


SPEC = ArtifactSpec(
    name="market-research",
    title="Market Research",
    questions=QUESTION_BANK,
    system_prompt=SYSTEM_PROMPT,
    refine_instructions=REFINE_INSTRUCTIONS,
    draft_model=MarketDraft,
    first_prompt="Describe the market you want to research, and the product or idea it is for.",
    approval_question=APPROVAL_QUESTION,
    render_preview=render_preview,
    render_artifact=render_artifact,
    tools=(web_search, web_fetch),
    # Without a search key every search fails, and llama3.1 retries it without end. Skip research instead.
    research_ready=search_configured,
    # Market facts must come from the user or a sourced web finding, never from earlier artifacts.
    prefill_from_background=False,
)
