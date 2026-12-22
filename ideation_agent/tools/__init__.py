"""Tools an artifact agent may call. Read-only and limited to the web. See tools/web.py."""

from .web import web_fetch, web_search

__all__ = ["web_fetch", "web_search"]
