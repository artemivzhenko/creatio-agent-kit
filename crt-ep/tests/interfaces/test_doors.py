"""The command line and the server beside each other, on the real knowledge base:  python tests/interfaces/test_doors.py  (crt-ep on PYTHONPATH)"""

import ast
import asyncio
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from inspect import isfunction
from pathlib import Path
from unittest.mock import patch

from crt_ep.application.knowledge import queries
from crt_ep.interfaces import actions
from crt_ep.interfaces.cli import __main__ as cli
from crt_ep.interfaces.text import knowledge as text

HAS_MCP = find_spec("mcp") and find_spec("mcp.server") and find_spec("mcp.server.mcpserver")
if HAS_MCP:
    from mcp import Client
    from crt_ep.interfaces.mcp import __main__ as mcp

CONTEXTS = actions.contexts()
KNOWLEDGE = {action.name: action for action in CONTEXTS["knowledge"]}
PROGRAM = "python -m crt_ep.interfaces.cli"
ID = "Backend/C#/HowToRunBackgroundTask"


def needs_mcp(test):
    """Without the package `mcp` the test says so and passes."""
    def skipped():
        print(f"skipped {test.__name__}: needs mcp 2.0 or newer")
        return "skipped"
    return test if HAS_MCP else skipped


def command(*argv, contexts=lambda: CONTEXTS):
    """(the answer, whether it is an error) of the command line; an error comes out of the error stream."""
    out, err = (io.TextIOWrapper(io.BytesIO(), encoding="ascii", newline="\n") for _ in range(2))
    with patch.object(cli, "contexts", contexts), redirect_stdout(out), redirect_stderr(err):
        failed = cli.main(list(argv), PROGRAM)
    for stream in (out, err):
        stream.flush()
    texts = [stream.buffer.getvalue().decode("utf-8") for stream in (out, err)]
    assert failed in (0, 1) and not texts[1 - failed], (failed, texts)
    return texts[failed].removesuffix("\n"), bool(failed)


def tool(name, given, contexts=lambda: CONTEXTS):
    """The same of a tool, asked by the client of the SDK."""
    async def ask():
        with patch.object(mcp, "contexts", contexts):
            server = mcp.server()
        async with Client(server) as client:
            return await client.call_tool(name, given)
    result = asyncio.run(ask())
    return result.content[0].text, bool(result.is_error)


def in_command_line(name, given, **contexts):
    first = next((argument.name for argument in KNOWLEDGE[name].arguments), None)
    options = [f"--{key}" if value is True else f"--{key}={value}" for key, value in given.items() if key != first]
    return command("knowledge", name, *options, *(["--", given[first]] if first in given else []), **contexts)


def in_server(name, given, **contexts):
    return tool(KNOWLEDGE[name].tool, {"action": KNOWLEDGE[name].verb, **given}, **contexts)


def in_both(name, given, **contexts):
    printed, answered = in_command_line(name, given, **contexts), in_server(name, given, **contexts)
    assert printed == answered, (name, given, printed, answered)
    return printed


def use_cases():
    return {name for name, value in vars(queries).items() if isfunction(value) and value.__module__ == queries.__name__ and not name.startswith("_")}


def test_every_use_case_is_an_action():
    assert use_cases() == set(KNOWLEDGE) and len(CONTEXTS["knowledge"]) == len(KNOWLEDGE), use_cases() ^ set(KNOWLEDGE)


def alike():
    """Both doors call and cut in one way, so that only the texts are left to compare."""
    def call(*context_name_args):
        return "{}[{}]".format(*context_name_args[-2:])

    def cut(name, answer):
        return f"<{name}>{answer}</{name}>"

    return patch.multiple(cli, _call=call, _whole=cut), patch.multiple(mcp, _call=call, _cut=cut)


ASKED = {
    "search": [{"query": "event"}, {"query": "event", "area": "Backend", "limit": 3, "offset": 1}, {"query": "event", "limit": 0}, {"area": "SQL", "limit": 25}],
    "get": [{"recipe_id": ID}, {"recipe_id": ID, "part": "code"}, {"recipe_id": ID, "detail": True}, {"recipe_id": "P-A4"}, {"recipe_id": "-UsrLead"}],
    "api": [{"symbol": "EntitySchemaQuery"}, {"symbol": "EntitySchemaQuery", "limit": 2}],
    "overview": [{}],
    "facts": [{}, {"query": "process", "object": "Contact"}, {"kind": "Object", "version": "8.3.2"}],
    "evidence": [{"id": "P-A4"}],
    "style": [{}, {"section": "5"}, {"section": "review checklist", "guide": "frontend"}, {"guide": "frontend", "detail": True}],
}


