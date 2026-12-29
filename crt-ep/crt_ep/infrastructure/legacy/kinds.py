"""The bridge: the current tree answers for the kinds of schemas and for a site until they move. No other file of `crt_ep` imports it.

It hands out data and never an object of the current tree. Every answer about an item comes with its inputs. The old readers open files on their
own, so the functions they open, ask, list and look up with are replaced for the process. The replacements go in with the first item and stay; for a
thread that builds no item they ask one question and call the original.

Not seen: `os.stat`, `os.scandir`, `os.path`, `Path.stat`, and `open` in another module than `files.py`. The readers of the current tree use of
these only `Path.stat`, for the size of an item's own files. `tests/infrastructure/test_kinds.py` watches for the rest.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from types import MappingProxyType

from creatio_schemas import environment as old_environment
from creatio_schemas import files as old_files
from creatio_schemas.describe import registry
from creatio_schemas.describe.core import _caption, kind_of, open_item, summary
from creatio_schemas.describe.deps import Resolver, deps_of
from creatio_schemas.describe.index import _parent_of, captions_of, located
from creatio_schemas.entity.catalog import stock
from creatio_schemas.sqlscript import SqlScript
from creatio_schemas.workspace import Workspace

from crt_ep.application.ports.kinds import Hit, Inputs, Item
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.names import folded
from crt_ep.domain.schema.references import SchemaEdge

KIT = os.path.dirname(os.path.dirname(os.path.abspath(old_files.__file__)))
BASES = ".creatio-bases/"


# ---------- the kinds ----------

class CurrentKinds:
    """The kinds of the current tree over one workspace."""

    def __init__(self, workspace: Path, packages: Path):
        self.workspace, self.packages = workspace, packages  # as they were given: an error names them
        self.any_package = packages / "-"  # the current tree finds the folder of packages from a package in it, and looks at nothing else of that one

    def names(self) -> tuple[str, ...]:
        return tuple(kind.name for kind in registry.KINDS)

    def build_item(self, node: NodeId, files: Iterable[str], culture: str, platform: str) -> tuple[Item, Inputs]:
        with recording(self.workspace, self.packages) as recorder:
            item = _item(self.packages / node.package, node, files, culture, platform)
        return item, recorder.inputs()

    def object_named(self, name: str, platform: str) -> tuple[tuple[str, str | None], Inputs]:
        with recording(self.workspace, self.packages) as recorder:
            found = _resolver(self.any_package, platform).entity(name)
        return found, recorder.inputs()

    def own_columns(self, name: str) -> frozenset[str]:
        return frozenset(Workspace(self.any_package).columns(name, inherited=False))

    def stock_lookups(self, platform: str) -> frozenset[str]:
        return frozenset(stock(platform).lookups)

    def forget(self) -> None:
        Workspace.forget(self.packages)


def _resolver(package: Path, platform: str) -> Resolver:
    """A new one for each item, over a `Workspace` of its own: both remember what they read, and the next item would read it unseen."""
    return Resolver(Workspace(package), platform)


def _item(package: Path, node: NodeId, files: Iterable[str], culture: str, platform: str) -> Item:
    found = {}
    try:
        item = _opened(package, node)
        found["kind"] = kind_of(item)
        found["caption"] = _caption(item)
        found["summary"] = summary(item)
        found["parent"] = _parent_of(item)
        found["edges"] = ()
        try:
            edges = deps_of(item, _resolver(package, platform), registry.kind_for(item).name)
            found["edges"] = tuple(SchemaEdge(e.to_kind, e.to_name, e.to_uid, e.via, e.ref, tuple(e.detail)) for e in edges)
        except Exception as error:  # noqa: BLE001 - the edges are an extra: a failing extractor costs them, not the item
            found["edges_error"] = f"{type(error).__name__}: {error}"
        try:
            found["captions"] = captions_of(found["kind"], item, culture)
        except Exception as error:  # noqa: BLE001 - and so are the captions
            found["captions_error"] = f"{type(error).__name__}: {error}"
        descriptor = getattr(item, "descriptor", None)
        data = descriptor.data if hasattr(descriptor, "data") else descriptor
        if isinstance(data, dict):
            found["manager"] = data.get("ManagerName")
            found["uid"] = str(data["UId"]).lower() if data.get("UId") else None
    except Exception as error:  # noqa: BLE001 - one broken schema must not stop the index
        found["error"] = located(package, files, _without_hook(error))
    return Item(**found)


def _opened(package: Path, node: NodeId):
    """By the collection. `open_item` goes by the name: it takes the object for a script of its name, and for a schema without a descriptor whatever else
    has the name."""
    if node.collection == "SqlScripts":
        return SqlScript(package, node.name)
    if node.collection == "Schemas" and not (package / "Schemas" / node.name / "descriptor.json").is_file() and registry.find_kind(package, node.name, None):
        raise FileNotFoundError(f"{package} has no schema named {node.name}: its folder has no descriptor.json")
    return open_item(package, node.name)


def _without_hook(error: Exception) -> Exception:
    """`located` names the last line that raised. For a failed `open` that is the replaced one; the line that called it is meant."""
    step = error.__traceback__
    while step and step.tb_next:
        if not step.tb_next.tb_next and step.tb_next.tb_frame.f_code.co_filename == __file__:
            step.tb_next = None
        step = step.tb_next
    return error


# ---------- the site ----------

def site_rows(environment: str) -> Callable[[str], list[dict]]:
    site = old_environment.open_environment(environment)
    return lambda sql: site.sql(sql)


# ---------- the inputs of an item ----------

_HERE = threading.local()  # `recorder`: the one of the item this thread builds
_installing = threading.Lock()
_installed = False


class _Recorder:
    """What one item asked for so far."""

    def __init__(self, workspace: Path, packages: Path):
        self.root, self.packages = str(workspace), packages
        self.real_root = os.path.realpath(self.root)
        self.is_fixture = _below(self.real_root, os.path.realpath(KIT)) is not None  # a workspace among the assets
        self.files, self.folders, self.absent = set(), set(), set()
        self.listed, self.lookups, self.bases = {}, {}, {}
        self.complete = True
        self.quiet = 0  # inside a call that is written down as a whole

    def inputs(self) -> Inputs:
        return Inputs(frozenset(self.files), frozenset(self.folders), frozenset(self.absent), MappingProxyType(self.listed),
                      MappingProxyType(self.lookups), MappingProxyType(self.bases), self.complete)

    def quietly(self, real: Callable, *args, **kwargs):
        self.quiet += 1
        try:
            return real(*args, **kwargs)
        finally:
            self.quiet -= 1

    def path(self, path) -> str | None:
        """The path from the workspace folder ("" is the folder itself), or None for one that is not written down."""
        if self.quiet:
            return None
        path = os.path.abspath(path)
        inside = _below(path, self.root)
        if inside is not None:
            return inside
        is_asset = _below(path, KIT) is not None  # they do not change with the workspace
        if self.is_fixture or not is_asset:
            inside = _below(os.path.realpath(path), self.real_root)  # another spelling, or a link; slow, so only now
        self.complete &= inside is not None or is_asset
        return inside

    def note(self, path, there: set[str] | None = None) -> None:
        """`there`: the set for a path known to exist; None looks what it is, a file, a folder or nothing."""
        name = self.path(path)
        if name is None:
            return
        if there is None:
            there = self.folders if os.path.isdir(path) else self.files if os.path.exists(path) else self.absent
        if name.startswith(BASES):
            self.bases[name] = there is not self.absent
        else:
            there.add(name)


def _below(path: str, folder: str) -> str | None:
    known, asked = os.path.normcase(folder), os.path.normcase(path)
    if asked == known:
        return ""
    return path[len(folder):].lstrip(os.sep).replace(os.sep, "/") if asked.startswith(known.rstrip(os.sep) + os.sep) else None


@contextmanager
def recording(workspace: Path, packages: Path) -> Iterator[_Recorder]:
    """Everything this thread reads of the workspace in here is written down."""
    if getattr(_HERE, "recorder", None):
        raise RuntimeError("an item is built inside another item: its inputs would be lost")
    _install()
    recorder = _HERE.recorder = _Recorder(Path(os.path.abspath(workspace)), Path(os.path.abspath(packages)))
    try:
        yield recorder
    finally:
        _HERE.recorder = None


def _install() -> None:
    global _installed
    with _installing:
        if _installed:
            return
        old_files.open = _opening(open)  # every `read_text` of the current tree opens by this name, whoever imported it
        for name in ("read_text", "read_bytes", "open"):
            setattr(Path, name, _opening(getattr(Path, name)))
        for name, there in (("is_file", "files"), ("is_dir", "folders"), ("exists", "")):
            setattr(Path, name, _asking(getattr(Path, name), there))
        Path.glob = _listing(Path.glob)
        Path.rglob = _listing(Path.rglob, "**/")
        Path.iterdir = _iterating(Path.iterdir)
        Workspace.__init__ = _quiet(Workspace.__init__)  # the scan: what an item takes of it is in its look-ups
        Workspace.find = _finding(Workspace.find)
        Resolver.object_named = _naming(Resolver.object_named)
        Workspace.schemas = property(_walked, lambda workspace, schemas: workspace.__dict__.update(schemas=schemas))
        _installed = True


def _opening(real: Callable) -> Callable:
    @wraps(real)
    def opened(path, *args, **kwargs):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(path, *args, **kwargs)
        try:
            result = real(path, *args, **kwargs)
        except OSError:
            recorder.note(path)
            raise
        recorder.note(path, recorder.files)
        return result
    return opened


def _asking(real: Callable, there: str) -> Callable:
    """`there`: the field that a yes is written into; "" when a yes does not say what the path is."""
    @wraps(real)
    def asked(path, *args, **kwargs):
        recorder = getattr(_HERE, "recorder", None)
        found = real(path, *args, **kwargs)
        if recorder:
            recorder.note(path, getattr(recorder, there) if found and there else None)
        return found
    return asked


def _listing(real: Callable, below: str = "") -> Callable:
    @wraps(real)
    def listed(folder, pattern, *args, **kwargs):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(folder, pattern, *args, **kwargs)
        return _written_down(recorder, folder, below + str(pattern), recorder.quietly(lambda: list(real(folder, pattern, *args, **kwargs))))
    return listed


def _iterating(real: Callable) -> Callable:
    @wraps(real)
    def iterated(folder):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(folder)
        try:
            found = recorder.quietly(lambda: list(real(folder)))
        except OSError:
            recorder.note(folder)
            raise
        return _written_down(recorder, folder, "*", found)
    return iterated


def _written_down(recorder: _Recorder, folder: Path, pattern: str, found: list[Path]) -> Iterator[Path]:
    if found or os.path.isdir(folder):
        name = recorder.path(folder)
        if name is not None:
            recorder.listed[name, pattern] = tuple(sorted(path.relative_to(folder).as_posix() for path in found))
    else:
        recorder.note(folder)
    return iter(found)


def _quiet(real: Callable) -> Callable:
    @wraps(real)
    def called(*args, **kwargs):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(*args, **kwargs)
        try:
            return recorder.quietly(real, *args, **kwargs)
        except Exception:
            recorder.complete = False  # a scan that stopped leaves no look-up, and a file nobody named is the reason
            raise
    return called


def _finding(real: Callable) -> Callable:
    @wraps(real)
    def found(workspace, key, manager=None):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(workspace, key, manager)
        if Path(os.path.abspath(workspace.root)) != recorder.packages and os.path.realpath(workspace.root) != os.path.realpath(recorder.packages):
            recorder.complete = False  # a look-up does not name its workspace, and this is another one
        hits = recorder.quietly(real, workspace, key, manager)
        recorder.lookups[folded(key), manager] = tuple(
            Hit(f"{hit['dir'].parents[1].name}/Schemas/{hit['dir'].name}", hit["name"], hit["uid"], hit["base"], hit["manager"]) for hit in hits)
        return hits
    return found


def _naming(real: Callable) -> Callable:
    """It answers from a table of all objects. The look-up of the same word says as much and is written down like any other."""
    @wraps(real)
    def named(resolver, word, *args, **kwargs):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(resolver, word, *args, **kwargs)
        resolver.ws.find(word, "EntitySchemaManager")
        return recorder.quietly(real, resolver, word, *args, **kwargs)
    return named


def _walked(workspace: Workspace) -> list[dict]:
    """A reader that takes the whole list depends on every schema: no look-up says that."""
    recorder = getattr(_HERE, "recorder", None)
    if recorder and not recorder.quiet:
        recorder.complete = False
    return workspace.__dict__["schemas"]
