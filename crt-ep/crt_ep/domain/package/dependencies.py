"""Resolve local package dependencies by UId first, then by exact name."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from crt_ep.shared.graphs import Edge, witnesses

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
    """Keep every DependsOn position, including references outside the local graph."""
    by_uid = {}
    by_name = {}
    for package in packages:
        uid = package.uid.lower()
        if uid in by_uid:
            raise ValueError(f"Duplicate UId {uid}: {by_uid[uid].name} and {package.name}")
        by_uid[uid] = package
        by_name.setdefault(package.name, []).append(uid)

    result = Dependencies(by_uid, [], [])
    for source, package in by_uid.items():
        for index, reference in enumerate(package.depends_on):
            target = reference.uid.lower()
            if target in by_uid:
                resolution = "agreed" if by_uid[target].name == reference.name else "stale-name"
            elif matches := by_name.get(reference.name):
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
