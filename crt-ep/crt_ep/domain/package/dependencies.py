"""Resolve local package dependencies by UId first, then by exact name."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from crt_ep.domain.schema.identity import Reference
from crt_ep.shared.graphs import Edge, reachable, witnesses

from .model import Package


@dataclass(frozen=True)
class Dependency:
    index: int
    resolution: str


@dataclass
class Dependencies:
    nodes: dict[str, Package]
    edges: list[tuple[str, str, Dependency]]
    entries: list[tuple[str, Dependency]]


def dependencies(packages: Iterable[Package]) -> Dependencies:
    """Keep every DependsOn position, including references outside the local graph. A package without a UId is a node under a key of its own, and only its name finds it."""
    nodes = {}
    by_name = {}
    for position, package in enumerate(packages):
        key = package.uid.lower() or f"no UId #{position}"
        if key in nodes:
            raise ValueError(f"Duplicate UId {key}: {nodes[key].name} and {package.name}")
        nodes[key] = package
        by_name.setdefault(package.name, []).append(key)

    result = Dependencies(nodes, [], [])
    for source, package in nodes.items():
        for index, reference in enumerate(package.depends_on):
            target = reference.uid.lower()
            if target in nodes and nodes[target].uid:
                resolution = "agreed" if nodes[target].name == reference.name else "stale-name"
            elif matches := reference.name and by_name.get(reference.name):
                if len(matches) > 1:
                    raise ValueError(f"Ambiguous name {reference.name}: {', '.join(matches)}")
                target = matches[0]
                resolution = "mismatch" if reference.uid else "no-uid"
            else:
                resolution = "outside"
            data = Dependency(index, resolution)
            result.entries.append((source, data))
            if resolution != "outside":
                result.edges.append((source, target, data))
    return result


def find_cycles(packages: Iterable[Package]) -> list[list[Edge]]:
    """Return one dependency path per cyclic group of packages."""
    graph = dependencies(packages)
    return witnesses(graph.nodes, graph.edges)


def direct(packages: Mapping[str, Package]) -> dict[str, tuple[set[str], list[Reference]]]:
    """{key: (the keys of those of these packages it names, what it names beside them)}."""
    graph = dependencies(packages.values())
    keys = dict(zip(graph.nodes, packages))
    found: dict[str, tuple[set[str], list[Reference]]] = {key: (set(), []) for key in packages}
    for source, target, _ in graph.edges:
        found[keys[source]][0].add(keys[target])
    named = {source: package.depends_on for source, package in graph.nodes.items()}
    for source, entry in graph.entries:
        if entry.resolution == "outside":
            found[keys[source]][1].append(named[source][entry.index])
    return found


def reach(packages: Mapping[str, Package]) -> dict[str, set[str]]:
    """{key: the keys of all it needs, directly or not}, those of these packages. One in a circle reaches itself."""
    graph = dependencies(packages.values())
    keys = dict(zip(graph.nodes, packages))
    return {keys[uid]: {keys[needed] for needed in reachable(graph.nodes, graph.edges, [uid])} for uid in graph.nodes}
