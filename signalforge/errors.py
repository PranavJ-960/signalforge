"""Explicit errors safe to disclose at the local HTTP boundary."""


class ResearchInputError(ValueError):
    """Expected validation/domain failure with a deliberately safe message."""


class StorageLimitError(Exception):
    """A configured local storage budget would be exceeded."""
