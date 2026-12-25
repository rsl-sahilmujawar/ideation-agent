"""Kinds of message a turn can produce.

A plain `str` is the agent speaking (a question, a draft). A `Notice` is the tool itself speaking. Both are
strings, so callers that only need the text can ignore the difference; the terminal uses it to style output.
"""


class Notice(str):
    """Text from the tool, not from the agent."""

    __slots__ = ()


class ErrorNotice(Notice):
    """A notice about something that failed."""

    __slots__ = ()
