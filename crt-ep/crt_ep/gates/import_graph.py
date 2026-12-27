"""Who imports whom inside one Python package, and the cycles in it. The files are read, never run.

    python -m crt_ep.gates.import_graph <package folder>      the numbers of the graph and the folders that import each other

An import counts wherever it stands: at the top, inside a function, under `if TYPE_CHECKING`. Counted too are `importlib.import_module` and
`__import__` with a literal name, and a module reached as an attribute (`import pkg.a`, then `pkg.b.f()`). Importing `pkg.a.b` from
outside `pkg.a` also runs `pkg/a/__init__.py`, so that is an edge as well.

Names are read strictly: a local variable, a parameter or a loop variable with the name of an import is taken for the import, so give it another
name. An import inside a function or a class belongs to that function or class and to what stands in it.

What a reader of files cannot see: a module loaded from a path, code in a string (`exec`, `runpy`), a name fetched with `getattr` or a
module's `__getattr__`, a module or a class under a new name (`here = there`), an object handed over at run time (an argument, a result, a
callback). An import of a computed name is reported as one, without its target; so is an import function that is not called where it is named
(`load = importlib.import_module`). Not seen either: what is asked of the result of an import call (`__import__("uuid").uuid4()`; the import itself is), `__builtins__` outside
the pure layers, and the finders of the standard library (`importlib.util.find_spec`, `pkgutil.resolve_name`, `pydoc.locate`).
"""

from __future__ import annotations

import ast
import importlib.util
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
SCOPES = (*FUNCTIONS, ast.ClassDef)
IMPORT_CALLS = {"importlib.import_module", "importlib.__import__", "__import__", "builtins.__import__"}


@dataclass(frozen=True)
class Module:
    name: str  # absolute: `pkg.folder.module`; an `__init__.py` has the name of its folder
    package: str  # the folder it lies in; for an `__init__.py` the folder itself
    path: Path
    tree: ast.Module


@dataclass(frozen=True)
class Use:
    """One mention of something outside the module, as an absolute dotted name."""
    source: str
    target: str
    line: int
    how: str  # "import" (all of `target` is a module), "from" (its last part may be a name), "attribute", "computed" (no target)


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    line: int


Names = dict[str, set[str]]  # a local name -> what its imports stand for, as dotted names (two after a `try` / `except`)
Graph = dict[str, dict[str, Edge]]  # source -> target -> the first import that makes the edge


# ---------- reading ----------

def read_package(folder: Path) -> tuple[dict[str, Module], list[SyntaxError]]:
    """The modules of the folder by name, and the files that cannot be read as one."""
    modules, broken = {}, []
    for path in sorted(folder.rglob("*.py")):
        parts = (folder.name, *path.relative_to(folder).with_suffix("").parts)
        package = ".".join(parts[:-1])
        name = package if parts[-1] == "__init__" else ".".join(parts)
        if name in modules:  # `a.py` beside `a/__init__.py`: Python runs one of them, the other must not go unread
            broken.append(SyntaxError(f"a second file for the module {name}", (str(path), 1, None, None)))
            continue
        try:
            modules[name] = Module(name, package, path, ast.parse(path.read_bytes(), str(path)))
        except SyntaxError as error:
            broken.append(SyntaxError(error.msg, (str(path), error.lineno or 1, None, None)))  # a NUL byte is reported without a place
    return modules, broken


def nodes_with_names(module: Module) -> Iterator[tuple[ast.AST, Names, bool]]:
    """Every node with the imports in force there, and whether it is inside a function."""
    def walk(scope: ast.AST, outer: Names, inside: bool) -> Iterator[tuple[ast.AST, Names, bool]]:
        own = _imports_of(scope, module)
        names = outer | {name: targets | outer.get(name, set()) for name, targets in own.items()}
        for node in own_nodes(scope):
            yield node, names, inside
            if isinstance(node, SCOPES):
                yield from walk(node, names, inside or isinstance(node, FUNCTIONS))
    yield from walk(module.tree, {"__import__": {"__import__"}}, False)


