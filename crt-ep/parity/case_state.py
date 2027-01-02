"""An object over its copies, by two readers that share no line: the state of `crt_ep`, and the lines applied one after the other by the current tree. Every own object whose parent is `BaseEntity`, over the
tree of that one, which both sides get. Left out is what a state leaves out."""

from __future__ import annotations

import json
import shutil
from functools import partial
from pathlib import Path

from run import TREES, Case
from workspaces import fixture_workspace

WS, TRAINING = Path("ws"), TREES["current"].parents[4] / "training-ground"
STOCK, BASE = TREES["current"] / "creatio_schemas/entity/assets/BaseEntity.metadata.json", "1bab9dcf-17d5-49f8-9536-8e0064f1dce0"
LEFT_OUT = {"A3", "A4", "A5", "B6", "UId", "B7", "B8", "D8", "ManagerName"}
OF_THE_COPY = {".EG1.A2", ".EG1.BK8"}  # the name and the parent of its event process


def objects() -> dict[str, list[tuple[bool, str]]]:
    """{name: (does it replace, its text) of each copy} of those with one package above the other, by the number of packages each needs: in these workspaces that is an order."""
    found, descriptors = {}, {path: json.loads(path.read_text(encoding="utf-8-sig"))["Descriptor"] for path in WS.glob("packages/*/Schemas/*/descriptor.json")}
    for path, said in descriptors.items():
        if said.get("ManagerName") == "EntitySchemaManager" and not said.get("ExtendParent") and str((said.get("Parent") or {}).get("UId")).lower() == BASE:
            above = [other for other, one in descriptors.items() if one.get("ExtendParent") and one["Parent"]["UId"].lower() == said["UId"].lower()]
            if len(above) < 2:
                found[said["Name"]] = [(file is not path, file.with_name("metadata.json").read_text(encoding="utf-8-sig")) for file in (path, *above)]
    return found


def flat(said: object, at: str = "") -> dict[str, str]:
    """A plain tree as {path: value}: a thing by its UId, a list of things by their order as well."""
    if isinstance(said, dict):
        return {path: value for key, one in said.items() if key not in LEFT_OUT and f"{at}.{key}" not in OF_THE_COPY and not (one is False and (key in ("E16", "D1") or key.startswith("FA"))) for path, value in flat(one, f"{at}.{key}").items()}
    if isinstance(said, list) and said and all(isinstance(one, dict) and "UId" in one for one in said):
        found = {f"{at}.order": json.dumps([one["UId"].lower() for one in said])}
        for one in said:
            found |= flat(one, f"{at}.{one['UId'].lower()}")
        return found
    return {at: json.dumps(said, sort_keys=True, ensure_ascii=False)}


def told(said: dict[str, dict]) -> bytes:
    print(f"{len(said)} objects, {sum(map(len, said.values()))} values")
    return json.dumps(said, sort_keys=True).encode()


def current(make) -> bytes:
    make()
    from creatio_schemas.describe.merge import platform_drops
    from creatio_schemas.diff import SchemaDiff, apply_op

    said = {}
    for name, copies in objects().items():
        tree = json.loads(STOCK.read_text(encoding="utf-8-sig"))["MetaData"]["Schema"]
        for number, (replaces, text) in enumerate(copies):
            for operation, path, _, value in SchemaDiff(text).lines:
                if number < len(copies) - 1 and platform_drops(operation, path):
                    continue
                try:
                    apply_op(tree, operation, path, value)
                except KeyError:
                    pass
        said[name] = flat(tree)
    return told(said)


def new(make) -> bytes:
    make()
    from crt_ep.domain.object.state import read, state_of
    from crt_ep.domain.schema.state import Key

    def plain(tree, at=""):
        if not isinstance(tree, dict):
            return {at: tree} if isinstance(tree, str) else {}
        found = {f"{at}.order": json.dumps(tree[Key.ORDER])} if tree.get(Key.ORDER) else {at: "[]"} if Key.ORDER in tree else {}
        for key, one in tree.items():
            if isinstance(key, tuple | str) and key not in LEFT_OUT and f"{at}.{key}" not in OF_THE_COPY:
                found |= plain(one, f"{at}.{key[0] if isinstance(key, tuple) else key}")
        return found

    said = {}
    for name, copies in objects().items():
        read_ones = [read(name, {"metadata.json": text.encode()}, {}, {}, "", replaces) for replaces, text in ((False, STOCK.read_text(encoding="utf-8-sig")), *copies)]
        state = state_of(read_ones, [])
        assert not state.why, state.why
        said[name] = plain(state.says["object"])
    return told(said)


CASES = [Case(f"state of the objects in {name}", partial(current, make), partial(new, make)) for name, make in
         [(f"the fixture {folder}", partial(fixture_workspace, WS, folder)) for folder in ("objects_UsrPkg",)] + [("the training ground", lambda: shutil.copytree(TRAINING / "packages", WS / "packages"))] * TRAINING.is_dir()]
if not TRAINING.is_dir():
    print("skipped the state of the training ground: needs the training ground")