@needs_mcp
def test_the_doors_give_one_text_when_they_call_and_cut_alike():
    command_line, server = alike()
    with command_line, server:
        for name in use_cases():
            answers = [in_both(name, given) for given in ASKED[name]]
            assert not any(failed for _, failed in answers) and len(set(answers)) == len(answers) - (name == "search"), name  # `limit` 0 is no limit given
        assert in_both("search", {"query": "event"})[0].startswith("<search>") and in_both("style", {"section": "5"})[0].startswith("<style>")
        assert "\nnext: style[guide=<guide>] before" in in_both("get", {"recipe_id": ID})[0]
        assert "Use None[guide='csharp'] for C#" in in_both("overview", {})[0]


# ---------- hints ----------

QUESTIONS = [("overview", {}), ("search", {"query": "<zzqq>"}), ("search", {"query": "event"}), ("get", {"recipe_id": "P-999999"}), ("get", {"recipe_id": "HowToFilterLookupField"}),
             ("get", {"recipe_id": "js/-UsrLead's"}), ("get", {"recipe_id": ID, "part": "unknown"}), ("get", {"recipe_id": ID}), ("api", {"symbol": "zzqq"}), ("api", {"symbol": "UserConnection"}),
             ("style", {"guide": "unknown"}), ("style", {"section": "zzqq", "guide": "frontend"}), ("style", {})]
OPEN = {"query": "event", "id": "tools/objects", "guide": "csharp", "heading": "5"}  # what a reader puts in the open places


def hints(door, ask):
    """{(action, arguments): as printed} of every hint in the answers of a door. The questions reach every place in the texts that gives one."""
    given, places, real = {}, set(), door._call

    def call(*context_name_args):
        places.add(sys._getframe(1).f_lineno)
        return given.setdefault(context_name_args[-2:], real(*context_name_args))

    with patch.object(door, "_call", call):
        answers = [ask(*question)[0] for question in QUESTIONS]
    in_source = {node.lineno for node in ast.walk(ast.parse(Path(text.__file__).read_text(encoding="utf-8")))
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "call"}
    assert places == in_source, places ^ in_source
    assert all(any(hint in answer for answer in answers) for hint in given.values()), given
    return given


def follow_pages(ask):
    for given in ({"area": "SQL"}, {"query": "event"}, {"query": "event", "area": "Backend"}):
        whole, failed = in_command_line("search", given | {"limit": 25})
        expected = whole.splitlines()[:-1]
        assert not failed and 3 < len(expected) <= 25
        answer, failed = ask("search", given | {"limit": 3})
        seen = []
        while True:
            assert not failed
            rows, _, _ = answer.rpartition("\nUse ")
            hits, more, hint = rows.partition("\nshowing ")
            seen.extend(hits.splitlines())
            if not more:
                break
            assert len(hits.splitlines()) == 3 and len(seen) < len(expected)
            hint = hint.split("; next: ")[1]
            if ask is in_command_line:
                answer, failed = command(*shlex.split(hint.replace("<query>", "event"))[3:])
            else:
                call = ast.parse(hint, mode="eval").body
                assert [ast.unparse(arg) for arg in call.args[1:]] == (["query"] if "query" in given else [])
                args = {key.arg: key.value.value for key in call.keywords}
                answer, failed = tool(call.func.id, {"action": call.args[0].value, **args, **({"query": "event"} if call.args[1:] else {})})
        assert seen == expected


def test_command_search_pages():
    follow_pages(in_command_line)


@needs_mcp
def test_server_search_pages():
    follow_pages(in_server)


