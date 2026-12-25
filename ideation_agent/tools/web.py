"""Web tools for the Market Research research step. Read-only.

- web_search uses the Brave Search API. It needs the BRAVE_API_KEY environment variable. Without it the tool
  returns a clear message and no search happens.
- web_fetch reads one http or https page and returns its text, truncated. Nothing else is fetched.
- The model picks the addresses, and a page it reads can suggest one, so addresses that resolve to this machine
  or a private network are refused, on redirects too.

Requests carry only the search query or the page URL. No user details are sent. The standard library is used
so the package needs no extra dependency.
"""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.client import HTTPMessage
from typing import IO, Any

from strands import tool

SEARCH_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
USER_AGENT = "ideation-agent/0.1 (research tool)"
TIMEOUT_SECONDS = 10
MAX_BYTES = 300_000
MAX_TEXT_CHARS = 6000
MAX_RESULTS = 5
_TEXT_TYPES = ("text/html", "text/plain")


class _TextExtractor(HTMLParser):
    _SKIP = frozenset({"script", "style", "noscript", "svg", "head"})

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip_depth and data.strip():
            self.parts.append(data.strip())


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    return " ".join(parser.parts)


def is_fetchable(url: str) -> bool:
    parts = urllib.parse.urlsplit(url.strip())
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def format_results(payload: dict[str, Any]) -> str:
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


class BlockedAddressError(OSError):
    """The address is not on the public internet."""


def ensure_public(url: str) -> None:
    """Raise BlockedAddressError unless `url` is http(s) and every address its host resolves to is public.

    The connection resolves the name again, so a host that changes its answer in between is not caught."""
    if not is_fetchable(url):
        raise BlockedAddressError("only http and https addresses can be read")
    parts = urllib.parse.urlsplit(url.strip())
    port = parts.port or (443 if parts.scheme == "https" else 80)
    for *_, address in socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(str(address[0]).partition("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise BlockedAddressError(f"{parts.hostname} is not a public address")


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> urllib.request.Request | None:
        ensure_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, headers: dict[str, str]) -> tuple[bytes, str]:
    ensure_public(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})  # noqa: S310  (checked above)
    with urllib.request.build_opener(_PublicRedirects).open(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read(MAX_BYTES), response.headers.get("Content-Type", "")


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
        return format_results(json.loads(body.decode("utf-8", "replace")))
    except (OSError, ValueError) as exc:  # network errors, or a reply that is not JSON
        return f"Web search failed: {exc}"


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
    except (OSError, ValueError) as exc:
        return f"Could not read the page: {exc}"
    if not any(t in content_type for t in _TEXT_TYPES):
        return f"Refused: the page is not text ({content_type or 'unknown type'})."
    text = html_to_text(body.decode("utf-8", "replace")) if "html" in content_type else body.decode("utf-8", "replace")
    return f"Source: {url.strip()}\n{text[:MAX_TEXT_CHARS]}"
