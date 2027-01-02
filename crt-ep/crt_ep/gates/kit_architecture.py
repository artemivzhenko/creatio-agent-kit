"""The architecture check of `crt_ep`: the layers, the cycles and the shared state, against `kit-architecture.json`.

    python -m crt_ep.gates.kit_architecture      exit 1 on any error; warnings are printed and counted

Errors: a file Python cannot parse, or two files for one module; an import outside the layer table, of an unknown module, of anything that
is neither the standard library nor this package nor listed under `outside`, or of `*`; a package of `outside` taken through a folder that is not listed for it; the current tree imported outside the bridge, or a name the bridge itself only
imported; an import cycle between modules or between folders; an edit of `sys.path`; a use of `sys.modules`, which hands out a module without an
import; an import of a computed name, or an import function under another name, which no rule here can judge; a private name taken from
another folder; mutable module state nobody owns; a pure layer that reaches the outside; a replay (`replay.state`) that takes more than `replay.takes`, or what puts copies together (`replay.fold`) and the replay beside it that would know each other: who makes a result is not the one who proves it; a name of `doors` used anywhere but in its module; a file or a folder written, renamed or removed in the layer of `writers` by a module that is not listed; an exception without a card or without a use; an entry of `outside` without a use.
Warnings: a function too long, with too many parameters or branches (`if`, conditional expression, loop, `except`, `case`).

The layer of a module is that of its folder: the longest key of the table that fits. `domain.*` makes every folder in `domain` a layer of its
own. A layer may import itself and what its line lists, with all below it; of a folder it lies in itself, only the modules directly there and
never its neighbours. A name taken through a re-export is judged by the module that defines it as well. Every mention of `sys.path` is taken for an edit: whoever holds the list can change it.

A pure layer uses `pure.library` and no other part of the standard library: modules that only compute on what they are given. The builtins in
`OUTSIDE` are errors there wherever their value is used, and so is what `pure.forbidden` names: the clock, the identifiers and the hold on the
process of an allowed module, under whatever name they come in. Not seen: an object from outside handed in and asked to act
(`path.read_text()`, `given.now()`); a class given another name or a child (`D = datetime`, `class D(datetime)`, then `D.now()`); a name fetched
by its text (`getattr(datetime, "now")`, `globals()`) or from what Python puts into every module (`__loader__`); a module the standard library
itself passes on (`contextlib.os`, `typing.sys.path`, `json.codecs`).

Mutable module state is, at the level of a module or a class: a container created empty; anything that a function, or another module,
writes; a function under `functools.cache` or `lru_cache`. A filled table nobody writes is a constant. A local variable with the name of a
module level one is taken for it: give it another name. Not seen: a table changed through another name (a parameter, a local alias, `self` or
`cls`), `setattr`, `globals()`, `CACHE.__setitem__(...)`, a mutable default argument, `f = functools.cache(g)`, an object of a class that keeps state inside.
What the import rules cannot see is in `import_graph.py`; so what the bridge imported can leave it under a name it gives itself (`Workspace = _W`).
"""

from __future__ import annotations

import ast
import json
import sys
from collections.abc import Iterator
from pathlib import Path

from crt_ep.gates import import_graph as graph
from crt_ep.gates.import_graph import Edge, Module, Names, Use

PACKAGE = Path(__file__).resolve().parents[1]
CONFIG = PACKAGE.parent / "kit-architecture.json"

EMPTY_WITHOUT_ARGUMENTS = {"list", "dict", "set", "bytearray", "collections.deque", "collections.Counter", "collections.OrderedDict"}
ALWAYS_STATE = {"collections.defaultdict", "threading.local", "contextvars.ContextVar", "itertools.count", "weakref.WeakKeyDictionary",
                "weakref.WeakValueDictionary", "weakref.WeakSet"}
CACHES = {"functools.cache", "functools.lru_cache"}
WRITERS = {"add", "append", "appendleft", "clear", "difference_update", "discard", "extend", "extendleft", "insert", "intersection_update",
           "pop", "popitem", "popleft", "remove", "reverse", "setdefault", "sort", "symmetric_difference_update", "update"}
PAST_THE_IMPORTS = {"sys.path": "an edit of sys.path", "site.addsitedir": "an edit of sys.path",
                    "sys.modules": "sys.modules is a way round the imports: import the module"}