def test_a_hint_of_the_command_line_is_a_command():
    given = hints(cli, in_command_line)
    knowledge = f"{PROGRAM} knowledge "
    assert {hint.removeprefix(knowledge) for hint in given.values()} == {
        "overview", "search", "style", "search --area Clio <query>", "search --offset 8 <query>", 'search "<zzqq>"', """search -- "-UsrLead's\"""", "facts ledger",
        "get <id>", "get execute-sql-script", "get clio-sql-and-data", "get Frontend/ClassicUI/Fields/HowToFilterLookupField", f'get --part code "{ID}"',
        "--guide csharp", "--guide frontend", "style --guide <guide>", "style --guide csharp", "style --guide frontend", "style --guide csharp <heading>"}, given
    for (name, _), hint in given.items():
        words = shlex.split(re.sub(r"<(\w+)>", lambda found: OPEN.get(found[1], found[0]), hint if name else f"{knowledge}style {hint}"))
        assert words[:3] == PROGRAM.split() and not command(*words[3:])[1], hint


@needs_mcp
def test_a_hint_of_the_server_is_a_call_of_a_tool():
    for (name, _), hint in hints(mcp, in_server).items():
        call = ast.parse(re.sub(r"<(\w+)>", r"\1", hint if name else f'code_style("get", {hint})'), mode="eval").body
        action = next(action for action in KNOWLEDGE.values() if (action.tool, action.verb) == (call.func.id, call.args[0].value))
        given = dict(zip([argument.name for argument in action.arguments], call.args[1:])) | {keyword.arg: keyword.value for keyword in call.keywords}
        given = {key: OPEN[value.id] if isinstance(value, ast.Name) else value.value for key, value in given.items()}
        assert not tool(action.tool, {"action": action.verb, **given})[1], hint


# ---------- errors ----------

@needs_mcp
def test_an_error_has_the_same_words_and_the_next_call_works():
    command_line, server = alike()
    with command_line, server, tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "UsrPkg"
        (root / "code/Backend/SQL").mkdir(parents=True)
        (root / "code/Backend/SQL/UsrOrder.sql").write_bytes(b"-- Order")
        (root / "code/Backend/SQL/UsrLead.sql").write_bytes(b"\xff")
        with patch.dict(os.environ, CREATIO_KB_ROOT=str(root)):
            offered = actions.contexts()
        broken = {"contexts": lambda: offered}
        answer, failed = in_both("facts", {"query": "process"}, **broken)
        assert failed and answer.startswith("error: FileNotFoundError: ") and "facts.jsonl" in answer and "Traceback" not in answer, answer
        answer, failed = in_both("overview", {}, **broken)
        assert not failed and f"at {root.resolve()}\n1 recipes.\n1 more could not be read:\n   code/Backend/SQL/UsrLead.sql: 'utf-8' codec" in answer, answer
        for name, given, words in (("get", {"recipe_id": ""}, "error: get needs recipe_id"), ("api", {"symbol": ""}, "error: api needs symbol"), ("evidence", {"id": ""}, "error: evidence needs id"),
                                   ("get", {"recipe_id": ID, "part": "unknown"}, f"""error: part must be one of summary, code, traps, all\ntry: get['{ID}', part="code"]""")):
            assert in_both(name, given) == (words, True)
    assert tool("recipe", {"action": "get"}) == ("error: get needs recipe_id", True)
    answer, failed = tool("recipe", {"action": "unknown"})
    assert failed and "Input should be 'search', 'get'" in answer, answer


def test_wrong_usage_of_the_command_line():
    for argv in ([], ["knowledge"], ["knowledge", "unknown"], ["knowledge", "get"], ["knowledge", "overview", "event"], ["knowledge", "search", "event", "--limit", "x"], ["knowledge", "search", "--part", "code"]):
        try:
            command(*argv)
        except SystemExit as stop:
            assert stop.code == 2, argv
        else:
            raise AssertionError(argv)


# ---------- the start ----------

def started(door, *argv, flags=(), **environment):
    """The finished process of a door started with `-m`, without a code page chosen for it; `PYTHONIOENCODING` stands for the one Windows gives."""
    env = {key: value for key, value in os.environ.items() if key != "PYTHONUTF8"} | environment
    return subprocess.run([sys.executable, *flags, "-m", f"crt_ep.interfaces.{door}", *argv], env=env, stdin=subprocess.DEVNULL, capture_output=True)


def test_the_command_line_writes_utf_8():
    for code_page in ({}, {"PYTHONIOENCODING": "cp1251"}, {"PYTHONIOENCODING": "ascii"}):
        done = started("cli", "knowledge", "search", "\u2014 \u0416", **code_page)
        assert done.returncode == 0 and 'No recipe matched "\u2014 \u0416"' in done.stdout.decode("utf-8"), done
        done = started("cli", "knowledge", "overview", CREATIO_KB_ROOT="Usr\u0416", **code_page)
        assert done.returncode == 1 and "Usr\u0416" in done.stderr.decode("utf-8"), done


