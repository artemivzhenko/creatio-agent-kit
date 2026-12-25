"""Checks for the import reader and the cycles:  python tests/test_import_graph.py  (crt-ep on PYTHONPATH)"""

import tempfile
from pathlib import Path

from crt_ep.gates import import_graph as graph


def read(files):
    """(modules, edges as pairs) of a planted package `pkg`."""
    with tempfile.TemporaryDirectory() as temp:
        for name, text in {"__init__.py": "", **files}.items():
            path = Path(temp) / "pkg" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        modules, broken = graph.read_package(Path(temp) / "pkg")
    assert not broken, broken
    edges = graph.edges_of(modules, [use for module in modules.values() for use in graph.uses_of(module)])
    return modules, edges


def pairs(files):
    return {(edge.source.removeprefix("pkg."), edge.target.removeprefix("pkg.")) for edge in read(files)[1]}


def groups(files, package=None):
    modules, edges = read(files)
    found = graph.components(graph.folder_graph(package, modules, edges) if package else graph.module_graph(modules, edges))
    return [[name.removeprefix("pkg.") for name in group] for group in found]


def test_every_form_of_an_import_is_an_edge():
    target = {"b/__init__.py": "", "b/x.py": "Y = 1\n"}
    forms = ["import pkg.b.x", "import pkg.b.x as x", "from pkg.b.x import Y", "from pkg.b import x", "from .b import x", "from .b.x import Y",
             "from .b.x import *", "def f():\n    from .b import x", "class C:\n    import pkg.b.x",
             "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from .b.x import Y", "try:\n    import pkg.b.x\nexcept ImportError:\n    pass",
             "import importlib\nimportlib.import_module('pkg.b.x')", "from importlib import import_module as load\nload('.b.x', 'pkg')",
             "import importlib\nimportlib.import_module('.b.x', package=__package__)", "__import__('pkg.b.x')",
             "__import__('pkg.b', fromlist=['x'])", "__import__('b.x', globals(), None, ['Y'], 1)"]
    for form in forms:
        assert pairs({**target, "a.py": form + "\n"}) == {("a", "b.x"), ("a", "b")}, form


def test_a_relative_import_climbs_from_the_folder_also_in_an_init():
    files = {"b/__init__.py": "from . import x\nfrom .. import a\n", "b/x.py": "from ..a import Y\n", "a.py": "Y = 1\n"}
    assert pairs(files) == {("b", "b.x"), ("b", "a"), ("b.x", "a")}


def test_a_name_of_the_init_is_an_edge_to_the_init_and_a_submodule_is_not():
    files = {"b/__init__.py": "from .x import Y\n", "b/x.py": "Y = 1\n", "b/z.py": "from . import Y\n", "b/w.py": "from . import x\n"}
    assert pairs(files) == {("b", "b.x"), ("b.z", "b"), ("b.w", "b.x")}


def test_a_module_reached_as_an_attribute_is_an_edge_and_a_local_name_is_taken_for_the_import():
    files = {"b/__init__.py": "", "b/x.py": "", "b/y.py": "", "a.py": "import pkg.b.x\n\ndef f():\n    return pkg.b.y.g()\n"}
    assert ("a", "b.y") in pairs(files)
    files["a.py"] = "from pkg import b\n\ndef f(b):\n    return b.y\n"
    assert ("a", "b.y") in pairs(files)
    files["a.py"] = "def f():\n    from pkg import b\n\ndef g(b):\n    return b.y\n"
    assert ("a", "b.y") not in pairs(files)  # the import of another function


def test_a_computed_import_is_reported_as_one():
    modules, _ = read({"a.py": "import importlib\n\ndef f(name):\n    importlib.import_module(name)\n    return __import__('x.' + name)\n"})
    assert [(use.how, use.line) for use in graph.uses_of(modules["pkg.a"]) if use.how == "computed"] == [("computed", 4), ("computed", 5)]