OUTSIDE = {"open", "input", "print", "breakpoint", "eval", "exec", "compile", "__builtins__"}
WRITES = ("os.replace", "os.rename", "os.renames", "os.remove", "os.unlink", "os.rmdir", "os.removedirs", "os.mkdir", "os.makedirs", "os.truncate", "os.link", "os.symlink", "shutil")
WRITING = {"write_bytes", "write_text", "unlink", "rmdir", "mkdir", "touch", "rename", "symlink_to", "hardlink_to"}  # of a path, whatever it is called
BRANCHES = (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.match_case)


def check(folder: Path, config: dict) -> tuple[list[str], list[str]]:
    """(errors, warnings) of one package folder, a line each."""
    modules, broken = graph.read_package(folder)
    errors = [f"{error.filename}:{error.lineno}: {error.msg}" for error in broken]
    if not modules:
        return [*errors, f"{folder}: no Python file"], []
    names = {name: graph.imported_names(module) for name, module in modules.items()}
    uses = [use for module in modules.values() for use in graph.uses_of(module)]
    root = folder.name

    excepted = {(f"{root}.{entry['from']}", f"{root}.{entry['to']}") for entry in config["exceptions"]}
    used = set()
    outside = {(package, f"{root}.{folder}") for package, folders in config["outside"].items() for folder in folders}
    imported = set()

    errors += _outside_the_table(modules, config["layers"])
    for use in uses:
        where = f"{modules[use.source].path}:{use.line}: "
        if graph.is_missing(use, modules, root):
            errors.append(f"{where}{use.target}: no such module in {root}")
            continue
        allowed = {(package, folder) for package, folder in outside if use.target.split(".")[0] == package and _is_under(use.source, folder)}
        imported |= allowed
        problems = [_foreign(use, root, config["bridge"], bool(allowed)), _past_the_imports(use, root, config["bridge"]), _star(use), _computed(use, modules, names), _out_of_the_bridge(use, modules, names, root, config["bridge"]),
                    _passed_on(use, graph.origins(use.target, modules, names), root, config["outside"])]
        targets = _targets(use, modules, names)
        for module, _ in targets:
            wrong = _wrong_layer(modules[use.source], modules[module], config["layers"])
            if wrong and (use.source, module) in excepted:
                used.add((use.source, module))
            else:
                problems.append(wrong)
        problems += [_private(use, module, rest, modules) for module, rest in targets]
        problems.append(_judge_of_itself(use, [module for module, _ in targets], root, config["replay"]))
        if _is_pure(use.source, root, config["pure"]):
            problems += _impure(use, graph.origins(use.target, modules, names), config["pure"])
        errors += [where + problem for problem in problems if problem]
    errors += [f"{module.path}:{node.lineno}: {node.id} reaches the outside, and this layer is pure" for module in modules.values()
               if _is_pure(module.name, root, config["pure"]) for node in ast.walk(module.tree)
               if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in OUTSIDE]
    errors += _past_the_door(modules, root, config["doors"])
    errors += _not_listed_writers(modules, names, uses, root, config["writers"])
    errors += _config_errors(config, graph.packages_of(modules), root, excepted - used)
    errors += [f"{CONFIG.name}: nothing in {folder} imports {package} any more" for package, folder in sorted(outside - imported)]
    errors += _cycles(modules, graph.edges_of(modules, uses))
    errors += _unowned_state(modules, names, root, config["state_owners"])

    warnings = [line for module in modules.values() for line in _large_functions(module, config["limits"])]
    return list(dict.fromkeys(errors)), warnings


def _targets(use: Use, modules: dict[str, Module], names: dict[str, Names]) -> list[tuple[str, tuple[str, ...]]]:
    """The module a use names and the ones that really define it, without the source itself."""
    named = graph.split(use.target, modules)
    if named is None:
        return []
    return sorted(target for target in {named} | graph.origins(use.target, modules, names) if target[0] in modules and target[0] != use.source)


# ---------- layers ----------

def _is_under(name: str, prefix: str) -> bool:
    return f"{name}.".startswith(f"{prefix}.")


def _fits(key: str, parts: list[str]) -> bool:
    """The key and the folder agree as far as the shorter one goes; `*` agrees with any folder."""
    return all(name in ("*", part) for name, part in zip(key.split("."), parts))


