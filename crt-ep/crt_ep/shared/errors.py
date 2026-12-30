"""Errors that cross a layer."""

from __future__ import annotations


class UnreadableFile(ValueError):
    """A file that cannot be read whole, be it text, JSON, a diff or XML. No model is made of it."""

    def __init__(self, path: object, reason: str):
        super().__init__(f"{path}: {reason}")
        self.path, self.reason = path, reason


class RefusedSave(ValueError):
    """Nothing was written."""

    def __init__(self, path: str, reason: str):
        super().__init__(f"{path}: {reason}; nothing was written")
        self.path, self.reason = path, reason


class QueryError(ValueError):
    """A question that cannot be answered as it is asked."""
