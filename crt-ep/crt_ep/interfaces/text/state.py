"""What a comparison found, for people: the word, what nothing allows, and why something is not known."""

from __future__ import annotations

from collections.abc import Iterator

from crt_ep.domain.schema.state import BY_DECISION, Difference, Key, Mark, Path, Said, Verdict

_EVENTS = {"FA7": "Inserting", "FA6": "Inserted", "FA15": "Validating", "FA12": "Saving", "FA11": "Saved", "FA16": "SaveError", "FA14": "Updating", "FA13": "Updated", "FA5": "Deleting", "FA4": "Deleted",
           "FA17": "DefColumnValuesSet", "FA10": "Loading", "FA9": "Loaded", "FA3": "ColumnValueChanging", "FA2": "ColumnValueChanged", "FA1": "ColumnBinaryValuePackageLoading"}


def told(name: str, verdict: Verdict, limit: int = 10) -> list[str]:
    """All of it is counted, `limit` of it is shown. What is allowed is shown when there is nothing else."""
    shown = list(_lines(verdict.differences if verdict.word == BY_DECISION else verdict.left)) + [f"not known: {reason}" for reason in verdict.reasons]
    return [f"{name}: {verdict.word}", *(f"  {line}" for line in shown[:limit]), *[f"  and {len(shown) - limit} more"] * (len(shown) > limit)]


def _lines(found: tuple[tuple[str, Difference], ...]) -> Iterator[str]:
    again: dict[str, list[str]] = {}
    for view, one in found:
        if one.path[:2] == ("object", "D20") and one.before is Mark.GONE and one.path[-1] in _EVENTS:
            again.setdefault(view, []).append(_EVENTS[one.path[-1]])
    for view, events in again.items():
        yield f"{_from(view)}raises {', '.join(sorted(events))} again, if its parent does: the own copy takes that away, and under another copy that does not count (MG-34)"
    for view, one in found:
        if not (one.path[:2] == ("object", "D20") and one.before is Mark.GONE and one.path[-1] in _EVENTS):
            yield f"{_from(view)}{_place(one.path)}: {_value(one.before)} -> {_value(one.after)}"


def _from(view: str) -> str:
    return f"seen from {view}: " if view else ""


def _place(path: Path) -> str:
    return ".".join(step[0] if isinstance(step, tuple) else step.value if isinstance(step, Key) else step for step in path) or "the schema"


def _value(said: Said) -> str:
    if isinstance(said, Mark):
        return said.value
    if isinstance(said, dict):
        return "there"
    text = ", ".join("those of its base" if one is None else str(one) for one in said) if isinstance(said, tuple) else said
    return text if len(text) <= 60 else text[:57] + "..."
