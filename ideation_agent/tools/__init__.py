"""Tools an artifact agent may call. Read-only and limited to the web. See tools/web.py."""

from .web import search_configured, web_fetch, web_search

__all__ = ["search_configured", "web_fetch", "web_search"]
