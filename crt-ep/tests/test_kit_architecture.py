"""Checks for the architecture check, on planted trees judged by the real table:  python tests/test_kit_architecture.py  (crt-ep on PYTHONPATH)"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from crt_ep.gates import kit_architecture

CONFIG = json.loads(kit_architecture.CONFIG.read_text(encoding="utf-8")) | {"outside": {}, "exceptions": [], "state_owners": {}, "writers": {"layer": "infrastructure", "modules": []}}  # the planted trees use none of either, and an unused entry is an error
PORTS_SEE_USE_CASES = CONFIG["layers"] | {"application.ports": ["domain", "shared", "application.index", "application.queries"]}  # a looser table, so that a re-export has a way to take
SKELETON = [path.relative_to(kit_architecture.PACKAGE).as_posix() for path in kit_architecture.PACKAGE.rglob("__init__.py")]


def check(files, **changed):
    """(errors, warnings) of the empty folders of crt_ep with the files planted in them."""
    with tempfile.TemporaryDirectory() as temp:
        for name, text in {**dict.fromkeys(SKELETON, ""), **files}.items():
            path = Path(temp) / "crt_ep" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return kit_architecture.check(Path(temp) / "crt_ep", CONFIG | changed)


def only(files, *words, **changed):
    """The planted files give exactly one error, and it says all the words."""
    errors, warnings = check(files, **changed)
    assert len(errors) == 1 and not warnings and all(word in errors[0] for word in words), (words, errors, warnings)


def found(files, *words):
    """One of the errors says all the words."""
    errors, _ = check(files)
    assert any(all(word in error for word in words) for error in errors), (files, words, errors)


def clean(files, **changed):
    assert check(files, **changed) == ([], []), check(files, **changed)


def test_the_empty_folders_and_every_allowed_edge_pass():
    clean({})
    clean({"shared/graphs.py": "import heapq\n", "shared/text.py": "from . import graphs\nfrom .graphs import a\n",
           "domain/schema/identity.py": "from ...shared import text\n", "domain/package/order.py": "from ...shared import graphs\nfrom ..schema import identity\n", "domain/csharp/outline.py": "from ...shared import text\n",
           "domain/expressions/terms.py": "from ..schema import identity\n", "domain/object/column.py": "from ..schema import identity\nfrom ..package import order\nfrom ..expressions import terms\nfrom ..csharp import outline\n",
           "application/ports/files.py": "from ...domain.object.column import a\n",
           "application/saving.py": "from .ports import files\nfrom ..domain.schema import identity\n",
           "application/index/build.py": "from ..ports import files\nfrom ..saving import finish\nfrom ...domain.schema.identity import b\nfrom ...shared import graphs\n",
           "infrastructure/files/raw.py": "import os\n", "infrastructure/files/schema.py": "from .raw import a\nfrom ...domain.schema import identity\n",
           "infrastructure/files/object/read.py": "from ..schema import b\nfrom .. import raw\nfrom ....domain.expressions import terms\nfrom ....application.ports import files\n",
           "domain/sqlscript/model.py": "", "infrastructure/files/sqlscript/reader.py": "from ..schema import b\nfrom ....domain.sqlscript import model\nfrom ....domain.package import order\n",
           "infrastructure/site/sql.py": "from ...application.ports import files\nfrom ...shared import text\n",
           "infrastructure/site/site_pass.py": "from . import sql\nimport crt_ep.application.ports.files\nX = crt_ep.application.ports.files.Y\n",
           "interfaces/start.py": "from ..infrastructure.files.object import read\nfrom ..infrastructure.site import sql\nfrom ..application.index import build\n"
                                  "from ..domain.object import column\nfrom ..shared import text\n",
           "interfaces/cli/main.py": "from .. import start\n", "gates/lint.py": "import ast\n"})


def test_who_proves_a_fold_shares_nothing_with_it():
    beside = {"domain/schema/diff.py": "def parse_diff(): ...\ndef tokens(): ...\ndef apply_op(): ...\n", "domain/schema/state.py": "", "domain/object/traits.py": "", "domain/object/fold.py": "from ..schema.diff import apply_op\n"}
    clean(beside | {"domain/object/state.py": "from ..schema.diff import parse_diff, tokens\nfrom ..schema.state import State\n"})
    for line in ("from ..schema.diff import apply_op", "from ..schema import diff", "from .traits import x", "from .fold import x", "from . import fold", "def f():\n    from .traits import x"):
        found(beside | {"domain/object/state.py": line + "\n"}, "domain.object.state is a replay and takes nothing of")
    only(beside | {"domain/object/state.py": "", "domain/object/fold.py": "from .state import read\n"}, "domain.object.fold puts copies together and may not know the replay")


def test_only_one_publishes_and_the_writers_are_listed():
    """S78-T04: what lies ready goes through the comparison, and nobody writes beside it."""
    listed = {"layer": "infrastructure", "modules": ["infrastructure.files.changes"]}
    door = {"application/merge/applying.py": "def f(ready):\n    ready.publish()\n"}
    clean(door)
    only(door | {"application/merge/other.py": "def f(ready):\n    act = ready.publish\n    act()\n"}, "other.py:2", "publish is for application.merge.applying alone")
    only({"application/merge/applying.py": "X = 1\n"}, "application.merge.applying uses no publish any more")
    for line, what in {"os.replace(a, b)": "os.replace", "a.write_bytes(b)": "write_bytes", "a.unlink()": "unlink", "open(a, 'ab')": "open", "a.open(mode='r+b')": "open", "shutil.rmtree(a)": "shutil.rmtree", "a.replace(b)": "replace", "a.replace(target=b)": "replace", "open(a, b)": "open", "a.open(b)": "open", "open(a, mode=b)": "open", "io.open(a, 'w')": "open", "from os import remove": "os.remove"}.items():
        only({"infrastructure/site/way.py": f"import io\nimport os\nimport shutil\n\n\ndef f(a, b):\n    {line}\n"}, "way.py:7", f"{what} writes, and crt_ep.infrastructure.site.way is no listed writer")
    clean({"infrastructure/site/way.py": "import gzip\n\n\ndef f(a):\n    a.open('rb')\n    return open(a), 'x'.replace('a', 'b'), a.open(), gzip.open(a), open(a, 'r', encoding='utf-8')\n", "infrastructure/files/changes.py": "import os\n\n\ndef f(a):\n    os.unlink(a)\n"}, writers=listed)
    only({"infrastructure/files/changes.py": "X = 1\n"}, "infrastructure.files.changes writes nothing any more", writers=listed)


def test_an_import_inside_a_function_passes_when_the_table_allows_it():
    clean({"shared/f.py": "", "application/index/scan.py": "def f():\n    from ...shared import f\n    return f\n"})


def test_an_edge_outside_the_table():
    scan = {"application/index/scan.py": ""}
    only({"shared/f.py": "from ..application.index import scan\n", **scan}, "f.py:1", "(shared) may not import crt_ep.application.index.scan")
    only({"shared/f.py": "def g():\n    import crt_ep.application.index.scan\n", **scan}, "f.py:2", "may not import crt_ep.application.index.scan")
    only({"shared/f.py": "from ..domain.schema import identity\n", "domain/schema/identity.py": ""}, "(shared) may not import crt_ep.domain.schema.identity")
    only({"domain/schema/d.py": "from ...application.index import scan\n", **scan}, "(domain.schema) may not import crt_ep.application.index.scan")
    only({"domain/schema/d.py": "from ...infrastructure.files import raw\n", "infrastructure/files/raw.py": ""}, "(domain.schema) may not import crt_ep.infrastructure.files.raw")
    only({"application/index/scan.py": "from ...infrastructure.index import store\n", "infrastructure/index/store.py": ""}, "(application.index) may not import crt_ep.infrastructure.index.store")
    only({"application/index/build.py": "from ...interfaces import cli\n", "interfaces/cli/__init__.py": ""}, "(application.index) may not import crt_ep.interfaces.cli")
    only({"application/ports/p.py": "from ..index import scan\n", **scan}, "(application.ports) may not import crt_ep.application.index.scan")
    only({"infrastructure/index/store.py": "from ...application.index import scan\n", **scan}, "(infrastructure.index) may not import crt_ep.application.index.scan")
    only({"infrastructure/index/store.py": "from ... import interfaces\n"}, "(infrastructure.index) may not import crt_ep.interfaces")
    only({"gates/lint.py": "from ..shared import f\n", "shared/f.py": ""}, "(gates) may not import")
    only({"infrastructure/index/scan.py": "import importlib\nimportlib.import_module('crt_ep.infrastructure.site.sql')\n", "infrastructure/site/sql.py": ""},
         "scan.py:2", "may not import crt_ep.infrastructure.site.sql")


def test_a_folder_nobody_named_yet_is_alone():
    for one, two in (("infrastructure/cloud", "infrastructure/site"), ("infrastructure/site", "infrastructure/cloud"), ("infrastructure/index", "infrastructure/files"),
                     ("domain/gadget", "domain/widget"), ("domain/schema", "domain/gadget"), ("infrastructure/files/gadget", "infrastructure/files/widget")):
        up = "." * (one.count("/") + 2)
        source, target = one.replace("/", "."), two.replace("/", ".")
        only({f"{one}/a.py": f"from {up}{target} import b\n", f"{two}/b.py": ""}, "a.py:1", f"({source}) may not import crt_ep.{target}.b")
    only({"infrastructure/files/schema.py": "from .object import read\n", "infrastructure/files/object/read.py": ""},
         "(infrastructure.files) may not import crt_ep.infrastructure.files.object.read")
    only({"infrastructure/files/object/a.py": "from ...site import sql\n", "infrastructure/site/sql.py": ""}, "(infrastructure.files.object) may not import crt_ep.infrastructure.site.sql")
    only({"infrastructure/site/a.py": "from ..files.object import read\n", "infrastructure/files/object/read.py": ""}, "may not import crt_ep.infrastructure.files.object.read")


def test_a_file_reader_sees_the_common_ground_and_its_own_kind():
    kinds = {f"domain/{name}/m.py": "" for name in ("schema", "package", "expressions", "csharp", "object", "sqlscript")}
    ground = "from ..{0}domain.schema import m\nfrom ..{0}domain.package import m as p\nfrom ..{0}domain.expressions import m as e\nfrom ..{0}domain.csharp import m as c\n"
    clean(kinds | {"infrastructure/files/a.py": ground.format("."), "infrastructure/files/gadget/a.py": ground.format(".."), "infrastructure/files/sqlscript/a.py": ground.format("..")
                   + "from ....domain.sqlscript import m as own\n"})
    for folder, dots, kind in (("infrastructure/files", "...", "sqlscript"), ("infrastructure/files/sqlscript", "....", "object"), ("infrastructure/files/object", "....", "sqlscript"),
                               ("infrastructure/files/object", "....", "object")):  # the last one: a kind without a line of its own sees no kind, its own neither
        only(kinds | {f"{folder}/a.py": f"from {dots}domain.{kind} import m\n"}, f"({folder.replace('/', '.')}) may not import crt_ep.domain.{kind}.m")


def test_a_context_of_the_use_cases_does_not_import_another():
    other = {"application/knowledge/b.py": ""}
    only({**other, "application/index/a.py": "from ..knowledge import b\n"}, "(application.index) may not import crt_ep.application.knowledge.b")
    only({"application/knowledge/__init__.py": "", "application/index/a.py": "def f():\n    from crt_ep.application import knowledge\n"}, "a.py:2", "(application.index) may not import crt_ep.application.knowledge")
    only({**other, "application/saving.py": "from .knowledge import b\n"}, "(application) may not import crt_ep.application.knowledge.b")
    only({"application/saving.py": "", "application/ports/p.py": "from .. import saving\n"}, "(application.ports) may not import crt_ep.application.saving")
    clean({"application/saving.py": "from .ports import p\n", "application/ports/p.py": "", "application/index/a.py": "from .. import saving\nfrom ..ports import p\nfrom . import c\n", "application/index/c.py": ""})


def test_the_doors_do_not_import_each_other():
    doors = {"interfaces/cli/main.py": "", "interfaces/mcp/server.py": "", "interfaces/start.py": "", "interfaces/text/table.py": "", "infrastructure/files/raw.py": ""}
    only({**doors, "interfaces/cli/a.py": "from ..mcp import server\n"}, "(interfaces.cli) may not import crt_ep.interfaces.mcp.server")
    only({**doors, "interfaces/mcp/a.py": "def f():\n    from ..cli import main\n"}, "a.py:2", "(interfaces.mcp) may not import crt_ep.interfaces.cli.main")
    only({**doors, "interfaces/text/a.py": "from ...infrastructure.files import raw\n"}, "(interfaces.text) may not import crt_ep.infrastructure.files.raw")
    only({**doors, "interfaces/text/a.py": "from .. import start\n"}, "(interfaces.text) may not import crt_ep.interfaces.start")
    only({**doors, "interfaces/a.py": "from .cli import main\n"}, "(interfaces) may not import crt_ep.interfaces.cli.main")
    shared = "from .. import start\nfrom ..text import table\nfrom ...infrastructure.files import raw\n"
    clean({**doors, "interfaces/a.py": "from .text import table\n", "interfaces/cli/a.py": shared, "interfaces/mcp/a.py": shared, "interfaces/text/a.py": "from ...application.index import read\n", "application/index/read.py": ""})


def test_a_line_for_one_folder_goes_before_the_pattern():
    files = {"domain/object/a.py": "from ..package import b\n", "domain/package/b.py": ""}
    clean(files)
    only(files, "(domain.object) may not import crt_ep.domain.package.b", layers=CONFIG["layers"] | {"domain.object": ["shared"]})


def test_a_reexport_does_not_hide_the_edge():
    files = {"application/index/read.py": "class Answer: ...\n", "application/ports/store.py": "from ..index.read import Answer\n"}
    only({**files, "infrastructure/site/site_pass.py": "from ...application.ports.store import Answer\n"}, "site_pass.py:1", "may not import crt_ep.application.index.read", layers=PORTS_SEE_USE_CASES)
    files = {"application/queries/text.py": "class Answer: ...\n", "application/ports/store.py": "from ..queries.text import Answer\n"}
    only({**files, "infrastructure/site/site_pass.py": "from ...application.ports import store\nX = store.Answer\n"}, "site_pass.py:2", "may not import crt_ep.application.queries.text",
         layers=PORTS_SEE_USE_CASES)


def test_a_module_outside_the_table_and_an_init_above_the_layers():
    only({"delivery/push.py": ""}, "push.py:1", "crt_ep.delivery.push is in no layer")
    only({"delivery/__init__.py": ""}, "crt_ep.delivery is in no layer")
    only({"domain/helpers.py": ""}, "crt_ep.domain.helpers is in no layer")
    only({"infrastructure/helpers.py": ""}, "crt_ep.infrastructure.helpers is in no layer")
    only({"infrastructure/__init__.py": "from .files import f\n", "infrastructure/files/f.py": ""}, "crt_ep.infrastructure (no layer) may not import")
    only({"domain/__init__.py": "import crt_ep.infrastructure\n"}, "crt_ep.domain (no layer) may not import crt_ep.infrastructure")


def test_a_module_that_does_not_exist():
    only({"application/index/scan.py": "from .stor import x\n"}, "scan.py:1", "crt_ep.application.index.stor.x: no such module")
    only({"application/index/scan.py": "from .....far import x\n"}, "no such module")


def test_a_module_cycle_inside_a_layer_through_a_function():
    only({"application/index/a.py": "from . import b\n", "application/index/b.py": "def f():\n    from . import a\n    return a\n"},
         "cycle between modules", "a.py:1: crt_ep.application.index.a imports crt_ep.application.index.b", "b.py:2: crt_ep.application.index.b imports crt_ep.application.index.a")


def test_a_folder_cycle_without_a_module_cycle():
    init = {"application/index/one/__init__.py": "", "application/index/two/__init__.py": ""}
    only({**init, "application/index/one/a.py": "from ..two import b\n", "application/index/one/c.py": "", "application/index/two/b.py": "", "application/index/two/d.py": "def f():\n    from ..one import c\n"},
         "cycle between folders, 2 in the group: crt_ep.application.index.one, crt_ep.application.index.two", "d.py:2")


def test_the_current_tree_only_through_the_bridge():
    only({"application/index/scan.py": "def f():\n    from creatio_schemas.workspace import Workspace\n"}, "scan.py:2", "may be imported only by crt_ep.infrastructure.legacy.kinds")
    only({"shared/f.py": "import creatio_schemas\n"}, "imported only by crt_ep.infrastructure.legacy.kinds")
    clean({"infrastructure/legacy/kinds.py": "from creatio_schemas.describe.core import open_item\n"})


def test_an_import_function_is_called_with_a_literal_name_where_it_is_named():
    ways = ("imp = __import__\nX = imp('creatio_schemas')\n", "def f(load=__import__): ...\n", "X = [*map(__import__, ['creatio_schemas'])]\n", "X = __import__('creatio_' + 'schemas')\n",
            "X = __import__.__call__('creatio_schemas')\n", "import builtins\nimp = builtins.__import__\n", "import importlib\nload = importlib.import_module\n",
            "from importlib import import_module\nload = import_module\n", "import importlib\ndef f(name):\n    return importlib.import_module(name)\n")
    words = "an import of a computed name, or an import function under another name"
    for text in ways:
        for path in ("infrastructure/index/a.py", "infrastructure/legacy/kinds.py", "interfaces/cli/a.py", "gates/a.py"):
            only({path: text}, "a.py:" if path.endswith("a.py") else "kinds.py:", words)
        found({"domain/schema/a.py": text}, words)
    for text in ("from .load import load\nX = load('creatio_schemas')\n", "from . import load\nX = load.importlib.import_module('creatio_schemas')\n"):
        found({"infrastructure/index/load.py": "import importlib\nfrom importlib import import_module as load\n", "infrastructure/index/a.py": text}, "a.py:", words)
    clean({"shared/f.py": "", "infrastructure/index/a.py": "import importlib\nX = importlib.import_module('crt_ep.shared.f'), __import__('json')\n", "domain/schema/a.py": "X = __import__('json')\n"})


def test_a_package_outside_the_standard_library():
    only({"shared/f.py": "try:\n    from orjson import loads\nexcept ImportError:\n    from json import loads\n"}, "f.py:2", "orjson is not in the standard library")


def test_a_package_from_outside_belongs_to_the_folders_the_table_names():
    door = {"interfaces/mcp/server.py": "from mcp.types import Tool\n"}
    outside = {"mcp": ["interfaces.mcp"]}
    only(door, "server.py:1", "mcp is not in the standard library")
    clean(door, outside=outside)
    clean({"interfaces/mcp/tools/a.py": "def f():\n    import mcp.server\n"}, outside=outside)
    for name in ("interfaces/cli/a.py", "interfaces/a.py", "interfaces/mcp_two/a.py", "infrastructure/site/a.py"):
        only({**door, name: "import mcp\n"}, "a.py:1", "mcp is not in the standard library", outside=outside)
    only({"interfaces/mcp/server.py": "import mcp\nimport mcp_types\n"}, "server.py:2", "mcp_types is not in the standard library", outside=outside)
    only({}, "nothing in crt_ep.interfaces.mcp imports mcp any more", outside=outside)
    only(door, "nothing in crt_ep.interfaces.cli imports mcp any more", outside={"mcp": ["interfaces.mcp", "interfaces.cli"]})
    only({"interfaces/mcp/server.py": "import creatio_schemas\n"}, "may be imported only by crt_ep.infrastructure.legacy.kinds", outside={"creatio_schemas": ["interfaces.mcp"]})
    files = {"mcp": ["infrastructure.files"]}  # a folder that others may import
    given = {"infrastructure/files/a.py": "import mcp\nfrom mcp.types import Tool as T\ndef own(): return mcp\n"}
    clean({**given, "infrastructure/files/b.py": "from .a import mcp\n", "interfaces/cli/a.py": "from ...infrastructure.files.a import own\n"}, outside=files)
    for text in ("from ...infrastructure.files.a import mcp\n", "from ...infrastructure.files.a import T\n", "from ...infrastructure.files import a\nX = a.mcp\n"):
        only({**given, "interfaces/cli/a.py": text}, "a.py:", "it may not leave infrastructure.files", outside=files)
    only({"shared/a.py": "import mcp\n"}, "mcp is allowed in shared, and the layer shared is pure", outside={"mcp": ["shared"]})
    only({"interfaces/text/a.py": "import mcp\n"}, "the layer interfaces.text is pure", outside={"mcp": ["interfaces"]})


def test_an_edit_of_the_import_path():
    for text in ("import sys\nsys.path.insert(0, 'x')\n", "import sys as s\ns.path += ['x']\n", "from sys import path\n", "import sys\nmine = sys.path\n",
                 "import site\nsite.addsitedir('x')\n"):
        only({"infrastructure/site/sql.py": text}, "sys.path")
    clean({"infrastructure/site/sql.py": "import sys\nX = sys.platform, sys.path_hooks\n"})
    clean({"infrastructure/legacy/kinds.py": "import sys\nsys.path.append('x')\n"})
    for text in ("import sys\nsys.path.insert(0, 'x')\n", "import sys\nsys.path += ['x']\n", "from sys import path\n", "import site\nsite.addsitedir('x')\n"):
        only({"infrastructure/legacy/kinds.py": text}, "sys.path")
    only({"infrastructure/legacy/kinds.py": "import sys\nX = sys.modules\n"}, "sys.modules")


def test_a_private_name_of_another_folder():
    target = {"shared/f.py": "_x = 1\n__version__ = 1\n", "shared/_inner.py": "y = 1\n"}
    only({**target, "application/index/scan.py": "from ...shared.f import _x\n"}, "scan.py:1", "_x is private to crt_ep.shared")
    only({**target, "application/index/scan.py": "from ...shared import f as files\n\ndef g():\n    return files._x\n"}, "scan.py:4", "_x is private")
    only({**target, "application/index/scan.py": "from ...shared._inner import y\n"}, "_inner is private to crt_ep.shared")
    clean({**target, "shared/g.py": "from .f import _x\nfrom ._inner import y\n", "application/index/scan.py": "from ...shared.f import __version__\n"})


def test_mutable_module_state_needs_an_owner():
    states = {"_CACHE = {}\n": "_CACHE", "X: list = list()\n": "X", "if True:\n    X = set()\n": "X", "class C:\n    seen = []\n": "C.seen",
              "from collections import defaultdict as d\nX = d(list)\n": "X", "import functools\n\n@functools.lru_cache(maxsize=None)\ndef f(): ...\n": "f",
              "from functools import cache\n\nclass C:\n    @cache\n    def f(self): ...\n": "C.f", "X = {1: 2}\n\ndef f():\n    X[1] = 3\n": "X",
              "X = {1: [2]}\n\ndef f():\n    X[1].append(3)\n": "X", "X = [1]\n\ndef f():\n    del X[0]\n": "X", "X = 1\n\ndef f():\n    global X\n    X = 2\n": "X",
              "class C:\n    n = 0\n\ndef f():\n    C.n += 1\n": "C.n"}
    for text, name in states.items():
        only({"application/index/scan.py": text}, f"mutable module state application.index.scan:{name} has no owner")
        clean({"application/index/scan.py": text}, state_owners={f"application.index.scan:{name}": "the coordinator, dropped at every refresh"})
        only({"application/index/scan.py": text}, "has no owner", state_owners={f"application.index.scan:{name}": ""})
    only({}, "the owner of application.index.scan:_GONE owns nothing", state_owners={"application.index.scan:_GONE": "nobody"})


def test_state_written_from_another_module():
    table = {"application/index/store.py": "KINDS = {1: 2}\n"}
    only({**table, "application/index/scan.py": "from .store import KINDS\nKINDS[2] = 3\n"}, "scan.py:2", "written by another module", "application.index.store:KINDS")
    only({**table, "application/index/scan.py": "from . import store\n\ndef f():\n    store.KINDS = {}\n"}, "scan.py:4", "application.index.store:KINDS")


def test_a_container_made_any_way_is_state_when_it_is_written():
    for made in ("{k: v for k, v in ()}", "[x for x in ()]", "{x for x in ()}", "dict.fromkeys([])", "dict.fromkeys('ab', 0)", "[0] * 8", "8 * [None]", "[1] + [2]"):
        write = {"{x": "CACHE.add(1)", "[x": "CACHE.append(1)"}.get(made[:2], "CACHE[0] = 1")
        only({"application/index/store.py": f"CACHE = {made}\n\ndef f():\n    {write}\n"}, "store.py:4", "application.index.store:CACHE", "written by a function")
        only({"application/index/store.py": f"class C:\n    CACHE = {made}\n\ndef f():\n    C.{write}\n"}, "store.py:5", "application.index.store:C.CACHE")
        only({"application/index/store.py": f"CACHE = {made}\n", "application/index/scan.py": f"from .store import CACHE\n{write}\n"}, "scan.py:2", "application.index.store:CACHE", "written by another module")
        clean({"application/index/store.py": f"CACHE = {made}\n"})  # filled and never written: a constant


def test_a_constant_a_local_name_and_a_method_are_no_state():
    clean({"application/index/scan.py": "X = {1: 2}\nX.update({3: 4})\nY = (1, 2)\nZ = frozenset()\n\nclass C:\n    X[5] = 6\n    def add(self): ...\n\ndef f(x):\n    x[1] = 2\n    y = []\n"
                            "    y.append(1)\n    C.add(1)\n    return y\n"})


# ---------- the sources of the first review (T01-gemini.md), by finding ----------

SECRET = {"shared/f.py": "_secret = 1\ndef _dec(fn): return fn\n"}


def test_review_1_a_loop_variable_or_a_parameter_does_not_hide_an_import():
    path = "an edit of sys.path"
    for text in ("import sys\ndef f():\n    _ = [sys for sys in ()]\n    sys.path.append('/evil')\n", "import sys\ndef g(sys=sys.path):\n    sys.append('/evil')\n",
                 "def f(sys=None):\n    import sys\n    sys.path.append('/evil')\n"):
        found({"infrastructure/site/sql.py": text}, path)
    found({"shared/f.py": "", "infrastructure/site/sql.py": "import sys\ndef g(x=sys.path):\n    from ...shared import f as sys\n    return sys\n"}, path)
    call = "importlib.import_module('creatio_schemas')"
    for text in (f"import importlib\ndef f():\n    _ = [importlib for importlib in ()]\n    return {call}\n", f"import importlib\ndef g(importlib={call}):\n    return importlib\n",
                 f"def f():\n    import importlib\n    importlib = importlib\n    return {call}\n"):
        found({"application/index/scan.py": text}, "creatio_schemas may be imported only by")
    found({"application/index/scan.py": "import importlib\ndef f():\n    _ = [importlib for importlib in ()]\n    return importlib.import_module('crt_ep.infrastructure.site.sql')\n", "infrastructure/site/sql.py": ""},
          "may not import crt_ep.infrastructure.site.sql")


def test_review_1_a_private_name_and_a_state_behind_a_loop_variable():
    start = "from ...shared import f\n"
    found({**SECRET, "application/index/scan.py": start + "def g(items):\n    xs = [f for f in items]\n    return f._secret\n"}, "scan.py:4", "_secret is private")
    found({**SECRET, "application/index/scan.py": start + "def g(f=f._secret):\n    return f\n"}, "scan.py:2", "_secret is private")
    found({**SECRET, "application/index/scan.py": start + "@f._dec\ndef h(f):\n    return f\n"}, "scan.py:2", "_dec is private")
    found({"application/index/scan.py": "CACHE = {'a': 1}\ndef g(items):\n    xs = [CACHE for CACHE in items]\n    CACHE['b'] = 2\n"}, "scan.py:4", "application.index.scan:CACHE")


def test_review_2_an_import_inside_a_function_stays_in_it():
    clean({"application/index/read.py": "def parse():\n    return 1\n",
           "application/ports/store.py": "def _debug():\n    from ..index.read import parse\n    return parse()\n\nparse = 1\n",
           "infrastructure/site/site_pass.py": "from ...application.ports.store import parse\n"}, layers=PORTS_SEE_USE_CASES)
    clean({"shared/f.py": "_x = 1\n", "application/index/scan.py": "def helper():\n    from ...shared import f as obj\n    return obj\n\nclass Thing:\n    _x = 1\n\n"
                                                           "obj = Thing()\n\ndef use_it():\n    return obj._x\n"})


def test_review_3_a_field_and_a_method_are_no_module_names():
    clean({"application/index/scan.py": "from dataclasses import dataclass\n\n@dataclass(frozen=True)\nclass Entry:\n    items: tuple[str, ...] = ()\n\ndef parse(raw):\n"
                            "    match raw:\n        case {'items': items}:\n            items.append('x')\n"})
    clean({"application/index/scan.py": "class Node:\n    err = None\n\ndef run():\n    try:\n        pass\n    except Exception as err:\n        err.args = ()\n"})
    only({"application/index/scan.py": "class Table:\n    def rows(self):\n        return []\n\nrows = [1]\n\ndef add_row(x):\n    rows.append(x)\n"}, "scan.py:8", "application.index.scan:rows")


def test_review_3_adding_in_place_is_a_write():
    store = {"application/index/store.py": "ITEMS = [1]\nTABLE = {'a': 1}\n"}
    errors, _ = check({**store, "application/index/scan.py": "from .store import ITEMS, TABLE\nITEMS += [2]\nTABLE |= {'b': 2}\n"})
    assert ["scan.py:2" in errors[0] and "application.index.store:ITEMS" in errors[0], "scan.py:3" in errors[1] and "application.index.store:TABLE" in errors[1], len(errors)] == [True, True, 2], errors
    only({**store, "application/index/scan.py": "def f():\n    from .store import ITEMS\n    ITEMS += [2]\n"}, "scan.py:3", "application.index.store:ITEMS")
    clean({"application/index/scan.py": "n = 1\n\ndef f():\n    n = 0\n    n += 1\n    return n\n"})


def test_review_4_a_literal_name_is_judged_whatever_the_other_arguments_are():
    for text in ("import importlib\ndef f(pkg):\n    return importlib.import_module('creatio_schemas', pkg)\n",
                 "def f(names):\n    return __import__('creatio_schemas', None, None, names)\n"):
        found({"application/index/scan.py": text}, "creatio_schemas may be imported only by")
    found({"application/index/scan.py": "__import__('crt_ep.infrastructure.site', fromlist=123)\n", "infrastructure/site/__init__.py": ""}, "may not import crt_ep.infrastructure.site")


def test_review_5_nothing_the_bridge_imported_leaves_it():
    bridge = {"infrastructure/legacy/kinds.py": "import creatio_schemas\nfrom creatio_schemas.workspace import Workspace\nfrom ...shared import f\n\ndef build(): ...\n",
              "shared/f.py": ""}
    beside = "infrastructure/legacy/scan.py"
    clean({**bridge, beside: "from .kinds import build\nfrom . import kinds\nX = kinds.build\n"})
    for name in ("Workspace", "creatio_schemas", "f"):
        only({**bridge, beside: f"from .kinds import {name}\n"}, "scan.py:1", f"kinds.{name} is only imported by crt_ep.infrastructure.legacy.kinds")
    only({**bridge, beside: "from . import kinds\nX = kinds.creatio_schemas.workspace\n"}, "scan.py:2", "may not leave it")
    only({**bridge, "infrastructure/legacy/__init__.py": "from . import kinds as old\n", beside: "from crt_ep.infrastructure import legacy\nX = legacy.old.Workspace\n"}, "scan.py:2", "may not leave it")
    only({**bridge, "interfaces/start.py": "from ..infrastructure.legacy.kinds import Workspace\n"}, "start.py:1", "may not leave it")


def test_review_6_a_star_import_is_an_error():
    read = {"application/index/read.py": "class Answer: pass\n"}
    found({"infrastructure/site/sql.py": "from sys import *\npath.append('/evil')\n"}, "sql.py:1", "import *")
    found({"application/index/scan.py": "from importlib import *\nimport_module('creatio_schemas')\n"}, "scan.py:1", "import *")
    found({**read, "application/index/store.py": "from .read import *\n", "infrastructure/site/site_pass.py": "from ...application.index.store import Answer\n"}, "store.py:1", "import *")
    found({**read, "application/index/store.py": "from .read import Answer\n", "infrastructure/site/site_pass.py": "from ...application.index.store import *\n"}, "site_pass.py:1", "import *")


def test_review_7_a_folder_may_show_a_private_thing_under_a_public_name():
    base = {"shared/_impl.py": "def read_text():\n    return ''\n\ndef _x(): ...\n", "shared/__init__.py": "from ._impl import read_text\nfrom . import _impl as impl\n"}
    clean({**base, "application/index/scan.py": "from ...shared import read_text\n"})
    only({**base, "application/index/scan.py": "from ... import shared\nX = shared.impl._x\n"}, "scan.py:2", "_x is private")


def test_review_8_a_script_block_is_no_state_and_a_bounded_or_unpacked_container_is():
    clean({"application/index/scan.py": "if __name__ == '__main__':\n    seen = []\n    seen.append(1)\n"})
    only({"application/index/scan.py": "if __name__ == '__main__':\n    pass\nelse:\n    seen = []\n"}, "scan.py:4", "application.index.scan:seen")
    only({"application/index/scan.py": "from collections import deque\nCACHE = deque(maxlen=100)\n"}, "application.index.scan:CACHE")
    clean({"application/index/scan.py": "from collections import deque\nLAST = deque([1], maxlen=100)\nTABLE = dict(a=1)\n"})
    errors, _ = check({"application/index/scan.py": "CACHE, SEEN = {}, set()\n"})
    assert len(errors) == 2 and "application.index.scan:CACHE" in errors[0] and "application.index.scan:SEEN" in errors[1], errors


def test_review_9_a_nul_byte_is_reported_with_the_file():
    only({"application/index/scan.py": "X = 1\x00\n"}, "scan.py:1", "null bytes")


# ---------- the sources of the second review (T01-gemini-2.md) ----------

def test_second_review_sys_modules_is_a_way_round_the_imports():
    words = "sys.modules is a way round the imports"
    only({"infrastructure/index/a.py": "from . import b\n", "infrastructure/index/b.py": "import sys\ndef f():\n    return sys.modules['crt_ep.infrastructure.index.a']\n"}, "b.py:3", words)
    only({"infrastructure/legacy/kinds.py": "import creatio_schemas\n", "infrastructure/index/scan.py": "import sys\ncs = sys.modules['creatio_schemas']\n"}, "scan.py:2", words)
    only({"infrastructure/index/scan.py": "from sys import modules\n"}, "scan.py:1", words)


def test_second_review_maxlen_bounds_a_deque_only():
    clean({"application/index/scan.py": "CONF = dict(maxlen=10)\n"})


def test_second_review_a_list_of_the_script_block_is_no_module_name():
    script = "if __name__ == '__main__':\n    seen = []\n    def run():\n        seen.append(1)\n"
    clean({"application/index/scan.py": script})
    only({"application/index/scan.py": "seen = [1]\n" + script}, "scan.py:5", "application.index.scan:seen")


# ---------- purity, exceptions, the config (S75-T02) ----------

def test_a_pure_layer_may_compute():
    text = ("from __future__ import annotations\nimport collections.abc\nimport json\nimport re\nfrom dataclasses import dataclass, replace\nfrom difflib import SequenceMatcher\n"
            "from io import StringIO\nfrom typing import Protocol\n\n@dataclass(frozen=True)\nclass Step:\n    input: str = ''\n\nclass Book:\n    def open(self): ...\n    def print(self): ...\n\ndef f(book):\n    book.open()\n    return json.loads(re.sub('a', 'b', 'c'))\n")
    clean({"shared/f.py": text, "domain/object/column.py": text, "application/index/f.py": text})


def test_a_pure_layer_does_not_reach_the_outside():
    ways = {"import os\n": (1, "os"), "import os.path\n": (1, "os.path"), "import os\n\nX = os.getcwd()\n": (1, "os"), "from pathlib import Path\n": (1, "pathlib.Path"), "def f():\n    import sqlite3 as db\n    return db\n": (2, "sqlite3"),
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from pathlib import Path\n": (3, "pathlib.Path"), "from io import StringIO, BytesIO\n": (1, "io.BytesIO"),
            "X = __import__('subprocess')\n": (1, "subprocess"), "from xml.etree import ElementTree\n": (1, "xml.etree.ElementTree"), "import collections, glob\n": (1, "glob"),
            "def f(p):\n    with open(p) as file:\n        return file\n": (2, "open"), "def f():\n    print('x')\n": (2, "print"), "X = input()\n": (1, "input"), "def f():\n    breakpoint()\n": (2, "breakpoint"),
            "def f(out=print):\n    out('x')\n": (1, "print"), "def f():\n    return eval(\"open('x')\")\n": (2, "eval"), "X = 1\nexec('import os')\n": (2, "exec"),
            "run = exec\n": (1, "exec"), "X = compile('1', 'x', 'eval')\n": (1, "compile"), "def f(p):\n    return __builtins__['open'](p)\n": (2, "__builtins__"),
            "X = __builtins__.open\n": (1, "__builtins__")}
    ways |= {f"import {name}\n": (1, name) for name in ("urllib.request", "http.client", "socket", "shutil", "tempfile", "io", "sys", "time", "logging")}
    for text, (line, name) in ways.items():
        for path in ("shared/f.py", "domain/object/column.py", "application/index/f.py", "application/ports/f.py", "application/f.py", "interfaces/text/f.py"):
            only({path: text}, f"{Path(path).name}:{line}: {name} ", "this layer is pure")
            clean({"infrastructure/files/f.py": text, "interfaces/cli/f.py": text})


def test_the_common_ground_of_the_kinds_has_one_direction():
    files = {f"domain/{name}/m.py": "" for name in ("schema", "package", "expressions", "csharp", "object")}
    for source, targets in {"schema": ("package", "expressions", "csharp", "object"), "package": ("expressions", "csharp", "object"),
                            "expressions": ("package", "csharp", "object"), "csharp": ("schema", "package", "expressions", "object")}.items():
        for target in targets:
            only(files | {f"domain/{source}/m.py": f"from ..{target} import m\n"}, f"(domain.{source}) may not import crt_ep.domain.{target}.m")


def test_a_pure_layer_reads_no_clock_and_makes_no_identifier():
    ways = {"import uuid\nX = uuid.uuid4()\n": "uuid.uuid4", "from uuid import uuid4 as u\nX = u()\n": "uuid.uuid4", "import uuid as ids\ndef f(make=ids.uuid7):\n    return make()\n": "uuid.uuid7",
            "from datetime import datetime\ndef f():\n    return datetime.now()\n": "datetime.datetime.now", "from datetime import datetime as D\nX = D.today()\n": "datetime.datetime.today",
            "import datetime as d\nX = d.date.today()\n": "datetime.date.today", "from datetime import datetime\nX = datetime.fromtimestamp(1)\n": "datetime.datetime.fromtimestamp",
            "from datetime import datetime\nX = datetime.utcnow()\n": "datetime.datetime.utcnow"}
    ways |= {f"from uuid import {name}\n": f"uuid.{name}" for name in ("uuid1", "uuid6", "uuid8")}
    ways |= {"import uuid\nX = uuid.getnode()\n": "uuid.getnode", "from datetime import datetime\nX = datetime.utcfromtimestamp(0)\n": "datetime.datetime.utcfromtimestamp",
             "import contextlib\ndef f():\n    return contextlib.chdir('.')\n": "contextlib.chdir", "from contextlib import redirect_stdout as to\n": "contextlib.redirect_stdout",
             "import contextlib as c\nX = c.redirect_stderr\n": "contextlib.redirect_stderr"}
    for text, name in ways.items():
        for path in ("shared/f.py", "domain/object/column.py", "application/index/f.py", "interfaces/text/f.py"):
            only({path: text}, f"{name} reads the clock or makes an identifier")
        clean({"infrastructure/files/f.py": text, "interfaces/cli/f.py": text})
    clean({"domain/object/column.py": "import uuid\nfrom datetime import datetime\nX = uuid.UUID(int=1), datetime.fromisoformat('2026-01-01'), datetime(2026, 1, 1)\n"})
    errors, _ = check({"shared/f.py": "from uuid import uuid4 as fresh\n", "domain/schema/a.py": "from ...shared.f import fresh\n"})
    assert len(errors) == 2 and any("a.py:1: uuid.uuid4 reads" in error for error in errors), errors


def test_a_reexport_does_not_hide_what_a_pure_layer_uses():
    files = {"shared/f.py": "import os\nfrom pathlib import Path as Place\n", "domain/schema/a.py": "from ...shared.f import Place\n",
             "domain/schema/b.py": "from ...shared import f\nX = f.os.getcwd()\n"}
    errors, _ = check(files)
    assert len(errors) == 4, errors
    found(files, "a.py:1: pathlib.Path is not on the list")
    found(files, "b.py:2: os.getcwd is not on the list")


def test_an_exception_opens_one_edge_and_names_the_card_that_removes_it():
    files = {"infrastructure/index/copy.py": "from ..files import raw\n", "infrastructure/files/raw.py": ""}
    entry = {"from": "infrastructure.index.copy", "to": "infrastructure.files.raw", "until": "S72-T04"}
    clean(files, exceptions=[entry])
    only({**files, "infrastructure/index/other.py": "from ..files import raw\n"}, "other.py:1", "may not import", exceptions=[entry])
    only({**files, "infrastructure/index/copy.py": "from ..files import raw, more\n", "infrastructure/files/more.py": ""}, "may not import crt_ep.infrastructure.files.more", exceptions=[entry])
    for nothing in ("", "   ", None):
        only(files, "names no card", exceptions=[entry | {"until": nothing}])
    allowed = {"infrastructure/index/copy.py": "from ...shared import f\n", "shared/f.py": ""}
    only(allowed, "no import needs the exception", exceptions=[entry | {"to": "shared.f"}])
    only({}, "no import needs the exception crt_ep.infrastructure.index.copy -> crt_ep.infrastructure.files.raw", exceptions=[entry])


def test_a_pure_layer_that_does_not_exist_is_an_error_of_the_config():
    only({}, "kit-architecture.json", "the pure layer domian does not exist", pure=CONFIG["pure"] | {"layers": ["shared", "domian"]})


# ---------- the command ----------


def test_a_broken_file_is_an_error_with_its_name():
    only({"application/index/scan.py": "def f(:\n"}, "scan.py:1", "invalid syntax")
    only({"application/index/store.py": "", "application/index/store/__init__.py": ""}, "a second file for the module crt_ep.application.index.store")
    with tempfile.TemporaryDirectory() as temp:
        assert "no Python file" in kit_architecture.check(Path(temp), CONFIG)[0][0]


def test_size_is_a_warning_and_no_error():
    long = "def f():\n" + "    x = 1\n" * 149
    wide = "class C:\n    def f(self, a, b, c, d, e, g, h, *i{}): ...\n"
    many = "def f(x):\n" + "    if x: ...\n" * 15
    clean({"application/index/scan.py": long, "application/index/read.py": wide.format(""), "application/index/store.py": many})
    for text, word in ((long + "    x = 1\n", "151 lines, over 150"), (wide.format(", j"), "9 parameters, over 8"),
                       (many + "    for y in x: ...\n", "16 branches, over 15")):
        errors, warnings = check({"application/index/scan.py": text})
        assert not errors and len(warnings) == 1 and word in warnings[0], (errors, warnings)


def test_the_command_fails_on_an_error_and_passes_on_a_warning():
    with tempfile.TemporaryDirectory() as temp:
        # The synthetic packages have no implementations to re-export.
        for name in SKELETON:
            marker = Path(temp) / "crt_ep" / name
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
        real = json.loads(kit_architecture.CONFIG.read_text(encoding="utf-8"))
        (Path(temp) / "kit-architecture.json").write_text(json.dumps(real | {"exceptions": [], "state_owners": {}}), encoding="utf-8")
        for name in ["gates/import_graph.py", "gates/kit_architecture.py"]:
            (Path(temp) / "crt_ep" / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(kit_architecture.PACKAGE / name, Path(temp) / "crt_ep" / name)
        (Path(temp) / "crt_ep/interfaces/mcp/server.py").write_text("import mcp\n", encoding="utf-8")  # what the real table allows from outside
        for text, code, last in (("X = 1\ndef f(a, b, c, d, e, g, h, i, j): ...\n", 0, "0 errors, 1 warnings"), ("import sys\nsys.path.pop()\n", 1, "1 errors, 0 warnings")):
            (Path(temp) / "crt_ep" / "interfaces" / "planted.py").write_text(text, encoding="utf-8")
            done = subprocess.run([sys.executable, "-m", "crt_ep.gates.kit_architecture"], cwd=temp, env=dict(os.environ, PYTHONPATH=temp),
                                  capture_output=True, text=True, encoding="utf-8")
            assert "exceptions for first copies: 0" in done.stdout and done.returncode == code and "planted.py:2" in done.stdout and done.stdout.strip().endswith(last), done


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
