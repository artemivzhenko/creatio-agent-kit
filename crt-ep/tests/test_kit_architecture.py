"""Checks for the architecture check, on planted trees judged by the real table:  python tests/test_kit_architecture.py  (crt-ep on PYTHONPATH)"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from crt_ep.gates import kit_architecture

CONFIG = json.loads(kit_architecture.CONFIG.read_text(encoding="utf-8"))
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
    clean({"kernel/algorithms/g.py": "import heapq\n", "kernel/base/f.py": "import os\n", "kernel/formats/t.py": "from ..base.f import a\n",
           "kernel/creatio/s.py": "from ..base import f\nfrom ..formats import t\nfrom ..algorithms import g\n",
           "index/store.py": "from crt_ep.kernel.creatio.s import b\n", "site/sql.py": "from ..kernel.base import f\n",
           "site/site_pass.py": "from ..index import store\nfrom . import sql\nimport crt_ep.kernel.base.f\n",
           "site/platform_install.py": "import crt_ep.index.store\nX = crt_ep.index.store.Y\n"})


def test_an_import_inside_a_function_passes_when_the_table_allows_it():
    clean({"kernel/base/f.py": "", "index/scan.py": "def f():\n    from ..kernel.base import f\n    return f\n"})


def test_an_edge_outside_the_table():
    only({"kernel/base/f.py": "from ...index import scan\n", "index/scan.py": ""}, "f.py:1", "kernel.base", "may not import crt_ep.index.scan")
    only({"kernel/base/f.py": "def g():\n    import crt_ep.index.scan\n", "index/scan.py": ""}, "f.py:2", "may not import crt_ep.index.scan")
    only({"kernel/algorithms/g.py": "from ..base import f\n", "kernel/base/f.py": ""}, "kernel.algorithms", "may not import crt_ep.kernel.base.f")
    only({"kernel/base/f.py": "from ..formats import t\n", "kernel/formats/t.py": ""}, "kernel.base", "may not import")
    only({"kernel/formats/t.py": "from ..creatio import s\n", "kernel/creatio/s.py": ""}, "kernel.formats", "may not import")
    only({"index/scan.py": "from ..site import sql\n", "site/sql.py": ""}, "(index) may not import crt_ep.site.sql")
    only({"site/sql.py": "from ..index import store\n", "index/store.py": ""}, "(site) may not import crt_ep.index.store")
    only({"site/site_pass.py": "from ..index import read\n", "index/read.py": ""}, "(site.site_pass) may not import crt_ep.index.read")
    only({"gates/lint.py": "from ..kernel.base import f\n", "kernel/base/f.py": ""}, "(gates) may not import")
    only({"index/scan.py": "import importlib\nimportlib.import_module('crt_ep.site.sql')\n", "site/sql.py": ""}, "scan.py:2", "may not import crt_ep.site.sql")


def test_a_reexport_does_not_hide_the_edge():
    files = {"index/read.py": "class Answer: ...\n", "index/store.py": "from .read import Answer\n"}
    only({**files, "site/site_pass.py": "from ..index.store import Answer\n"}, "site_pass.py:1", "may not import crt_ep.index.read")
    files = {"index/text.py": "class Answer: ...\n", "index/store.py": "from .text import Answer\n"}
    only({**files, "site/site_pass.py": "from ..index import store\nX = store.Answer\n"}, "site_pass.py:2", "may not import crt_ep.index.text")


def test_a_module_outside_the_table_and_an_init_above_the_layers():
    only({"delivery/push.py": ""}, "push.py:1", "crt_ep.delivery.push is in no layer")
    only({"kernel/helpers.py": ""}, "crt_ep.kernel.helpers is in no layer")
    only({"kernel/__init__.py": "from .base import f\n", "kernel/base/f.py": ""}, "crt_ep.kernel (no layer) may not import")


def test_a_module_that_does_not_exist():
    only({"index/scan.py": "from .stor import x\n"}, "scan.py:1", "crt_ep.index.stor.x: no such module")
    only({"index/scan.py": "from ....far import x\n"}, "no such module")


def test_a_module_cycle_inside_a_layer_through_a_function():
    only({"index/a.py": "from . import b\n", "index/b.py": "def f():\n    from . import a\n    return a\n"},
         "cycle between modules", "a.py:1: crt_ep.index.a imports crt_ep.index.b", "b.py:2: crt_ep.index.b imports crt_ep.index.a")


def test_a_folder_cycle_without_a_module_cycle():
    init = {"index/one/__init__.py": "", "index/two/__init__.py": ""}
    only({**init, "index/one/a.py": "from ..two import b\n", "index/one/c.py": "", "index/two/b.py": "", "index/two/d.py": "def f():\n    from ..one import c\n"},
         "cycle between folders, 2 in the group: crt_ep.index.one, crt_ep.index.two", "d.py:2")


def test_the_current_tree_only_through_the_bridge():
    only({"index/scan.py": "def f():\n    from creatio_schemas.workspace import Workspace\n"}, "scan.py:2", "may be imported only by crt_ep.index.legacy_kinds")
    only({"kernel/base/f.py": "import creatio_schemas\n"}, "imported only by crt_ep.index.legacy_kinds")
    clean({"index/legacy_kinds.py": "from creatio_schemas.describe.core import open_item\n"})


def test_a_package_outside_the_standard_library():
    only({"kernel/base/f.py": "try:\n    from orjson import loads\nexcept ImportError:\n    from json import loads\n"}, "f.py:2", "orjson is not in the standard library")


def test_an_edit_of_the_import_path():
    for text in ("import sys\nsys.path.insert(0, 'x')\n", "import sys as s\ns.path += ['x']\n", "from sys import path\n", "import sys\nmine = sys.path\n",
                 "import site\nsite.addsitedir('x')\n"):
        only({"site/sql.py": text}, "sys.path")
    clean({"site/sql.py": "import sys\nX = sys.platform, sys.path_hooks\n"})


def test_a_private_name_of_another_folder():
    target = {"kernel/base/f.py": "_x = 1\n__version__ = 1\n", "kernel/base/_inner.py": "y = 1\n"}
    only({**target, "index/scan.py": "from ..kernel.base.f import _x\n"}, "scan.py:1", "_x is private to crt_ep.kernel.base")
    only({**target, "index/scan.py": "from ..kernel.base import f as files\n\ndef g():\n    return files._x\n"}, "scan.py:4", "_x is private")
    only({**target, "index/scan.py": "from ..kernel.base._inner import y\n"}, "_inner is private to crt_ep.kernel.base")
    clean({**target, "kernel/base/g.py": "from .f import _x\nfrom ._inner import y\n", "index/scan.py": "from ..kernel.base.f import __version__\n"})


def test_mutable_module_state_needs_an_owner():
    states = {"_CACHE = {}\n": "_CACHE", "X: list = list()\n": "X", "if True:\n    X = set()\n": "X", "class C:\n    seen = []\n": "C.seen",
              "from collections import defaultdict as d\nX = d(list)\n": "X", "import functools\n\n@functools.lru_cache(maxsize=None)\ndef f(): ...\n": "f",
              "from functools import cache\n\nclass C:\n    @cache\n    def f(self): ...\n": "C.f", "X = {1: 2}\n\ndef f():\n    X[1] = 3\n": "X",
              "X = {1: [2]}\n\ndef f():\n    X[1].append(3)\n": "X", "X = [1]\n\ndef f():\n    del X[0]\n": "X", "X = 1\n\ndef f():\n    global X\n    X = 2\n": "X",
              "class C:\n    n = 0\n\ndef f():\n    C.n += 1\n": "C.n"}
    for text, name in states.items():
        only({"index/scan.py": text}, f"mutable module state index.scan:{name} has no owner")
        clean({"index/scan.py": text}, state_owners={f"index.scan:{name}": "the coordinator, dropped at every refresh"})
        only({"index/scan.py": text}, "has no owner", state_owners={f"index.scan:{name}": ""})


def test_state_written_from_another_module():
    table = {"index/store.py": "KINDS = {1: 2}\n"}
    only({**table, "index/scan.py": "from .store import KINDS\nKINDS[2] = 3\n"}, "scan.py:2", "written by another module", "index.store:KINDS")
    only({**table, "index/scan.py": "from . import store\n\ndef f():\n    store.KINDS = {}\n"}, "scan.py:4", "index.store:KINDS")


def test_a_constant_a_local_name_and_a_method_are_no_state():
    clean({"index/scan.py": "X = {1: 2}\nX.update({3: 4})\nY = (1, 2)\nZ = frozenset()\n\nclass C:\n    X[5] = 6\n    def add(self): ...\n\ndef f(x):\n    x[1] = 2\n    y = []\n"
                            "    y.append(1)\n    C.add(1)\n    return y\n"})


# ---------- the sources of the first review (T01-gemini.md), by finding ----------

SECRET = {"kernel/base/f.py": "_secret = 1\ndef _dec(fn): return fn\n"}


def test_review_1_a_loop_variable_or_a_parameter_does_not_hide_an_import():
    path = "an edit of sys.path"
    for text in ("import sys\ndef f():\n    _ = [sys for sys in ()]\n    sys.path.append('/evil')\n", "import sys\ndef g(sys=sys.path):\n    sys.append('/evil')\n",
                 "def f(sys=None):\n    import sys\n    sys.path.append('/evil')\n"):
        found({"site/sql.py": text}, path)
    found({"kernel/base/f.py": "", "site/sql.py": "import sys\ndef g(x=sys.path):\n    from ..kernel.base import f as sys\n    return sys\n"}, path)
    call = "importlib.import_module('creatio_schemas')"
    for text in (f"import importlib\ndef f():\n    _ = [importlib for importlib in ()]\n    return {call}\n", f"import importlib\ndef g(importlib={call}):\n    return importlib\n",
                 f"def f():\n    import importlib\n    importlib = importlib\n    return {call}\n"):
        found({"index/scan.py": text}, "creatio_schemas may be imported only by")
    found({"index/scan.py": "import importlib\ndef f():\n    _ = [importlib for importlib in ()]\n    return importlib.import_module('crt_ep.site.sql')\n", "site/sql.py": ""},
          "may not import crt_ep.site.sql")


def test_review_1_a_private_name_and_a_state_behind_a_loop_variable():
    start = "from ..kernel.base import f\n"
    found({**SECRET, "index/scan.py": start + "def g(items):\n    xs = [f for f in items]\n    return f._secret\n"}, "scan.py:4", "_secret is private")
    found({**SECRET, "index/scan.py": start + "def g(f=f._secret):\n    return f\n"}, "scan.py:2", "_secret is private")
    found({**SECRET, "index/scan.py": start + "@f._dec\ndef h(f):\n    return f\n"}, "scan.py:2", "_dec is private")
    found({"index/scan.py": "CACHE = {'a': 1}\ndef g(items):\n    xs = [CACHE for CACHE in items]\n    CACHE['b'] = 2\n"}, "scan.py:4", "index.scan:CACHE")


def test_review_2_an_import_inside_a_function_stays_in_it():
    clean({"index/read.py": "def parse():\n    return 1\n", "index/store.py": "def _debug():\n    from .read import parse\n    return parse()\n\nparse = 1\n",
           "site/site_pass.py": "from ..index.store import parse\n"})
    clean({"kernel/base/f.py": "_x = 1\n", "index/scan.py": "def helper():\n    from ..kernel.base import f as obj\n    return obj\n\nclass Thing:\n    _x = 1\n\n"
                                                           "obj = Thing()\n\ndef use_it():\n    return obj._x\n"})


def test_review_3_a_field_and_a_method_are_no_module_names():
    clean({"index/scan.py": "from dataclasses import dataclass\n\n@dataclass(frozen=True)\nclass Entry:\n    items: tuple[str, ...] = ()\n\ndef parse(raw):\n"
                            "    match raw:\n        case {'items': items}:\n            items.append('x')\n"})
    clean({"index/scan.py": "class Node:\n    err = None\n\ndef run():\n    try:\n        pass\n    except Exception as err:\n        err.args = ()\n"})
    only({"index/scan.py": "class Table:\n    def rows(self):\n        return []\n\nrows = [1]\n\ndef add_row(x):\n    rows.append(x)\n"}, "scan.py:8", "index.scan:rows")


def test_review_3_adding_in_place_is_a_write():
    store = {"index/store.py": "ITEMS = [1]\nTABLE = {'a': 1}\n"}
    errors, _ = check({**store, "index/scan.py": "from .store import ITEMS, TABLE\nITEMS += [2]\nTABLE |= {'b': 2}\n"})
    assert ["scan.py:2" in errors[0] and "index.store:ITEMS" in errors[0], "scan.py:3" in errors[1] and "index.store:TABLE" in errors[1], len(errors)] == [True, True, 2], errors
    only({**store, "index/scan.py": "def f():\n    from .store import ITEMS\n    ITEMS += [2]\n"}, "scan.py:3", "index.store:ITEMS")
    clean({"index/scan.py": "n = 1\n\ndef f():\n    n = 0\n    n += 1\n    return n\n"})


def test_review_4_a_literal_name_is_judged_whatever_the_other_arguments_are():
    for text in ("import importlib\ndef f(pkg):\n    return importlib.import_module('creatio_schemas', pkg)\n",
                 "def f(names):\n    return __import__('creatio_schemas', None, None, names)\n"):
        found({"index/scan.py": text}, "creatio_schemas may be imported only by")
    found({"index/scan.py": "__import__('crt_ep.site', fromlist=123)\n"}, "may not import crt_ep.site")


def test_review_5_nothing_the_bridge_imported_leaves_it():
    bridge = {"index/legacy_kinds.py": "import creatio_schemas\nfrom creatio_schemas.workspace import Workspace\nfrom ..kernel.base import f\n\ndef build(): ...\n",
              "kernel/base/f.py": ""}
    clean({**bridge, "index/scan.py": "from .legacy_kinds import build\nfrom . import legacy_kinds\nX = legacy_kinds.build\n"})
    for name in ("Workspace", "creatio_schemas", "f"):
        only({**bridge, "index/scan.py": f"from .legacy_kinds import {name}\n"}, "scan.py:1", f"legacy_kinds.{name} is only imported by crt_ep.index.legacy_kinds")
    only({**bridge, "index/scan.py": "from . import legacy_kinds\nX = legacy_kinds.creatio_schemas.workspace\n"}, "scan.py:2", "may not leave it")
    only({**bridge, "index/__init__.py": "from . import legacy_kinds as old\n", "index/scan.py": "from crt_ep import index\nX = index.old.Workspace\n"}, "scan.py:2", "may not leave it")


def test_review_6_a_star_import_is_an_error():
    read = {"index/read.py": "class Answer: pass\n"}
    found({"site/sql.py": "from sys import *\npath.append('/evil')\n"}, "sql.py:1", "import *")
    found({"index/scan.py": "from importlib import *\nimport_module('creatio_schemas')\n"}, "scan.py:1", "import *")
    found({**read, "index/store.py": "from .read import *\n", "site/site_pass.py": "from ..index.store import Answer\n"}, "store.py:1", "import *")
    found({**read, "index/store.py": "from .read import Answer\n", "site/site_pass.py": "from ..index.store import *\n"}, "site_pass.py:1", "import *")


def test_review_7_a_folder_may_show_a_private_thing_under_a_public_name():
    base = {"kernel/base/_impl.py": "def read_text():\n    return ''\n\ndef _x(): ...\n", "kernel/base/__init__.py": "from ._impl import read_text\nfrom . import _impl as impl\n"}
    clean({**base, "index/scan.py": "from ..kernel.base import read_text\n"})
    only({**base, "index/scan.py": "from ..kernel import base\nX = base.impl._x\n"}, "scan.py:2", "_x is private")


def test_review_8_a_script_block_is_no_state_and_a_bounded_or_unpacked_container_is():
    clean({"index/scan.py": "if __name__ == '__main__':\n    seen = []\n    seen.append(1)\n"})
    only({"index/scan.py": "if __name__ == '__main__':\n    pass\nelse:\n    seen = []\n"}, "scan.py:4", "index.scan:seen")
    only({"index/scan.py": "from collections import deque\nCACHE = deque(maxlen=100)\n"}, "index.scan:CACHE")
    clean({"index/scan.py": "from collections import deque\nLAST = deque([1], maxlen=100)\nTABLE = dict(a=1)\n"})
    errors, _ = check({"index/scan.py": "CACHE, SEEN = {}, set()\n"})
    assert len(errors) == 2 and "index.scan:CACHE" in errors[0] and "index.scan:SEEN" in errors[1], errors


def test_review_9_a_nul_byte_is_reported_with_the_file():
    only({"index/scan.py": "X = 1\x00\n"}, "scan.py:1", "null bytes")


# ---------- the sources of the second review (T01-gemini-2.md) ----------

def test_second_review_sys_modules_is_a_way_round_the_imports():
    words = "sys.modules is a way round the imports"
    only({"index/a.py": "from . import b\n", "index/b.py": "import sys\ndef f():\n    return sys.modules['crt_ep.index.a']\n"}, "b.py:3", words)
    only({"index/legacy_kinds.py": "import creatio_schemas\n", "index/scan.py": "import sys\ncs = sys.modules['creatio_schemas']\n"}, "scan.py:2", words)
    only({"index/scan.py": "from sys import modules\n"}, "scan.py:1", words)


def test_second_review_maxlen_bounds_a_deque_only():
    clean({"index/scan.py": "CONF = dict(maxlen=10)\n"})


def test_second_review_a_list_of_the_script_block_is_no_module_name():
    script = "if __name__ == '__main__':\n    seen = []\n    def run():\n        seen.append(1)\n"
    clean({"index/scan.py": script})
    only({"index/scan.py": "seen = [1]\n" + script}, "scan.py:5", "index.scan:seen")


# ---------- the command ----------


def test_a_broken_file_is_an_error_with_its_name():
    only({"index/scan.py": "def f(:\n"}, "scan.py:1", "invalid syntax")
    only({"index/store.py": "", "index/store/__init__.py": ""}, "a second file for the module crt_ep.index.store")
    with tempfile.TemporaryDirectory() as temp:
        assert "no Python file" in kit_architecture.check(Path(temp), CONFIG)[0][0]


def test_size_is_a_warning_and_no_error():
    long = "def f():\n" + "    x = 1\n" * 149
    wide = "class C:\n    def f(self, a, b, c, d, e, g, h, *i{}): ...\n"
    many = "def f(x):\n" + "    if x: ...\n" * 15
    clean({"index/scan.py": long, "index/read.py": wide.format(""), "index/store.py": many})
    for text, word in ((long + "    x = 1\n", "151 lines, over 150"), (wide.format(", j"), "9 parameters, over 8"),
                       (many + "    for y in x: ...\n", "16 branches, over 15"), ("def f(x):\n    return __import__(x)\n", "computed name")):
        errors, warnings = check({"index/scan.py": text})
        assert not errors and len(warnings) == 1 and word in warnings[0], (errors, warnings)


def test_the_command_fails_on_an_error_and_passes_on_a_warning():
    with tempfile.TemporaryDirectory() as temp:
        for name in [*SKELETON, "gates/import_graph.py", "gates/kit_architecture.py", "../kit-architecture.json"]:
            (Path(temp) / "crt_ep" / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(kit_architecture.PACKAGE / name, Path(temp) / "crt_ep" / name)
        for text, code, last in (("def f(x):\n    return __import__(x)\n", 0, "0 errors, 1 warnings"), ("import sys\nsys.path.pop()\n", 1, "1 errors, 0 warnings")):
            (Path(temp) / "crt_ep" / "index" / "planted.py").write_text(text, encoding="utf-8")
            done = subprocess.run([sys.executable, "-m", "crt_ep.gates.kit_architecture"], cwd=temp, env=dict(os.environ, PYTHONPATH=temp),
                                  capture_output=True, text=True, encoding="utf-8")
            assert done.returncode == code and "planted.py:2" in done.stdout and done.stdout.strip().endswith(last), done


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
