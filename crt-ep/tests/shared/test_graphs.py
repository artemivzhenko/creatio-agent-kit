from random import Random

from crt_ep.shared.graphs import Cycle, components, cyclic_components, reachable, topological, witnesses


def check_cycle(nodes, edges):
    paths = witnesses(nodes, edges)
    assert paths
    for path in paths:
        assert path and all(any(step is edge for edge in edges) for step in path)
        assert all(a[1] == b[0] for a, b in zip(path, path[1:] + path[:1]))
    try:
        topological(nodes, edges)
    except Cycle as error:
        assert isinstance(error, ValueError)
        assert error.witness == paths[0]
    else:
        assert False
    return paths


def test_separate_cycles():
    nodes = "XABCDEFGHIJ"
    edges = [(a, b, []) for a, b in ("XA", "AB", "AB", "BC", "CA", "DE", "ED", "FF", "GH", "HI", "CD")]
    groups = [set("ABC"), set("DE"), {"F"}]
    assert components(nodes, edges) == [{"X"}, *groups, {"G"}, {"H"}, {"I"}, {"J"}]
    assert cyclic_components(nodes, edges) == groups
    paths = check_cycle(nodes, edges)
    assert paths[0][0] is edges[1]
    assert [{edge[0] for edge in path} for path in paths] == groups
    assert reachable(nodes, edges, "A") == set("ABCDE")
    assert reachable(nodes, edges, "D", reverse=True) == set("XABCDE")
    assert reachable(nodes, edges, "GJ") == set("HI")
    assert reachable(nodes, edges, "HF", reverse=True) == set("GF")


def test_path_inside_component_before_cycle():
    edges = [(0, 1, None), (1, 2, None), (2, 1, None), (2, 0, None)]
    assert check_cycle(range(3), edges) == [edges[1:3]]


def test_stable_ready_order():
    column = ("column", "UsrOrder", "UsrAmount")
    nodes = [column, None, 1, "a"]
    edges = [(column, 1, {}), (column, 1, []), (None, 1, None)]
    assert topological(nodes, edges) == [1, column, None, "a"]
    assert topological(nodes, edges, key=lambda n: n == column) == [1, None, "a", column]
    assert topological([], []) == components([], []) == witnesses([], []) == []
    assert reachable([], [], []) == set()


def test_parallel_dependencies():
    edges = [("A", "B", 1), ("A", "B", 2), ("A", "C", 3)]
    assert topological("ABC", edges) == list("BCA")


def test_unknown_start():
    try:
        reachable(["A"], [], ["A", "missing"])
    except ValueError as error:
        assert "missing" in str(error)
    else:
        assert False


def test_missing_endpoint():
    for edge in [(0, 1, None), (1, 0, None)]:
        try:
            components([0], [edge])
        except ValueError:
            continue
        assert False


def test_planted_cycles():
    rng = Random(73)
    for size in range(3, 45):
        nodes = list(range(size))
        rng.shuffle(nodes)
        edges = [(i, i + 1, []) for i in range(size - 1)]
        edges.extend((i, j, {}) for i in range(size) for j in range(i + 2, size) if rng.random() < .12)
        rng.shuffle(edges)
        assert topological(nodes, edges) == list(reversed(range(size)))
        assert not cyclic_components(nodes, edges)
        low, high = sorted(rng.sample(nodes, 2))
        edges.append((high, low, object()))
        assert cyclic_components(nodes, edges) == [set(range(low, high + 1))]
        assert edges[-1] in check_cycle(nodes, edges)[0]


def test_deep_chain():
    nodes = range(100_000)
    edges = [(i, i + 1, None) for i in nodes[:-1]]
    assert reachable(nodes, edges, [0]) == set(nodes[1:])
    assert reachable(nodes, edges, [nodes[-1]], reverse=True) == set(nodes[:-1])
    assert topological(nodes, edges) == list(reversed(nodes))
    assert len(components(nodes, edges)) == len(nodes)
    assert cyclic_components(nodes, edges) == witnesses(nodes, edges) == []
    edges.append((nodes[-1], 0, None))
    assert witnesses(nodes, edges) == [edges]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
