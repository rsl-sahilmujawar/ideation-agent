"""Web tools for the Market Research research step. Read-only.

- web_search uses the Brave Search API. It needs the BRAVE_API_KEY environment variable. Without it the tool
  returns a clear message and no search happens.
- web_fetch reads one http or https page and returns its text, truncated. Nothing else is fetched.

Requests carry only the search query or the page URL. No user details are sent. The standard library is used
so the package needs no extra dependency.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from strands import tool

SEARCH_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
USER_AGENT = "ideation-agent/0.1 (research tool)"
TIMEOUT_SECONDS = 10
MAX_BYTES = 300_000
MAX_TEXT_CHARS = 6000
MAX_RESULTS = 5
_TEXT_TYPES = ("text/html", "text/plain")


class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip_depth += 1

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        if not self._skip_depth and data.strip():
            self.parts.append(data.strip())


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    return " ".join(parser.parts)


def is_fetchable(url: str) -> bool:
    parts = urllib.parse.urlsplit(url.strip())
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def format_results(payload: dict) -> str:
    results = (payload.get("web") or {}).get("results") or []
    if not results:
        return "No results."
    lines = []
    for item in results[:MAX_RESULTS]:
        title = " ".join(str(item.get("title", "")).split())
        description = " ".join(str(item.get("description", "")).split())
        url = str(item.get("url", "")).strip()
        if url:
            lines.append(f"- {title} | {description} | {url}")
    return "\n".join(lines) or "No results."


def _get(url: str, headers: dict[str, str]) -> tuple[bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        body = response.read(MAX_BYTES)
        return body, response.headers.get("Content-Type", "")


def search_configured() -> bool:
    """True when web_search can run: a Brave Search key is set."""
    return bool(os.environ.get("BRAVE_API_KEY", "").strip())


@tool
def web_search(query: str) -> str:
    """Search the web and return up to five results as lines of: title | description | URL.

    Args:
        query: The search terms, for example "campus parking market size".
    """
    key = os.environ.get("BRAVE_API_KEY", "").strip()
    if not key:
        return "Web search is not configured. Set BRAVE_API_KEY to enable it. Do not state facts from search."
    if not query.strip():
        return "No query given."
    url = f"{SEARCH_ENDPOINT}?{urllib.parse.urlencode({'q': query.strip(), 'count': MAX_RESULTS})}"
    try:
        body, _ = _get(url, {"Accept": "application/json", "X-Subscription-Token": key})
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return f"Web search failed: {exc}"
    return format_results(json.loads(body.decode("utf-8", "replace")))


@tool
def web_fetch(url: str) -> str:
    """Read one web page and return its text, shortened. Only http and https pages are read.

    Args:
        url: The full address of the page, starting with http:// or https://.
    """
    if not is_fetchable(url):
        return "Refused: only full http or https addresses can be read."
    try:
        body, content_type = _get(url.strip(), {"Accept": "text/html, text/plain"})
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return f"Could not read the page: {exc}"
    if not any(t in content_type for t in _TEXT_TYPES):
        return f"Refused: the page is not text ({content_type or 'unknown type'})."
    text = html_to_text(body.decode("utf-8", "replace")) if "html" in content_type else body.decode("utf-8", "replace")
    return f"Source: {url.strip()}\n{text[:MAX_TEXT_CHARS]}"