def _layer(module: Module, layers: dict[str, list[str]]) -> tuple[str, list[str]]:
    """(the layer of the module's folder, what it may import), or ("", []) when the table has none."""
    parts = module.package.split(".")[1:]
    for key in sorted(layers, key=lambda key: (key.count("."), "*" not in key), reverse=True):
        depth = key.count(".") + 1
        if depth <= len(parts) and _fits(key, parts):
            return ".".join(parts[:depth]), layers[key]
    return "", []


def _outside_the_table(modules: dict[str, Module], layers: dict[str, list[str]]) -> list[str]:
    """A module without a layer. The `__init__` files above the layers may exist; `_wrong_layer` lets them import nothing."""
    above = {name for name, module in modules.items() if name == module.package and any(_fits(key, name.split(".")[1:]) for key in layers)}
    return [f"{module.path}:1: {name} is in no layer of the table" for name, module in modules.items()
            if name not in above and not _layer(module, layers)[0]]


def _wrong_layer(source: Module, target: Module, layers: dict[str, list[str]]) -> str | None:
    layer, listed = _layer(source, layers)
    name, its_layer = target.name.partition(".")[2], _layer(target, layers)[0]
    for allowed in [layer, *listed] if layer else []:
        around = _is_under(layer, allowed)  # the layer itself or a folder it lies in: its neighbours there stay closed
        if its_layer == allowed if around else _is_under(name, allowed):
            return None
    return f"{source.name} ({layer or 'no layer'}) may not import {target.name}"


def _judge_of_itself(use: Use, targets: list[str], root: str, rule: dict) -> str | None:
    source, beside = use.source.removeprefix(f"{root}."), use.source.rpartition(".")[0]
    parts = source.split(".")
    is_state, is_fold = (len(rule[key].split(".")) == len(parts) and _fits(rule[key], parts) for key in ("state", "fold"))
    if is_state and use.target.startswith(f"{root}.") and not any(_is_under(use.target.removeprefix(f"{root}."), taken) for taken in rule["takes"]):
        return f"{source} is a replay and takes nothing of {use.target}: a part that is shared with a fold proves nothing of it"
    if is_fold and f"{beside}.{rule['state'].rpartition('.')[2]}" in targets:
        return f"{source} puts copies together and may not know the replay that proves it"
    return None


def _past_the_door(modules: dict[str, Module], root: str, doors: dict[str, str]) -> list[str]:
    """Not seen: the name taken by its text (`getattr(ready, "publish")`) or bound by a pattern (`case Ready(publish=act)`). It is there for who does not know of the door, and no wall for who wants to go round it."""
    found = [(module, node) for module in modules.values() for node in ast.walk(module.tree) if isinstance(node, ast.Attribute) and node.attr in doors]
    errors = [f"{module.path}:{node.lineno}: {node.attr} is for {doors[node.attr]} alone: who goes another way has not been asked what speaks against it" for module, node in found if module.name != f"{root}.{doors[node.attr]}"]
    return errors + [f"{CONFIG.name}: {door} uses no {name} any more" for name, door in doors.items() if f"{root}.{door}" in modules and not any(node.attr == name for _, node in found)]


def _writes(call: ast.Call, names: Names) -> bool:
    """A method of a path that writes, whatever the path is called; `replace` with one word, or with `target`, is that of a path, a text takes two. And an `open` whose mode is no plain word of reading."""
    called = call.func.attr if isinstance(call.func, ast.Attribute) else call.func.id if isinstance(call.func, ast.Name) else ""
    if called != "open":
        return isinstance(call.func, ast.Attribute) and (called in WRITING or called == "replace" and [len(call.args), *(word.arg for word in call.keywords)] in ([1], [0, "target"]))
    is_of_a_path = isinstance(call.func, ast.Attribute) and not any(name.split(".")[0] in sys.stdlib_module_names for name in graph.dotted_names(call.func, names))
    mode = next((word.value for word in call.keywords if word.arg == "mode"), call.args[0 if is_of_a_path else 1] if len(call.args) > (0 if is_of_a_path else 1) else None)
    return mode is not None and not (isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) <= set("rbt"))