def own_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a module, a class or a function; a class or function in it is one node, without what it holds."""
    for child in ast.iter_child_nodes(scope):
        yield child
        if not isinstance(child, SCOPES):
            yield from own_nodes(child)


def _imported(node: ast.Import | ast.ImportFrom, module: Module) -> Iterator[tuple[str, str, str]]:
    """(the dotted name imported, the local name it gets, the dotted name that local name stands for)."""
    if isinstance(node, ast.Import):
        for alias in node.names:
            first = alias.name.split(".")[0]
            yield alias.name, alias.asname or first, alias.name if alias.asname else first
        return
    base = _absolute("." * node.level + (node.module or ""), module.package)
    for alias in node.names:
        yield f"{base}.{alias.name}", alias.asname or alias.name, f"{base}.{alias.name}"


def _absolute(name: str, package: str) -> str:
    """A relative module name made absolute; one that climbs out of the package stays relative, and no module has that name."""
    try:
        return importlib.util.resolve_name(name, package)
    except ImportError:
        return name


def _imports_of(scope: ast.AST, module: Module) -> Names:
    names: Names = {}
    for node in own_nodes(scope):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for _, local, target in _imported(node, module):
                names.setdefault(local, set()).add(target)
    return names


def imported_names(module: Module) -> Names:
    """The names other modules can take from this one although it only imported them."""
    return _imports_of(module.tree, module)


def dotted_names(node: ast.AST, names: Names) -> set[str]:
    """`alias.x.y` as absolute dotted names; empty when it does not start at one of the names."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.insert(0, node.attr)
        node = node.value
    return {".".join([target, *parts]) for target in names.get(node.id, ())} if isinstance(node, ast.Name) else set()


def uses_of(module: Module) -> list[Use]:
    """Everything the module takes from elsewhere, the standard library included."""
    found, inner, called_here = [], set(), set()
    for node, names, _ in nodes_with_names(module):
        if isinstance(node, ast.Call):
            called_here.add(id(node.func))
        elif isinstance(node, (ast.Name, ast.Attribute)) and id(node) not in called_here and dotted_names(node, names) & IMPORT_CALLS:
            found.append(Use(module.name, "", node.lineno, "computed"))  # handed on: what it will import is said somewhere else
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            how = "import" if isinstance(node, ast.Import) else "from"
            found += [Use(module.name, target, node.lineno, how) for target, _, _ in _imported(node, module)]
        elif isinstance(node, ast.Attribute):
            inner.add(id(node.value))  # `a.b` inside `a.b.c` is no use of its own
            if id(node) not in inner:
                found += [Use(module.name, target, node.lineno, "attribute") for target in sorted(dotted_names(node, names))]
        elif isinstance(node, ast.Call) and (called := dotted_names(node.func, names) & IMPORT_CALLS):
            found += _call_uses(node, module, any(name.endswith("import_module") for name in called))
    return found


def _call_uses(call: ast.Call, module: Module, is_import_module: bool) -> list[Use]:
    """What `import_module(...)` or `__import__(...)` imports; a "computed" use for what is not a literal in it."""
    order = ("name", "package") if is_import_module else ("name", "globals", "locals", "fromlist", "level")
    given = dict(zip(order, call.args)) | {k.arg: k.value for k in call.keywords}
    here = {"__package__": module.package, "__name__": module.name}

    def text(node: ast.expr | None) -> str | None:
        if isinstance(node, ast.Name):
            return here.get(node.id)
        return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None

    computed = Use(module.name, "", call.lineno, "computed")
    name, level = text(given.get("name")), given.get("level", ast.Constant(0))
    package = text(given.get("package")) if is_import_module else module.package
    if name is None or not (isinstance(level, ast.Constant) and isinstance(level.value, int)) or name.startswith(".") and package is None:
        return [computed]
    base = _absolute("." * level.value + name, package or "")
    if is_import_module:
        return [Use(module.name, base, call.lineno, "import")]

    fromlist = given.get("fromlist", ast.Constant(None))
    if None in given or any(isinstance(argument, ast.Starred) for argument in call.args):  # `*args`, `**options`
        items = [None]
    elif isinstance(fromlist, (ast.List, ast.Tuple)):
        items = [text(item) for item in fromlist.elts]
    else:
        items = [] if isinstance(fromlist, ast.Constant) and fromlist.value is None else [None]
    found = [Use(module.name, f"{base}.{item}", call.lineno, "from") for item in items if item]
    return (found or [Use(module.name, base, call.lineno, "import")]) + [computed] * (None in items)


# ---------- resolving ----------

def split(dotted: str, modules: dict[str, Module]) -> tuple[str, tuple[str, ...]] | None:
    """(the module, the names inside it), or None for something outside the package."""
    parts = dotted.split(".")
    for end in range(len(parts), 0, -1):
        name = ".".join(parts[:end])
        if name in modules:
            return name, tuple(parts[end:])
    return None


def is_missing(use: Use, modules: dict[str, Module], root: str) -> bool:
    """An import of a module this package does not have."""
    if use.how == "attribute" or not (use.target.startswith(".") or use.target.split(".")[0] == root):
        return False
    found = split(use.target, modules)
    return found is None or len(found[1]) > (use.how == "from")


def origins(dotted: str, modules: dict[str, Module], names: dict[str, Names],
            seen: frozenset[str] = frozenset()) -> set[tuple[str, tuple[str, ...]]]:
    """Where a name is really defined, followed through every module that only imported it; `(dotted, ())` when that is outside the package."""
    if dotted in seen:
        return set()
    found = split(dotted, modules)
    if found is None:
        return {(dotted, ())}
    module, rest = found
    passed_on = names[module].get(rest[0], set()) if rest else set()
    if not passed_on:
        return {found}
    return {origin for target in passed_on for origin in origins(".".join([target, *rest[1:]]), modules, names, seen | {dotted})}


