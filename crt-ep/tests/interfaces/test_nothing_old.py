"""The real server uses nothing of the current tree:  python tests/interfaces/test_nothing_old.py  (crt-ep on PYTHONPATH)

The server runs as an agent starts it, `python -m crt_ep.interfaces.mcp`, in an empty folder, and a client calls every action of every tool. Python itself
loads the watcher, a `sitecustomize` beside `crt-ep` on the path; it writes down what the process opened, started and had loaded at its end.
Of the current tree only the texts of the knowledge base may be opened. Not seen: a file opened by a library in C, or by one it loads (`ctypes`);
what a tool does only with other arguments than these, or later than the end of the server.
"""

import asyncio
import json
import os
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

from crt_ep.interfaces.actions import contexts

HAS_MCP = find_spec("mcp") and find_spec("mcp.server") and find_spec("mcp.server.mcpserver")
ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT.parent / "creatio-knowledge-base"
OLD_SOURCES = [path for path in OLD.rglob("*.py") if ".venv" not in path.parts]
OLD_NAMES = {path.parent.name if path.stem == "__init__" else path.stem for path in OLD_SOURCES} - set(sys.stdlib_module_names) - {"__main__"}

BRIDGED = ["index_workspace", "find", "describe", "merge"]  # tools that still read through the old library; one may join only because it asks the index (`merge`), and the list is empty when stage 2 ends
GIVEN = {"query": "event", "recipe_id": "tools/objects", "symbol": "EntitySchemaQuery", "id": "P-A4"}

WATCHER = """
import atexit, json, os, sys
opened, started = [], []
def watch(event, args):
    if event == "open" and not isinstance(args[0], int):
        opened.append(os.fsdecode(args[0]))
    if event in ("subprocess.Popen", "_winapi.CreateProcess", "os.system", "os.exec", "os.fork", "os.forkpty", "os.posix_spawn", "os.spawn", "os.startfile", "pty.spawn"):
        started.append(event)
def report():
    loaded = {name: getattr(module, "__file__", None) for name, module in list(sys.modules.items())}
    with open(REPORT, "w", encoding="utf-8") as file:
        json.dump({"opened": opened, "started": started, "loaded": loaded, "path": sys.path}, file)
sys.addaudithook(watch)
atexit.register(report)
"""
PLANT = """
from crt_ep.interfaces import actions
real = actions.contexts
def planted(call, cut):
    BODY
    return "done"
actions.contexts = lambda skipped=None: real(skipped) | {"planted": [actions.Action("planted", "planted", "run", "SOURCE", "planted", planted)]}
"""
START_PLANT = """
BODY
"""


def found(plant="", source="platform", bridged=BRIDGED, at_start=""):
    """What of the old tree the server used, a line each, after every action of every tool that is not in `bridged`; also an action that failed."""
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    async def call_all(server):
        async with Client(server) as client:
            tools = {tool.name: tool.input_schema["properties"] for tool in (await client.list_tools()).tools}
            marked = {line.split(" (")[0] for line in client.instructions.splitlines() if "(bridged" in line}
            assert marked == set(bridged), marked
            for name in tools.keys() - set(bridged):
                action = tools[name]["action"]
                for verb in action.get("enum") or [action["const"]]:
                    called.append((name, verb))
                    result = await client.call_tool(name, {"action": verb, **{key: value for key, value in GIVEN.items() if key in tools[name]}})
                    lines.extend(f"{name} {verb}: {part.text}" for part in result.content if result.is_error)

    called, lines = [], []
    with tempfile.TemporaryDirectory() as temp:
        report, work = Path(temp) / "report.json", Path(temp) / "work"
        work.mkdir()
        text = (f"REPORT = {str(report)!r}\n{WATCHER}"
                + (PLANT.replace("BODY", plant).replace("SOURCE", source) if plant else "")
                + (START_PLANT.replace("BODY", at_start) if at_start else ""))
        (Path(temp) / "sitecustomize.py").write_text(text, encoding="utf-8")
        asyncio.run(call_all(StdioServerParameters(command=sys.executable, args=["-m", "crt_ep.interfaces.mcp"], cwd=work, env={"PYTHONPATH": os.pathsep.join([temp, str(ROOT)])})))
        seen = json.loads(report.read_text(encoding="utf-8"))
    assert {(action.tool, action.verb) for actions in contexts().values() for action in actions if action.tool not in bridged} <= set(called), called
    assert Path(seen["loaded"]["__main__"]) == ROOT / "crt_ep/interfaces/mcp/__main__.py", seen["loaded"]["__main__"]
    lines += [f"on the path: {folder}" for folder in seen["path"] if is_old(folder)]
    lines += [f"loaded {name}" for name, file in seen["loaded"].items() if name in OLD_NAMES or file and is_old(file)]
    lines += [f"opened {Path(path).name}" for path in seen["opened"] if is_old(path) and not is_text(path)] + [f"started {event}" for event in seen["started"]]
    return list(dict.fromkeys(lines))


def is_old(file):
    return Path(file).resolve().is_relative_to(OLD) and ".venv" not in Path(file).parts


def is_text(file):
    """A recipe, a guide or the ledger of facts."""
    path = Path(file).resolve().relative_to(OLD)
    return path.suffix == ".md" or path.parts[0] == "code" and path.suffix in (".js", ".ts", ".cs", ".sql") or path.as_posix() == "no-code/reference/facts.jsonl"


def test_the_server_uses_nothing_old():
    assert {"creatio_schemas", "families", "kb_index", "kb_tools", "server"} <= OLD_NAMES
    lines = found(bridged=BRIDGED)
    assert not lines, lines


def test_a_planted_tool_is_found():
    tools = OLD / "no-code/tools"
    old_import = f"import sys; sys.path.insert(0, {str(tools)!r}); import creatio_schemas"
    lines = found(old_import)
    assert "loaded creatio_schemas" in lines and any(line.startswith("opened __init__.") for line in lines), lines
    lines = found("import subprocess, sys; subprocess.run([sys.executable, '-c', ''], stdin=subprocess.DEVNULL)")
    assert "started subprocess.Popen" in lines, lines
    lines = found(f"import runpy; runpy.run_path({str(OLD / 'mcp-server/families.py')!r})")  # an old script without an import or a process
    assert lines == ["opened families.py"], lines
    script = str(OLD / "mcp-server/families.py")
    lines = found(f"exec(open({script!r}.encode()).read(), {{}}); open({str(OLD / 'mcp-server/pyproject.toml')!r}).close()")  # a name in bytes, and a file that is no code
    assert lines == ["opened families.py", "opened pyproject.toml"], lines
    lines = found(f"open({str(tools / 'creatio_schemas/jsrun/harness.js')!r}).close()")  # a script of the old library has the suffix of a recipe
    assert lines == ["opened harness.js"], lines
    assert not found(old_import, "bridged", [*BRIDGED, "planted"])  # allowed by its name, and then it is not called here
    lines = found(at_start="from crt_ep.interfaces import index", bridged=BRIDGED)  # the start alone loads the bridge: still fails
    assert "loaded creatio_schemas" in lines and any(line.startswith("on the path:") for line in lines), lines


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            if HAS_MCP:
                test()
                print("ok", name)
            else:
                print(f"skipped {name}: needs mcp 2.0 or newer")