def _not_listed_writers(modules: dict[str, Module], names: dict[str, Names], uses: list[Use], root: str, writers: dict) -> list[str]:
    found = {(use.source, use.line, use.target) for use in uses if use.how != "import" and any(_is_under(use.target, name) for name in WRITES)}
    for name, module in modules.items():
        for node in ast.walk(module.tree):
            if isinstance(node, ast.Call) and _writes(node, names[name]):
                found.add((name, node.lineno, node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id))
    layer, listed = f"{root}.{writers['layer']}", {f"{root}.{name}" for name in writers["modules"]}
    errors = [f"{modules[source].path}:{line}: {what} writes, and {source} is no listed writer" for source, line, what in sorted(found) if _is_under(source, layer) and source not in listed]
    return errors + [f"{CONFIG.name}: {name} writes nothing any more" for name in sorted(listed & modules.keys() - {source for source, _, _ in found})]


def _config_errors(config: dict, folders: list[str], root: str, unused: set[tuple[str, str]]) -> list[str]:
    where = f"{CONFIG.name}: "
    errors = [f"{where}the pure layer {name} does not exist" for name in config["pure"]["layers"] if f"{root}.{name}" not in folders]
    errors += [f"{where}the exception {entry['from']} -> {entry['to']} names no card that removes it" for entry in config["exceptions"] if not (entry.get("until") or "").strip()]
    errors += [f"{where}{package} is allowed in {folder}, and the layer {layer} is pure" for package, folders in config["outside"].items() for folder in folders
               for layer in config["pure"]["layers"] if _is_under(folder, layer) or _is_under(layer, folder)]
    return errors + [f"{where}no import needs the exception {source} -> {target} any more" for source, target in sorted(unused)]


def _is_pure(name: str, root: str, pure: dict[str, list[str]]) -> bool:
    return any(_is_under(name, f"{root}.{layer}") for layer in pure["layers"])


def _impure(use: Use, origins: set[tuple[str, tuple[str, ...]]], pure: dict[str, list[str]]) -> list[str]:
    """The parts of the standard library a use stands for, directly or through a re-export, that are not on the list or are forbidden by name."""
    outside = [origin for origin, _ in sorted(origins) if origin.split(".")[0] in sys.stdlib_module_names
               and not (use.how == "attribute" and origin == use.target)]  # `os.getcwd()`: the import of `os` was judged
    return [f"{origin} is not on the list of pure modules, and this layer is pure" for origin in outside
            if not any(_is_under(origin, name) for name in pure["library"])] + [
        f"{origin} reads the clock or makes an identifier, or changes the process: that is the caller's part, this layer is pure" for origin, _ in sorted(origins)
        if any(_is_under(origin, name) for name in pure["forbidden"])]


def _foreign(use: Use, root: str, bridge: dict[str, str], allowed: bool) -> str | None:
    top = use.target.split(".")[0]
    if use.how not in ("import", "from") or top in ("", root) or top in sys.stdlib_module_names:
        return None
    if top != bridge["package"]:
        return None if allowed else f"{top} is not in the standard library"
    if use.source == f"{root}.{bridge['module']}":
        return None
    return f"{top} may be imported only by {root}.{bridge['module']}"


def _out_of_the_bridge(use: Use, modules: dict[str, Module], names: dict[str, Names], root: str, bridge: dict[str, str]) -> str | None:
    """Only what the bridge defines itself may leave it; what it imported may not, by whatever way."""
    named, module = graph.split(use.target, modules), f"{root}.{bridge['module']}"
    if named is None:
        return None
    defined = graph.origins(use.target, modules, names)
    if named[0] == module and named not in defined or any(_is_under(origin, bridge["package"]) for origin, _ in defined):
        return f"{use.target} is only imported by {module}: it may not leave it"
    return None


def _passed_on(use: Use, origins: set[tuple[str, tuple[str, ...]]], root: str, outside: dict[str, list[str]]) -> str | None:
    """A package from outside stays in its folders: taken through a module of ours it is still that package. A direct import is judged by `_foreign`."""
    for package in sorted({origin.split(".")[0] for origin, _ in origins} & outside.keys() - {use.target.split(".")[0]}):
        if not any(_is_under(use.source, f"{root}.{folder}") for folder in outside[package]):
            return f"{use.target} is only imported from {package}: it may not leave {', '.join(outside[package])}"
    return None


def _star(use: Use) -> str | None:
    return "import * hides which names come in" if use.target.endswith(".*") else None