def edges_of(modules: dict[str, Module], uses: list[Use]) -> list[Edge]:
    """The edges that make cycles. A re-exported name adds none: the way through the `__init__` is there already."""
    edges = []
    for use in uses:
        found = split(use.target, modules)
        if found is None or found[0] == use.source:
            continue
        edges.append(Edge(use.source, found[0], use.line))
        if use.how != "attribute":
            edges += [Edge(use.source, parent, use.line) for parent in _parents_run(use.source, found[0], modules)]
    return edges


def _parents_run(source: str, target: str, modules: dict[str, Module]) -> list[str]:
    """The `__init__` files Python runs on the way to `target`; the root's and the source's own have run already."""
    parts = target.split(".")
    parents = [".".join(parts[:end]) for end in range(2, len(parts))]
    return [p for p in parents if p in modules and not f"{source}.".startswith(f"{p}.")]


# ---------- graphs ----------

def module_graph(modules: dict[str, Module], edges: list[Edge]) -> Graph:
    graph: Graph = {name: {} for name in modules}
    for edge in edges:
        graph[edge.source].setdefault(edge.target, edge)
    return graph


def folder_graph(package: str, modules: dict[str, Module], edges: list[Edge]) -> Graph:
    """The direct children of one package as units: a subfolder with all it holds, a module, the package's own `__init__`."""
    units = {name: unit for name in modules if (unit := _unit(name, package))}
    graph: Graph = {unit: {} for unit in units.values()}
    for edge in edges:
        source, target = units.get(edge.source), units.get(edge.target)
        if source and target and source != target:
            graph[source].setdefault(target, edge)
    return graph


def _unit(name: str, package: str) -> str | None:
    if name == package:
        return f"{package}.__init__"
    return f"{package}.{name[len(package) + 1:].split('.')[0]}" if name.startswith(f"{package}.") else None


def packages_of(modules: dict[str, Module]) -> list[str]:
    """Every folder on the way to a module, also one without an `__init__.py`."""
    parts = [module.package.split(".") for module in modules.values()]
    return sorted({".".join(p[:end]) for p in parts for end in range(1, len(p) + 1)})


def components(graph: Graph) -> list[list[str]]:
    """The groups of nodes that all reach each other, the largest first. No group = no cycle."""
    reached = {node: _reachable(graph, node) for node in graph}
    groups = {tuple(sorted(other for other in reached[node] if node in reached[other])) for node in graph if node in reached[node]}
    return sorted((list(group) for group in groups), key=lambda group: (-len(group), group))


def _reachable(graph: Graph, start: str) -> set[str]:
    seen, todo = set(), [start]
    while todo:
        new = set(graph[todo.pop()]) - seen
        seen |= new
        todo += new
    return seen


def shortest_cycle(graph: Graph, group: list[str]) -> list[Edge]:
    """The shortest way round inside a group from `components`."""
    return min((_way_back(graph, node) for node in group), key=len)


def _way_back(graph: Graph, start: str) -> list[Edge]:
    todo: list[tuple[str, list[Edge]]] = [(start, [])]
    seen = set()
    for node, way in todo:  # grows while it is read: breadth first
        for target in sorted(graph[node]):
            step = [*way, graph[node][target]]
            if target == start:
                return step
            if target not in seen:
                seen.add(target)
                todo.append((target, step))
    raise ValueError(f"{start} is in no cycle")


def mutual_pairs(graph: Graph) -> list[tuple[str, str]]:
    return sorted((a, b) for a in graph for b in graph[a] if a < b and a in graph[b])


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not Path(argv[0]).is_dir():
        print(__doc__)
        return 2
    folder = Path(argv[0]).resolve()
    modules, broken = read_package(folder)
    for error in broken:
        print(f"{error.filename}:{error.lineno}: {error.msg}")
    edges = edges_of(modules, [use for module in modules.values() for use in uses_of(module)])
    folders = folder_graph(folder.name, modules, edges)
    for title, graph in (("modules", module_graph(modules, edges)), ("folders", folders)):
        print(f"{title}: {len(graph)}, edges {sum(map(len, graph.values()))}, "
              f"cycle groups {[len(group) for group in components(graph)]}, pairs that import each other {len(mutual_pairs(graph))}")
    for a, b in mutual_pairs(folders):
        ways = [f"{edge.source}:{edge.line} imports {edge.target}" for edge in (folders[a][b], folders[b][a])]
        print(f"  {a} <-> {b}: " + "; ".join(ways))
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
