"""Which keys the metadata of an object really has, and of which type: for the test that changes each of them once. Codes and types alone, no name and no value.

    python tests/domain/object_shapes.py <workspace> ...      adds what is new to object-shapes.json  (crt-ep on PYTHONPATH)

What lies in the event process (`EG1`) is not listed, but for the keys that say whose a thing is: it is the process schema, and it is compared as it stands.
"""

import json
import re
import sys
from pathlib import Path

from crt_ep.domain.schema.diff import parse_diff, tokens

FILE = Path(__file__).with_name("object-shapes.json")


def shapes(value, at=()):
    if isinstance(value, dict) and value:
        for key, one in value.items():
            yield from shapes(one, (*at, key))
    elif isinstance(value, list) and value and all(isinstance(one, dict) for one in value):
        for one in value:
            yield from shapes(one, (*at, "[]"))
    else:
        yield ".".join(at), "text" if value is None else {bool: "bool", int: "int", float: "float", str: "text", list: "list", dict: "dict"}[type(value)]


def of(text):
    if text.lstrip().startswith("{"):
        yield from shapes(json.loads(text)["MetaData"]["Schema"])
        return
    for operation, path, value in parse_diff(text):
        at = tuple("[]" if isinstance(token, tuple) else token for token in tokens(path))
        if operation == "-":  # nobody says what it was
            yield ".".join(at), ""
        elif value and operation != "~":
            said = json.loads(value)
            yield from shapes(said, (*at, "[]") if operation == "+" and isinstance(said, dict) and "UId" in said and at[-1] not in ("D36", "D35", "D20", "EG1") else at)


if __name__ == "__main__":
    known = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    for root in sys.argv[1:]:
        for descriptor in Path(root).glob("packages/*/Schemas/*/descriptor.json"):
            if '"EntitySchemaManager"' in descriptor.read_text(encoding="utf-8-sig", errors="replace") and (file := descriptor.with_name("metadata.json")).is_file():
                for path, kind in of(file.read_text(encoding="utf-8-sig")):
                    steps = path.split(".")
                    if (steps[0] != "EG1" or steps[-1] in ("A3", "A4", "A5", "B6")) and all(re.fullmatch(r"\[\]|[A-Z]+\d+|UId|ManagerName|Labels", step) for step in steps):
                        known[path] = known.get(path) or kind
    known = {path: kind or "text" for path, kind in known.items() if not path.endswith("[]") and not any(other.startswith(path + ".") for other in known)}
    FILE.write_text(json.dumps(dict(sorted(known.items())), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(known))