def test_a_reader_that_has_enough_is_no_error():
    for argv, closed, other, code in ((["style", "--detail"], "stdout", "stderr", 0), (["get", ""], "stderr", "stdout", 1)):
        with subprocess.Popen([sys.executable, "-m", "crt_ep.interfaces.cli", "knowledge", *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            getattr(process, closed).close()  # long before the answer is ready
            assert (getattr(process, other).read(), process.wait()) == (b"", code), argv


def test_the_help_names_the_commands():
    assert "knowledge  search, get, api, overview, facts, evidence, style" in started("cli", "--help").stdout.decode()


def test_a_folder_that_is_no_knowledge_base_stops_the_start():
    with tempfile.TemporaryDirectory() as folder:
        for door in ["cli", "mcp"] if HAS_MCP else ["cli"]:
            done = started(door, *["knowledge", "overview"][:2 * (door == "cli")], CREATIO_KB_ROOT=folder)
            lines = done.stderr.decode().splitlines()
            assert done.returncode == 1 and not done.stdout and len(lines) == 1 and str(Path(folder).resolve()) in lines[0] and "CREATIO_KB_ROOT" in lines[0], done


def test_an_old_mcp_skips_the_server_checks():
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as temp:
        server = Path(temp) / "mcp/server"
        server.mkdir(parents=True)
        for folder in (server.parent, server):
            (folder / "__init__.py").touch()
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([temp, str(root)]))
        doors = "import runpy, sys; runpy.run_path(sys.argv[1])['test_server_search_pages']()"
        for args, name in ((["-c", doors, __file__], "test_server_search_pages"),
                           ([str(root / "tests/interfaces/test_nothing_old.py")], "test_the_server_uses_nothing_old"),
                           ([str(root / "parity/run.py"), str(root / "parity/case_server.py")], "servers through the protocol")):
            done = subprocess.run([sys.executable, *args], env=env, capture_output=True, text=True)
            assert done.returncode == 0 and f"skipped {name}: needs mcp 2.0 or newer" in done.stdout.splitlines(), done


def test_the_server_without_its_package_says_what_to_install():
    done = started("mcp", flags=["-S"])  # `-S`: Python without the installed packages
    lines = done.stderr.decode().splitlines()
    assert done.returncode == 1 and not done.stdout and len(lines) == 1 and 'pip install "mcp>=2.0"' in lines[0], done


# ---------- only the server ----------

@needs_mcp
def test_the_server_cuts_a_long_answer_and_keeps_it_whole_in_a_file():
    with tempfile.TemporaryDirectory() as folder, patch.object(tempfile, "tempdir", folder):
        for name, cap in (("get", 12000), ("search", 4000), ("style", 8000)):
            line = "\u0416" * 99 + "\n"
            fits = (line * cap)[:cap]
            assert mcp._cut(name, fits) == fits
            whole = fits + "x"
            *shown, last = mcp._cut(name, whole).split("\n")
            path = Path(last.removeprefix("details: "))
            assert path.parent == Path(folder) / "crt-ep" and path.name.startswith(name)
            assert [json.loads(kept) for kept in path.read_text(encoding="utf-8").splitlines()] == whole.split("\n")
            assert shown == whole.split("\n")[:len(shown)] and cap - 100 < len("\n".join([*shown, last])) <= cap
            assert mcp._cut(name, whole) != mcp._cut(name, whole)  # a file for each answer
        assert mcp._cut("get", "x" * 12001).startswith("details: ")
        long = {"query": "event", "limit": 25}
        assert "\ndetails: " in in_server("search", long)[0] and "details: " not in in_command_line("search", long)[0]


@needs_mcp
def test_the_instructions_name_every_tool_with_its_source():
    bridged = actions.Action("deps", "uses", "deps", "bridged", "", lambda call, cut: "")
    with patch.object(mcp, "contexts", lambda: CONTEXTS | {"schemas": [bridged]}):
        server = mcp.server()
    assert server.instructions.splitlines()[1:] == ["recipe (platform): search, get, api, overview, facts, evidence", "code_style (platform): get", "uses (bridged): deps"]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and test() != "skipped":
            print("ok", name)
