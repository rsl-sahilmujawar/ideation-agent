"""Web tools for Market Research: no key, refusals, parsing. Network calls are replaced by fakes."""

import json

import pytest

from ideation_agent.tools import web
from ideation_agent.tools.web import format_results, html_to_text, is_fetchable


def test_html_to_text_drops_scripts_and_styles():
    html = "<html><head><title>T</title><style>p{}</style></head><body><script>bad()</script><p>Market is 5 bn</p></body></html>"
    assert html_to_text(html) == "Market is 5 bn"


@pytest.mark.parametrize(
    "url, ok",
    [
        ("https://example.com/report", True),
        ("http://example.com", True),
        ("file:///etc/passwd", False),
        ("ftp://example.com/x", False),
        ("https://", False),
        ("example.com", False),
    ],
)
def test_only_full_web_addresses_are_fetchable(url, ok):
    assert is_fetchable(url) is ok


def test_search_results_are_formatted_as_title_description_url():
    payload = {
        "web": {
            "results": [
                {"title": "Parking  study", "description": "Students\nlose 30 min", "url": "https://example.com/a"},
                {"title": "No url", "description": "skipped"},
            ]
        }
    }
    assert format_results(payload) == "- Parking study | Students lose 30 min | https://example.com/a"


def test_search_says_not_configured_without_a_key(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    assert "not configured" in web.web_search("campus parking")


def test_search_calls_the_api_when_a_key_is_set(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "test-key")
    seen = {}

    def fake_get(url, headers):
        seen["url"], seen["headers"] = url, headers
        return json.dumps(
            {"web": {"results": [{"title": "A", "description": "B", "url": "https://x.test/a"}]}}
        ).encode(), "application/json"

    monkeypatch.setattr(web, "_get", fake_get)
    out = web.web_search("campus parking")
    assert "https://x.test/a" in out
    assert "q=campus+parking" in seen["url"]
    assert seen["headers"]["X-Subscription-Token"] == "test-key"


def test_fetch_refuses_non_web_addresses():
    assert web.web_fetch("file:///etc/passwd").startswith("Refused")


def test_fetch_returns_text_with_its_source(monkeypatch):
    monkeypatch.setattr(
        web,
        "_get",
        lambda url, headers: (
            b"<html><body><p>Students park 4 times a week.</p></body></html>",
            "text/html; charset=utf-8",
        ),
    )
    out = web.web_fetch("https://example.com/report")
    assert out.startswith("Source: https://example.com/report")
    assert "Students park 4 times a week." in out


def test_fetch_refuses_binary_content(monkeypatch):
    monkeypatch.setattr(web, "_get", lambda url, headers: (b"%PDF-1.4", "application/pdf"))
    assert web.web_fetch("https://example.com/report.pdf").startswith("Refused: the page is not text")


def test_fetch_text_is_shortened(monkeypatch):
    monkeypatch.setattr(web, "_get", lambda url, headers: (b"x" * 50_000, "text/plain"))
    assert len(web.web_fetch("https://example.com/big.txt")) < web.MAX_TEXT_CHARS + 200


# ---------------------------------------------------------------- addresses the model may not reach


def _resolves_to(monkeypatch, address):
    monkeypatch.setattr(web.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (address, 443))])


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "0.0.0.0", "::1", "fe80::1%en0", "::ffff:127.0.0.1"],
)
def test_addresses_off_the_public_internet_are_refused(monkeypatch, address):
    _resolves_to(monkeypatch, address)
    with pytest.raises(web.BlockedAddressError):
        web.ensure_public("https://innocent.example/x")


def test_a_public_address_is_allowed(monkeypatch):
    _resolves_to(monkeypatch, "93.184.216.34")
    web.ensure_public("https://example.com/x")


def test_fetch_reports_a_blocked_address_without_connecting():
    assert "not a public address" in web.web_fetch("http://127.0.0.1:11434/api/tags")


def test_a_redirect_to_a_private_address_is_refused():
    request = web.urllib.request.Request("https://example.com/x")
    with pytest.raises(web.BlockedAddressError):
        web._PublicRedirects().redirect_request(request, None, 302, "Found", {}, "http://127.0.0.1/admin")


def test_search_reports_a_reply_that_is_not_json(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "test-key")
    monkeypatch.setattr(web, "_get", lambda url, headers: (b"<html>busy</html>", "text/html"))
    assert web.web_search("parking").startswith("Web search failed")
