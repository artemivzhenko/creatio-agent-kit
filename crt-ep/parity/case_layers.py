"""The layers of every schema in order. The current tree orders two that nothing orders by depth and name, and notes them as siblings: those are groups here.

What it does without a word (two own copies, a circle of packages, a base that is not there, a name that is not the identity) is listed in the card S78-T01 and tested in
`tests/domain/test_layers.py`; the workspaces here have none of it but for a base that is not there. All fixtures together are no workspace: many of their packages have one UId, and a graph of
packages is refused then."""

from __future__ import annotations

import json
import random
import shutil
import sys
import uuid
from functools import partial
from pathlib import Path

from run import TREES, Case
from workspaces import fixture_workspace

WS, TRAINING = Path("ws"), TREES["current"].parents[4] / "training-ground"
MANAGERS = ("EntitySchemaManager", "ClientUnitSchemaManager")


def made_up() -> None:
    """Forty graphs of up to seven packages without a circle, and in each of them six schemas with layers in some of the packages, in the folders of one workspace."""
    chance = random.Random(78)

    def write(path: Path, descriptor: dict) -> None:
        path.mkdir(parents=True)
        (path / "descriptor.json").write_text(json.dumps({"Descriptor": descriptor}), encoding="utf-8")

    def uid(*parts) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_DNS, "/".join(map(str, parts))))

    for graph in range(40):
        names = [f"Usr{graph:02}{letter}" for letter in chance.sample("ABCDEFG", chance.randint(2, 7))]  # the order of the needs is not that of the names
        for at, name in enumerate(names):
            needed = [other for other in names[:at] if chance.random() < 0.4]
            write(WS / "packages" / name, {"UId": uid(name), "Name": name, "DependsOn": [{"UId": uid(other), "Name": other} for other in needed]})
        for number in range(6):
            schema, manager = f"UsrSchema{graph:02}n{number}", chance.choice(MANAGERS)
            own, *layers = chance.sample(names, chance.randint(1, len(names)))
            has_own = chance.random() < 0.8
            for package in layers + [own] * has_own:
                replaces = {} if package == own else {"ExtendParent": True, "Parent": {"UId": uid(schema), "Name": schema}}
                write(WS / "packages" / package / "Schemas" / schema, {"UId": uid(schema) if package == own else uid(schema, package), "Name": schema, "ManagerName": manager, **replaces})


def groups_of(layers, loose) -> list[list[str]]:
    """Those that are tied to each other by what nothing orders, in the order of the first one."""
    found: list[list] = []
    for layer in layers:
        tied = [group for group in found if any(loose(layer, other) for other in group)]
        found = [group for group in found if group not in tied] + [[*(one for group in tied for one in group), layer]]
    return sorted(sorted(group) for group in found)


def told(said: dict[str, list]) -> bytes:
    print(f"{len(said)} schemas, {sum(len(own) + sum(map(len, groups)) > 1 for own, groups in said.values())} with several layers, {sum(len(group) > 1 for _, groups in said.values() for group in groups)} groups without an order", file=sys.stderr)
    return json.dumps(said, sort_keys=True).encode()


def current(make) -> bytes:
    make()
    from creatio_schemas.describe.merge import layers_in_order
    from creatio_schemas.files import read_text

    said = {}
    for path in sorted(WS.glob("packages/*/Schemas/*/descriptor.json")):
        descriptor = json.loads(read_text(path)[0].lstrip("\ufeff"))["Descriptor"]
        layers = layers_in_order(WS, path.parent.name, manager=descriptor["ManagerName"])
        siblings = {layer.package: layer.siblings for layer in layers}
        replacing = [layer.package for layer in layers if layer.replacing]
        groups = groups_of(replacing, lambda one, two: two in siblings[one])
        said[f"{path.parent.name} {descriptor['ManagerName']}"] = [[layer.package for layer in layers if not layer.replacing], sorted(groups, key=lambda group: min(map(replacing.index, group)))]
    return told(said)


def new(make) -> bytes:
    make()
    from crt_ep.domain.package.dependencies import reach
    from crt_ep.domain.schema.layers import in_order
    from crt_ep.interfaces import index

    with index.refreshed(WS) as (_, done, _):
        found = done.store.inventory()
    names, needs, said = {folder: package.name for folder, package in found.packages.items()}, reach(found.packages), {}
    for (manager, _), order in in_order((item.layer for item in found.items if item.layer), needs).items():
        first = (order.own or order.replacing[0])[0]
        said[f"{first.node.name} {manager}"] = [[names[layer.node.package] for layer in order.own], [sorted(names[layer.node.package] for layer in group) for group in order.replacing]]
    return told(said)


def layers_case(name: str, make) -> Case:
    return Case(f"layers of {name}", partial(current, make), partial(new, make), bridged=True)


CASES = [layers_case("forty made-up graphs", made_up)]
for folder in ("objects_UsrPkg", "pages_UsrPkg"):
    CASES.append(layers_case(f"the fixture {folder}", partial(fixture_workspace, WS, folder)))
if TRAINING.is_dir():
    CASES.append(layers_case("the training ground", lambda: shutil.copytree(TRAINING / "packages", WS / "packages")))
else:
    print("skipped the layers of the training ground: needs the training ground")