def test_a_reexported_name_is_followed_to_its_definition():
    modules, _ = read({"b.py": "from .c import Y as Z\n", "c.py": "from .d import Y\n", "d.py": "Y = 1\n", "a.py": ""})
    names = {name: graph.imported_names(module) for name, module in modules.items()}
    assert graph.origins("pkg.b.Z", modules, names) == {("pkg.d", ("Y",))}
    ring, _ = read({"b.py": "from .c import Y\n", "c.py": "from .b import Y\n"})
    assert graph.origins("pkg.b.Y", ring, {name: graph.imported_names(module) for name, module in ring.items()}) == set()


def test_a_module_cycle_through_a_function_is_found():
    assert groups({"a.py": "from . import b\n", "b.py": "def f():\n    from . import c\n", "c.py": "import pkg.a\n"}) == [["a", "b", "c"]]
    assert groups({"a.py": "from . import b, c\n", "b.py": "def f():\n    from . import c\n", "c.py": ""}) == []


def test_a_module_cycle_through_the_init_python_runs_on_the_way_is_found():
    files = {"b/__init__.py": "from . import x\n", "b/x.py": "from .. import a\n", "b/y.py": "", "a.py": "from .b.y import Z\n"}
    assert groups(files) == [["a", "b", "b.x"]]


def test_a_folder_cycle_without_a_module_cycle_is_found_at_any_depth():
    two = {"a/__init__.py": "", "a/x.py": "from ..b import y\n", "a/z.py": "", "b/__init__.py": "", "b/y.py": "", "b/w.py": "def f():\n    from ..a import z\n"}
    assert groups(two) == [] and groups(two, "pkg") == [["a", "b"]]
    deep = {f"k/{name}": text for name, text in two.items()} | {"k/__init__.py": ""}
    assert groups(deep, "pkg") == [] and groups(deep, "pkg.k") == [["k.a", "k.b"]]


def test_the_init_of_a_folder_is_a_unit_of_its_own():
    files = {"i/__init__.py": "from .one.a import X\n", "i/one/__init__.py": "", "i/one/a.py": "X = 1\n", "i/one/b.py": "from .. import X\n"}
    assert groups(files) == [] and groups(files, "pkg.i") == [["i.__init__", "i.one"]]


def test_modules_above_and_below_a_folder_are_no_cycle():
    files = {"i/__init__.py": "", "i/top.py": "from .build import x\n", "i/ports.py": "", "i/build/__init__.py": "", "i/build/x.py": "from .. import ports\n"}
    assert groups(files, "pkg.i") == []


def test_the_shortest_cycle_is_shown_with_its_lines():
    modules, edges = read({"a.py": "\nfrom . import b\n", "b.py": "from . import c, a\n", "c.py": "from . import a\n"})
    of_modules = graph.module_graph(modules, edges)
    way = graph.shortest_cycle(of_modules, graph.components(of_modules)[0])
    assert [(edge.source, edge.target, edge.line) for edge in way] == [("pkg.a", "pkg.b", 2), ("pkg.b", "pkg.a", 1)]
    assert graph.mutual_pairs(of_modules) == [("pkg.a", "pkg.b")]


def test_a_call_import_keeps_its_literal_name_when_another_argument_is_computed():
    cases = {"__import__('pkg.b', fromlist=123)": {"import pkg.b", "computed "}, "__import__('pkg.b', None, None, names)": {"import pkg.b", "computed "},
             "__import__('pkg.b', None, None, ['x', name])": {"from pkg.b.x", "computed "}, "__import__('pkg.b', *rest)": {"import pkg.b", "computed "},
             "__import__('pkg.b', **options)": {"import pkg.b", "computed "}, "__import__('b', level=n)": {"computed "}, "__import__('pkg.b')": {"import pkg.b"},
             "importlib.import_module('pkg.b', name)": {"import pkg.b"}, "importlib.import_module('.b', name)": {"computed "}, "importlib.import_module(name)": {"computed "}}
    for call, expected in cases.items():
        modules, _ = read({"b/__init__.py": "", "b/x.py": "", "a.py": f"import importlib\n\ndef f(names, name, n, rest, options):\n    {call}\n"})
        assert {f"{use.how} {use.target}" for use in graph.uses_of(modules["pkg.a"]) if use.line == 4 and use.how != "attribute"} == expected, call


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
