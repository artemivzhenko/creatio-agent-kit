"""The bridge: the current tree answers for the kinds of schemas and for a site until they move. No other file of `crt_ep` imports it.

It hands out data and never an object of the current tree. Every answer about an item comes with its inputs. The old readers open files on their
own, so the functions they open, ask, list and look up with are replaced for the process. The replacements go in with the first item and stay; for a
thread that builds no item they ask one question and call the original.

Not seen: `os.stat`, `os.scandir`, `os.path`, `Path.stat`, and `open` in another module than `files.py`. The readers of the current tree use of
these only `Path.stat`, for the size of an item's own files. `tests/infrastructure/test_kinds.py` watches for the rest.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from types import MappingProxyType

_TOOLS = Path(__file__).resolve().parents[4] / "creatio-knowledge-base" / "no-code" / "tools"


def _ensure_legacy_path(tools: Path = _TOOLS) -> None:
    if importlib.util.find_spec("creatio_schemas") is not None:
        return
    if not (tools / "creatio_schemas").is_dir():
        raise FileNotFoundError(f"legacy bridge needs creatio-knowledge-base/no-code/tools at {tools}")
    sys.path.append(str(tools))


_ensure_legacy_path()

from creatio_schemas import environment as old_environment
from creatio_schemas import files as old_files
from creatio_schemas.describe import registry
from creatio_schemas.describe.core import _caption, kind_of, open_item, summary
from creatio_schemas.describe.deps import Resolver, deps_of
from creatio_schemas.describe.index import _parent_of, captions_of, located
from creatio_schemas.entity.catalog import stock
from creatio_schemas.sqlscript import SqlScript
from creatio_schemas.workspace import Workspace, _by_key

from crt_ep.application.ports.files import BASES, OWN_FOLDER, is_answered
from crt_ep.application.ports.kinds import Hit, Inputs, Item
from crt_ep.domain.schema.identity import Identity, NodeId, logical_uid
from crt_ep.domain.schema.names import folded
from crt_ep.domain.schema.references import SchemaEdge
from crt_ep.shared.text import is_text

KIT = os.path.dirname(os.path.dirname(os.path.abspath(old_files.__file__)))


# ---------- the kinds ----------

class CurrentKinds:
    """The kinds of the current tree over one workspace."""

    def __init__(self, workspace: Path, packages: Path):
        self.workspace, self.packages = workspace, packages  # as they were given: an error names them

    def names(self) -> tuple[str, ...]:
        return tuple(kind.name for kind in registry.KINDS)

    def stock_lookups(self, platform: str) -> frozenset[str]:
        return frozenset(stock(platform).lookups)

    def over(self, schemas: Mapping[str, Identity]) -> CurrentReaders:
        return CurrentReaders(self.workspace, self.packages, schemas)


class CurrentReaders:
    """They look a schema up in the table they are given. The current tree would read every descriptor for it, a second time and at another moment."""

    def __init__(self, workspace: Path, packages: Path, schemas: Mapping[str, Identity]):
        self.workspace, self.packages = workspace, packages
        self.any_package = packages / "-"  # the current tree finds the folder of packages from a package in it, and looks at nothing else of that one
        table = [{"name": schema.name, "uid": schema.uid.lower(), "manager": schema.manager, "dir": packages / place, "base": logical_uid(schema),
                  "parent": (schema.parent.uid.lower(), schema.parent.name.lower()) if schema.parent else ("", "")} for place, schema in schemas.items()]
        self.table = table, _by_key(table)  # without the captions of the current tree: no reader asks for one

    def build_item(self, node: NodeId, files: Iterable[str], culture: str, platform: str) -> tuple[Item, Inputs]:
        with recording(self.workspace, self.packages, self.table) as recorder:
            item = _item(self.packages / node.package, node, files, culture, platform)
        return item, recorder.inputs()

    def object_named(self, name: str, platform: str) -> tuple[tuple[str, str | None], Inputs]:
        with recording(self.workspace, self.packages, self.table) as recorder:
            found = _resolver(self.any_package, platform).entity(name)
        return found, recorder.inputs()

    def own_columns(self, name: str) -> frozenset[str]:
        with recording(self.workspace, self.packages, self.table):
            return frozenset(Workspace(self.any_package).columns(name, inherited=False))


def _resolver(package: Path, platform: str) -> Resolver:
    """A new one for each item, over a `Workspace` of its own: both remember what they read, and the next item would read it unseen."""
    return Resolver(Workspace(package), platform)


def _item(package: Path, node: NodeId, files: Iterable[str], culture: str, platform: str) -> Item:
    found = {}
    try:
        item = _opened(package, node)
        found["kind"] = kind_of(item)
        if found["kind"] == "object":
            _check_object_metadata(item)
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
            found["uid"], found["name"] = (data[key] if is_text(data.get(key)) and data[key] else None for key in ("UId", "Name"))
            found["uid"] = found["uid"] and found["uid"].lower()
    except Exception as error:  # noqa: BLE001 - one broken schema must not stop the index
        found["error"] = located(package, files, _without_hook(error))
    return Item(**found)


def _check_object_metadata(item) -> None:
    """The frozen EntitySchema treats non-`{` text as a diff; valid JSON that is not an object (`null`, `[]`, a number or string) is an error."""
    if getattr(item, "full", True) or getattr(item, "delta", None) is None or item.delta.lines:
        return
    raw = old_files.read_text(item.metadata_path)[0].strip()
    if raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            return
        if not isinstance(parsed, dict):
            raise ValueError(f"Schemas/{item.name}/metadata.json: expected a JSON object")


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

type Table = tuple[list[dict], dict[str, list[dict]]]  # every schema as the current tree keeps it, and by what finds it

_HERE = threading.local()  # `recorder`: the one of the item this thread builds
_installing = threading.Lock()
_installed = False


class _Recorder:
    """What one item asked for so far."""

    def __init__(self, workspace: Path, packages: Path, table: Table):
        self.root, self.packages, self.table = str(workspace), packages, table
        self.base = _below(str(packages), self.root)  # `packages`, or "" where the folder of packages is the workspace folder
        self.real_root = os.path.realpath(self.root)
        self.is_fixture = _below(self.real_root, os.path.realpath(KIT)) is not None  # a workspace among the assets
        self.files, self.folders, self.absent, self.failed = set(), set(), set(), set()
        self.listed, self.lookups = {}, {}
        self.complete = True
        self.quiet = 0  # inside a call that is written down as a whole

    def inputs(self) -> Inputs:
        return Inputs(frozenset(self.files), frozenset(self.folders), frozenset(self.absent), frozenset(self.failed),
                      MappingProxyType(self.listed), MappingProxyType(self.lookups), self.complete)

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
        if inside is not None and self.is_looked_at(inside):
            return inside
        is_asset = _below(path, KIT) is not None  # they do not change with the workspace
        if self.is_fixture or not is_asset:
            inside = _below(os.path.realpath(path), self.real_root)  # another spelling, or a link; slow, so only now
            inside = inside if inside is not None and self.is_looked_at(inside) else None
        self.complete &= inside is not None or is_asset
        return inside

    def is_looked_at(self, inside: str) -> bool:
        """Is it below one of the two folders the index looks at?"""
        return not self.base or os.path.normcase(inside.split("/")[0]) in (os.path.normcase(self.base), os.path.normcase(BASES))

    def note(self, path, there: set[str]) -> None:
        """`there`: the set for what the reader was told."""
        name = self.path(path)
        if name is not None:
            there.add(name)

    def refused(self, path, error: OSError, of_another_kind: set[str]) -> None:
        """A file or a list was not given: nothing is there, it is no file or no folder, or it is closed or was away and has to be tried again."""
        there = self.kind(path)
        is_gone = there is self.absent and isinstance(error, (FileNotFoundError, NotADirectoryError))
        self.note(path, there if there is of_another_kind or is_gone else self.failed)

    def kind(self, path) -> set[str]:
        return self.folders if os.path.isdir(path) else self.files if os.path.exists(path) else self.absent


def _below(path: str, folder: str) -> str | None:
    known, asked = os.path.normcase(folder), os.path.normcase(path)
    if asked == known:
        return ""
    return path[len(folder):].lstrip(os.sep).replace(os.sep, "/") if asked.startswith(known.rstrip(os.sep) + os.sep) else None


@contextmanager
def recording(workspace: Path, packages: Path, table: Table) -> Iterator[_Recorder]:
    """Everything this thread reads of the workspace in here is written down."""
    if getattr(_HERE, "recorder", None):
        raise RuntimeError("an item is built inside another item: its inputs would be lost")
    _install()
    recorder = _HERE.recorder = _Recorder(Path(os.path.abspath(workspace)), Path(os.path.abspath(packages)), table)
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
        Workspace.__init__ = _over_the_table(Workspace.__init__)
        Workspace.find = _finding(Workspace.find)
        Resolver.object_named = _naming(Resolver.object_named)
        Workspace.schemas = property(_walked, lambda workspace, schemas: workspace.__dict__.update(schemas=schemas))
        _installed = True


def _opening(real: Callable) -> Callable:
    """An opened file is read whole at once, so that whatever fails about it fails here and is written down, also when a reader goes on without it.
    Of text only `readline` with a `newline` that is given can differ from a file; no reader asks so."""
    @wraps(real)
    def opened(path, *args, **kwargs):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(path, *args, **kwargs)
        try:
            result = real(path, *args, **kwargs)
            if isinstance(result, io.IOBase) and result.readable():
                with result:
                    content = result.read()
                result = io.BytesIO(content) if isinstance(content, bytes) else io.StringIO(content, newline="")
        except OSError as error:
            recorder.refused(path, error, recorder.folders)
            raise
        except ValueError:  # it was given, and is no text
            recorder.note(path, recorder.files)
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
        if recorder and found and there:
            recorder.note(path, getattr(recorder, there))
        elif recorder and not recorder.quiet:
            now = recorder.kind(path)
            is_so = now is getattr(recorder, there) if there else now is not recorder.absent
            recorder.note(path, now if found == is_so else recorder.failed)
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
        except OSError as error:
            recorder.refused(folder, error, recorder.files)
            raise
        return _written_down(recorder, folder, "*", found)
    return iterated


def _written_down(recorder: _Recorder, folder: Path, pattern: str, found: list[Path]) -> Iterator[Path]:
    if found or os.path.isdir(folder):
        name = recorder.path(folder)
        if name is not None:
            if not found:  # the look finds nothing in a folder that is not there as well
                recorder.folders.add(name)
            if not recorder.base:  # the folder of the store lies in the one that is looked at
                own = os.path.join(recorder.root, OWN_FOLDER)
                found = [path for path in found if _below(os.path.abspath(path), own) is None]
            found = sorted(found)  # a reader takes the last of two answers: which one that is may not hang on the file system
            if is_answered(pattern):
                names = frozenset(path.relative_to(folder).as_posix() for path in found)
                if recorder.listed.setdefault((name, pattern), names) != names:  # another answer than a moment before
                    recorder.failed.add(name)
            else:
                recorder.complete = False
    else:
        recorder.note(folder, recorder.files if os.path.isfile(folder) else recorder.absent)
    return iter(found)


def _over_the_table(real: Callable) -> Callable:
    @wraps(real)
    def made(workspace, package):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder or not _is_folder_of(recorder, Path(package).parent):
            return real(workspace, package)
        workspace.root = Path(package).parent
        workspace.schemas, workspace._by_key = recorder.table[0], recorder.table
    return made


def _is_folder_of(recorder: _Recorder, packages: Path) -> bool:
    return Path(os.path.abspath(packages)) == recorder.packages or os.path.realpath(packages) == os.path.realpath(recorder.packages)


def _finding(real: Callable) -> Callable:
    @wraps(real)
    def found(workspace, key, manager=None):
        recorder = getattr(_HERE, "recorder", None)
        if not recorder:
            return real(workspace, key, manager)
        if not _is_folder_of(recorder, workspace.root):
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
