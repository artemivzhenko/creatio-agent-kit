"""What a process does that decides where it belongs. Found in the text of its `metadata.json` by the key and the value of an element as they are written, in a tree and in a diff; a name or a text that
says the same word is none."""

from __future__ import annotations

import re

SCRIPT, OPENS_PAGE = "script", "opens-page"


def _written(key: str, value: str) -> re.Pattern[str]:
    return re.compile(rf'(?:"{key}"\s*:|\.{key})\s*"{value}"', re.I)


_SCRIPT_TASK = _written("BL1", r"(?:[\w.]*\.)?ProcessSchemaScriptTask(?:,[^\"]*)?")  # the type of the element
# The user tasks that open a page: an edit page, a page of the process, one that is made when it is opened.
_PAGE_TASK = _written("J6", "(?:b0d3ad9f-7a27-46a3-9483-ed70c26872ae|ac2ef13c-30dd-4023-9c04-58f580743b48|b5936328-09b2-45fd-b763-48d37c265644)")


def traits_of(metadata: str) -> list[str]:
    return [trait for trait, pattern in ((SCRIPT, _SCRIPT_TASK), (OPENS_PAGE, _PAGE_TASK)) if pattern.search(metadata)]