def _computed(use: Use, modules: dict[str, Module], names: dict[str, Names]) -> str | None:
    """An import function belongs to who calls it with a literal name: handed on, or taken from another module, it hides what it imports."""
    taken = {origin for origin, _ in graph.origins(use.target, modules, names)} & graph.IMPORT_CALLS - {use.target}
    return "an import of a computed name, or an import function under another name: the check cannot follow it" if taken or use.how == "computed" else None


def _past_the_imports(use: Use, root: str, bridge: dict[str, str]) -> str | None:
    if use.source == f"{root}.{bridge['module']}" and use.target == "sys.path.append":
        return None
    return next((problem for name, problem in PAST_THE_IMPORTS.items() if _is_under(use.target, name)), None)


def _private(use: Use, module: str, rest: tuple[str, ...], modules: dict[str, Module]) -> str | None:
    """A private name belongs to its folder: a name to the folder of its module, a private module or folder to the one it lies in.
    Only what the use itself spells out counts: a folder may show a private thing of its own under a public name."""
    parts = module.split(".")
    owners = [(part, ".".join(parts[:i])) for i, part in enumerate(parts) if _is_private(part) and not _is_under(use.source, ".".join(parts[:i + 1]))]
    owners += [(rest[0], modules[module].package)] if rest and _is_private(rest[0]) else []
    for name, owner in owners:
        if modules[use.source].package != owner and name in use.target.split("."):
            return f"{name} is private to {owner}"
    return None


def _is_private(name: str) -> bool:
    return name.startswith("_") and not name.endswith("__")


# ---------- cycles ----------

def _cycles(modules: dict[str, Module], edges: list[Edge]) -> list[str]:
    of_modules = graph.module_graph(modules, edges)
    found = [_cycle("modules", of_modules, group, modules) for group in graph.components(of_modules)]
    packages = graph.packages_of(modules)
    for package in packages:
        of_folders = graph.folder_graph(package, modules, edges)
        found += [_cycle("folders", of_folders, group, modules) for group in graph.components(of_folders)
                  if any(unit in packages for unit in group)]  # without a folder in it the group is a module cycle, found above
    return found


def _cycle(kind: str, of: graph.Graph, group: list[str], modules: dict[str, Module]) -> str:
    way = graph.shortest_cycle(of, group)
    steps = [f"\n    {modules[edge.source].path}:{edge.line}: {edge.source} imports {edge.target}" for edge in way]
    return f"an import cycle between {kind}, {len(group)} in the group: {', '.join(group)}" + "".join(steps)


# ---------- state ----------

def _unowned_state(modules: dict[str, Module], names: dict[str, Names], root: str, owners: dict[str, str]) -> list[str]:
    found: dict[str, str] = {}
    for module in modules.values():
        for state, line, why in [*_created_state(module, names[module.name]), *_written_state(module, modules, names)]:
            found.setdefault(state.removeprefix(f"{root}."), f"{module.path}:{line}: {why}")
    return [f"{where}: mutable module state {state} has no owner" for state, where in found.items() if not owners.get(state)] + [
        f"the owner of {state} owns nothing: there is no such mutable state" for state in owners if state not in found]


def _created_state(module: Module, names: Names) -> Iterator[tuple[str, int, str]]:
    """Empty containers and cached functions at the level of the module and of its classes."""
    names = {name: {name} for name in EMPTY_WITHOUT_ARGUMENTS} | names
    for prefix, node in _top_statements(module.tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if graph.dotted_names(decorator.func if isinstance(decorator, ast.Call) else decorator, names) & CACHES:
                    yield f"{module.name}:{prefix}{node.name}", node.lineno, "a cached function"
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value:
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                for name, value in _pairs(target, node.value):
                    if _is_empty_container(value, names):
                        yield f"{module.name}:{prefix}{ast.unparse(name)}", node.lineno, "an empty container"


def _pairs(target: ast.expr, value: ast.expr) -> list[tuple[ast.expr, ast.expr]]:
    """`a, b = x, y` as its single assignments."""
    if isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List)):
        return list(zip(target.elts, value.elts))
    return [(target, value)]


def _top_statements(parent: ast.AST, prefix: str = "") -> Iterator[tuple[str, ast.stmt]]:
    """The statements that run at import, inside `if`, `try` and loops too; those of a class with `Class.` before their names."""
    for node in parent.orelse if _is_script(parent) else ast.iter_child_nodes(parent):
        if isinstance(node, ast.stmt):
            yield prefix, node
        if not isinstance(node, graph.FUNCTIONS):
            yield from _top_statements(node, f"{prefix}{node.name}." if isinstance(node, ast.ClassDef) else prefix)


