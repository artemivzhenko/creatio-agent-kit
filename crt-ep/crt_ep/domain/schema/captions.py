"""The localizable strings of a schema, for each culture: captions, and images, which carry attributes beside their value."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field


@dataclass
class Culture:
    """`rest` is what the platform stores beside the strings: kept, never read."""
    name: str
    values: dict[str, str] = field(default_factory=dict)
    attributes: dict[str, dict[str, str]] = field(default_factory=dict)  # {key: {"Type": "Image", ...}}, only for keys that have any
    rest: str = ""


@dataclass
class Captions:
    cultures: dict[str, Culture] = field(default_factory=dict)


def captions_in(cultures: Iterable[str]) -> Captions:
    """No text yet, in each of the cultures."""
    return Captions({name: Culture(name) for name in cultures})


# ---------- reading ----------

def caption_of(captions: Captions, key: str, culture: str = "en-US") -> str | None:
    return captions.cultures[culture].values.get(key) if culture in captions.cultures else None


def missing(captions: Captions, source: str = "en-US") -> dict[str, list[str]]:
    """The keys of `source` that each other culture lacks."""
    keys = captions.cultures[source].values if source in captions.cultures else {}
    return {name: [key for key in keys if key not in culture.values] for name, culture in captions.cultures.items() if name != source}


# ---------- changing ----------

def set_text(captions: Captions, key: str, text: str, cultures: Iterable[str] | None = None) -> None:
    """In the given cultures, or in every culture the schema has. Without any the text would be lost: a `ValueError`."""
    names = list(captions.cultures if cultures is None else cultures)
    if not names:
        raise ValueError(f"{key}: no culture to keep the text in; name one")
    for name in names:
        captions.cultures.setdefault(name, Culture(name)).values[key] = text


def remove(captions: Captions, wanted: Callable[[str], bool]) -> int:
    """How many strings went, over all cultures."""
    count = 0
    for culture in captions.cultures.values():
        for key in [key for key in culture.values if wanted(key)]:
            del culture.values[key]
            culture.attributes.pop(key, None)
            count += 1
    return count


def remove_prefix(captions: Captions, prefix: str) -> int:
    """`prefix` itself and every key under `prefix.`."""
    return remove(captions, lambda key: _is_under(key, prefix))


def rename_prefix(captions: Captions, old: str, new: str) -> int:
    count = 0
    for culture in captions.cultures.values():
        for key in [key for key in culture.values if _is_under(key, old)]:
            renamed = new + key[len(old):]
            culture.values[renamed] = culture.values.pop(key)
            if key in culture.attributes:
                culture.attributes[renamed] = culture.attributes.pop(key)
            count += 1
    return count


def _is_under(key: str, prefix: str) -> bool:
    return key == prefix or key.startswith(prefix + ".")
