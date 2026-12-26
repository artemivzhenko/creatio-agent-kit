"""Directed edges point from a node to its dependency. Input order breaks ties."""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Iterator
from heapq import heappop, heappush
from typing import Any

type Node = Hashable
type Edge = tuple[Node, Node, Any]
type Adjacency = dict[Node, list[Edge]]


class Cycle(ValueError):
    """A dependency order is impossible along this closed path."""

    def __init__(self, witness: list[Edge]):
        self.witness = witness
        super().__init__("Dependency cycle", witness)


def _index(nodes: Iterable[Node], edges: Iterable[Edge]) -> tuple[Adjacency, Adjacency]:
    outgoing = {node: [] for node in nodes}
    incoming = {node: [] for node in outgoing}
    for edge in edges:
        source, target, _ = edge
        if source not in outgoing or target not in outgoing:
            raise ValueError(f"Unknown endpoint in {source!r} -> {target!r}")
        outgoing[source].append(edge)
        incoming[target].append(edge)
    return outgoing, incoming


def reachable(nodes: Iterable[Node], edges: Iterable[Edge], starts: Iterable[Node], *, reverse: bool = False) -> set[Node]:
    """Follow one or more edges, backwards for dependents. A cycle can reach its start."""
    outgoing, incoming = _index(nodes, edges)
    adjacency = incoming if reverse else outgoing
    todo = list(starts)
    for start in todo:
        if start not in adjacency:
            raise ValueError(f"Unknown start {start!r}")
    seen = set()
    while todo:
        for edge in adjacency[todo.pop()]:
            target = edge[0 if reverse else 1]
            if target not in seen:
                seen.add(target)
                todo.append(target)
    return seen


def _finish_order(outgoing: Adjacency) -> list[Node]:
    """DFS postorder, keeping the unfinished edge iterators on the stack."""
    seen = set()
    order = []
    for root in outgoing:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(outgoing[root]))]
        while stack:
            node, remaining = stack[-1]
            for _, target, _ in remaining:
                if target not in seen:
                    seen.add(target)
                    stack.append((target, iter(outgoing[target])))
                    break
            else:
                order.append(node)
                stack.pop()
    return order


def _groups(outgoing: Adjacency, incoming: Adjacency) -> Iterator[tuple[Node, set[Node]]]:
    """Kosaraju's second pass collects one component per reverse search."""
    membership = {}
    for root in reversed(_finish_order(outgoing)):
        if root in membership:
            continue
        group = {root}
        membership[root] = group
        todo = [root]
        while todo:
            for source, _, _ in incoming[todo.pop()]:
                if source not in membership:
                    membership[source] = group
                    group.add(source)
                    todo.append(source)
    # Emit each group at its first input node, independent of DFS finish order.
    emitted = set()
    for node in outgoing:
        if node not in emitted:
            yield node, membership[node]
            emitted.update(membership[node])


def components(nodes: Iterable[Node], edges: Iterable[Edge]) -> list[set[Node]]:
    """Strongly connected components in linear time, including isolated nodes."""
    return [group for _, group in _groups(*_index(nodes, edges))]


def cyclic_components(nodes: Iterable[Node], edges: Iterable[Edge]) -> list[set[Node]]:
    """Components containing a cycle, including singletons with a self-loop."""
    return [group for _, group in _cyclic(*_index(nodes, edges))]


def _cyclic(outgoing: Adjacency, incoming: Adjacency) -> Iterator[tuple[Node, set[Node]]]:
    for node, group in _groups(outgoing, incoming):
        if len(group) > 1 or any(target == node for _, target, _ in outgoing[node]):
            yield node, group


def _witnesses(outgoing: Adjacency, incoming: Adjacency) -> Iterator[list[Edge]]:
    # Every node in a cyclic component has an internal successor. Follow the
    # first such edge until a node repeats, then discard the path leading in.
    for node, group in _cyclic(outgoing, incoming):
        positions = {}
        path = []
        while node not in positions:
            positions[node] = len(path)
            edge = next(edge for edge in outgoing[node] if edge[1] in group)
            path.append(edge)
            node = edge[1]
        yield path[positions[node]:]


def witnesses(nodes: Iterable[Node], edges: Iterable[Edge]) -> list[list[Edge]]:
    """One closed path of original edges per cyclic component, in component order."""
    return list(_witnesses(*_index(nodes, edges)))


def topological(nodes: Iterable[Node], edges: Iterable[Edge], key: Callable[[Node], Any] | None = None) -> list[Node]:
    """Dependencies first, choosing the least ready key and breaking ties by input order."""
    outgoing, incoming = _index(nodes, edges)
    priority = {node: (key(node) if key is not None else 0, i) for i, node in enumerate(outgoing)}
    pending = {node: len(links) for node, links in outgoing.items()}
    ready = []
    for node in outgoing:
        if not pending[node]:
            heappush(ready, (priority[node], node))
    order = []
    while ready:
        _, node = heappop(ready)
        order.append(node)
        for source, _, _ in incoming[node]:
            pending[source] -= 1
            if not pending[source]:
                heappush(ready, (priority[source], source))
    if len(order) != len(outgoing):
        raise Cycle(next(_witnesses(outgoing, incoming)))
    return order