def _is_script(node: ast.AST) -> bool:
    return isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'"


def _is_empty_container(value: ast.expr, names: Names) -> bool:
    if isinstance(value, (ast.List, ast.Set)):
        return not value.elts
    if isinstance(value, ast.Dict):
        return not value.keys
    if not isinstance(value, ast.Call):
        return False
    called = graph.dotted_names(value.func, names)
    without_content = not value.args and all(keyword.arg == "maxlen" and "collections.deque" in called for keyword in value.keywords)
    return bool(called & ALWAYS_STATE or called & EMPTY_WITHOUT_ARGUMENTS and without_content)


def _written_state(module: Module, modules: dict[str, Module], names: dict[str, Names]) -> Iterator[tuple[str, int, str]]:
    """What a function of this module, or this module in another one, writes. A module that fills its own table while it loads is no writer."""
    own = {name: {f"{module.name}.{name}"} for name in _assigned_names(module) | _defined_names(module)}
    for node, imported, inside in graph.nodes_with_names(module):
        if isinstance(node, ast.Global):
            yield from ((f"{module.name}:{name}", node.lineno, "written by a function") for name in node.names)
        written = _written_name(node)
        if written is None:
            continue
        adds_to_a_name = isinstance(node, ast.AugAssign) and written is node.target  # of its own names only a `global` one, found above
        for name in sorted(graph.dotted_names(written, imported if adds_to_a_name else own | imported)):
            for owner, rest in sorted(graph.origins(name, modules, names)):
                if not rest or len(rest) == 1 and rest[0] in _defined_names(modules[owner]):
                    continue  # a module, a class or a function holds nothing itself: `Table.add(x)` is a call
                if inside or owner != module.name:
                    yield f"{owner}:{'.'.join(rest)}", node.lineno, f"written {'by a function' if inside else 'by another module'}"


def _written_name(node: ast.AST) -> ast.expr | None:
    """The name whose content this node changes: `a.b` in `a.b[k] = v`, `del a.b[k].c`, `a.b.append(v)`; `a.b` itself in `a.b = v`, `a` in `a += v`."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in WRITERS:
        name = node.func.value
    elif isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, (ast.Store, ast.Del)):
        name = node
    elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
        name = node.target
    else:
        return None
    step = name
    while isinstance(step, (ast.Attribute, ast.Subscript)):
        if isinstance(step, ast.Subscript):
            name = step.value
        step = step.value
    return name


def _assigned_names(module: Module) -> set[str]:
    nodes = list(graph.own_nodes(module.tree))
    script = {id(name) for block in nodes if _is_script(block) for statement in block.body for name in ast.walk(statement)}
    return {node.id for node in nodes if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and id(node) not in script}


def _defined_names(module: Module) -> set[str]:
    return {node.name for node in graph.own_nodes(module.tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


# ---------- size (warnings) ----------

def _large_functions(module: Module, limits: dict[str, int]) -> Iterator[str]:
    methods = {id(node) for owner in ast.walk(module.tree) if isinstance(owner, ast.ClassDef) for node in owner.body}
    for node in ast.walk(module.tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        given = node.args
        parameters = [part.arg for part in (*given.posonlyargs, *given.args, given.vararg, *given.kwonlyargs, given.kwarg) if part]
        if id(node) in methods and parameters[:1] and parameters[0] in ("self", "cls"):
            parameters.pop(0)
        sizes = {"function_lines": (node.end_lineno - node.lineno + 1, "lines"), "parameters": (len(parameters), "parameters"),
                 "branches": (sum(isinstance(part, BRANCHES) for part in graph.own_nodes(node)), "branches")}
        for limit, (size, unit) in sizes.items():
            if size > limits[limit]:
                yield f"{module.path}:{node.lineno}: {node.name} has {size} {unit}, over {limits[limit]}"


def main() -> int:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    errors, warnings = check(PACKAGE, config)
    for line in warnings:
        print(f"warning  {line}")
    for line in errors:
        print(f"ERROR    {line}")
    print(f"exceptions for first copies: {len(config['exceptions'])}")
    print(f"architecture: {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
