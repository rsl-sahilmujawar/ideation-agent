"""Errors this package raises on purpose. Each message is written for the user."""


class IdeationError(Exception):
    """Base class: an expected failure the entry point reports without a traceback."""


class AnalystError(IdeationError):
    """A model call failed after every retry."""


class ProviderError(IdeationError):
    """The chosen model service is not set up."""


class StateError(IdeationError):
    """A saved progress file cannot be read."""
