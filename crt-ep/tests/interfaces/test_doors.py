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
from crt_ep.shared.errors import QueryError, RefusedSave, UnreadableFile

HAS_MCP = find_spec("mcp") and find_spec("mcp.server") and find_spec("mcp.server.mcpserver")
if HAS_MCP:
    from mcp import Client
    from crt_ep.interfaces.mcp import __main__ as mcp

CONTEXTS = actions.contexts()
KNOWLEDGE = {action.name: action for action in CONTEXTS["knowledge"]}
INDEX = {action.name: action for action in CONTEXTS["index"]}
MERGE = {action.name: action for action in CONTEXTS["merge"]}
PROGRAM = "python -m crt_ep.interfaces.cli"
ID = "Backend/C#/HowToRunBackgroundTask"


def needs_mcp(test):
    """Without the package `mcp` the test says so and passes."""
    def skipped():
        print(f"skipped {test.__name__}: needs mcp 2.0 or newer")
        return "skipped"
    return test if HAS_MCP else skipped


def command(*argv, contexts=lambda skipped=None: CONTEXTS):
    """(the answer, whether it is an error) of the command line; an error comes out of the error stream."""
    out, err = (io.TextIOWrapper(io.BytesIO(), encoding="ascii", newline="\n") for _ in range(2))
    with patch.object(cli, "contexts", contexts), redirect_stdout(out), redirect_stderr(err):
        failed = cli.main(list(argv), PROGRAM)
    for stream in (out, err):
        stream.flush()
    texts = [stream.buffer.getvalue().decode("utf-8") for stream in (out, err)]
    assert failed in (0, 1) and not texts[1 - failed], (failed, texts)
    return texts[failed].removesuffix("\n"), bool(failed)


def tool(name, given, contexts=lambda skipped=None: CONTEXTS):
    """The same of a tool, asked by the client of the SDK."""
    async def ask():
        with patch.object(mcp, "contexts", contexts):
            server = mcp.server()
        async with Client(server) as client:
            return await client.call_tool(name, given)
    result = asyncio.run(ask())
    return result.content[0].text, bool(result.is_error)


def in_context_cli(context, table, name, given, **contexts):
    first = next((argument.name for argument in table[name].arguments), None)
    options = [f"--{key}" if value is True else f"--{key}={value}" for key, value in given.items() if key != first and value is not False]
    return command(context, name, *options, *(["--", str(given[first])] if first in given else []), **contexts)


def in_context_server(table, name, given, **contexts):
    return tool(table[name].tool, {"action": table[name].verb, **given}, **contexts)


def in_command_line(name, given, **contexts):
    return in_context_cli("knowledge", KNOWLEDGE, name, given, **contexts)


def in_server(name, given, **contexts):
    return in_context_server(KNOWLEDGE, name, given, **contexts)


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
        broken = {"contexts": lambda skipped=None: offered}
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


def test_an_error_of_the_kit_is_said_in_its_own_words():
    def failing(error):
        def fail(call, cut):
            raise error
        return fail

    for error, words in ((QueryError("not a regex"), "not a regex"), (UnreadableFile("a.json", "not JSON"), "a.json: not JSON"), (RefusedSave("a.json", "changed"), "a.json: changed; nothing was written"), (KeyError("a"), "KeyError: 'a'"),
                         (ValueError("b"), "ValueError: b")):
        assert actions.run(actions.Action("a", "", "", "", "", failing(error)), {}, None, None) == (f"error: {words}", True)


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
        assert done.returncode == 2 and "Usr\u0416" in done.stderr.decode("utf-8"), done


def test_a_reader_that_has_enough_is_no_error():
    for argv, closed, other, code in ((["style", "--detail"], "stdout", "stderr", 0), (["get", ""], "stderr", "stdout", 1)):
        with subprocess.Popen([sys.executable, "-m", "crt_ep.interfaces.cli", "knowledge", *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            getattr(process, closed).close()  # long before the answer is ready
            assert (getattr(process, other).read(), process.wait()) == (b"", code), argv


def test_the_help_names_the_commands():
    out = started("cli", "--help").stdout.decode()
    assert "knowledge  search, get, api, overview, facts, evidence, style" in out and "index      index, find, find-text, lookups, package" in out and "merge      plan" in out, out


def test_one_context_works_without_another_and_none_stops_the_start():
    import shutil
    fixture = Path(__file__).resolve().parents[3] / "creatio-knowledge-base/no-code/tools/pages/tests/fixtures/UsrPkg"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        ws = Path(folder) / "ws"
        shutil.copytree(fixture, ws / "packages/UsrPkg")
        empty = Path(folder) / "empty"
        empty.mkdir()
        done = started("cli", "index", "find", str(ws), "--schema", "UsrOrder", CREATIO_KB_ROOT=str(empty))
        err_lines = done.stderr.decode("utf-8").splitlines()
        assert done.returncode == 0 and "UsrOrder  object in UsrPkg" in done.stdout.decode("utf-8"), done
        assert len(err_lines) == 1 and str(empty.resolve()) in err_lines[0] and "CREATIO_KB_ROOT" in err_lines[0], err_lines
        if HAS_MCP:
            async def check_mcp():
                with patch.dict(os.environ, CREATIO_KB_ROOT=str(empty)), redirect_stderr(buf := io.StringIO()):
                    srv = mcp.server()
                assert buf.getvalue().count("CREATIO_KB_ROOT") == 1 and "unavailable: knowledge:" in srv.instructions
                async with Client(srv) as client:
                    names = {item.name for item in (await client.list_tools()).tools}
                    assert names == {"index_workspace", "find", "describe", "merge"}, names
                    res = await client.call_tool("find", {"action": "schema", "path": str(ws), "schema": "UsrOrder"})
                    assert not res.is_error and "UsrOrder  object in UsrPkg" in res.content[0].text
            asyncio.run(check_mcp())
        # Without any context at all, the program ends with SystemExit as before.
        with patch.object(actions, "_BUILDERS", (("knowledge", lambda: (_ for _ in ()).throw(FileNotFoundError("no kb"))),)):
            try:
                actions.contexts()
                raise AssertionError("expected SystemExit")
            except SystemExit as stop:
                assert "no kb" in str(stop)
        # Without the legacy tree beside crt-ep, knowledge works and index reports what is missing.
        isolated = Path(folder) / "isolated/crt-ep"
        shutil.copytree(Path(__file__).resolve().parents[2] / "crt_ep", isolated / "crt_ep")
        kb = str(Path(__file__).resolve().parents[3] / "creatio-knowledge-base")
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONUTF8")} | {"PYTHONPATH": str(isolated), "CREATIO_KB_ROOT": kb}
        ok_kb = subprocess.run([sys.executable, "-m", "crt_ep.interfaces.cli", "knowledge", "overview"], cwd=isolated, env=env, stdin=subprocess.DEVNULL, capture_output=True)
        assert ok_kb.returncode == 0 and "recipes." in ok_kb.stdout.decode("utf-8"), ok_kb
        missing = subprocess.run([sys.executable, "-m", "crt_ep.interfaces.cli", "index", "find", str(ws), "--schema", "UsrOrder"], cwd=isolated, env=env, stdin=subprocess.DEVNULL, capture_output=True)
        err = missing.stderr.decode("utf-8")
        assert missing.returncode == 1 and "creatio-knowledge-base/no-code/tools" in err and not missing.stdout, missing


@needs_mcp
def test_index_actions_in_both_doors():
    import shutil
    fixture = Path(__file__).resolve().parents[3] / "creatio-knowledge-base/no-code/tools/pages/tests/fixtures/UsrPkg"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        ws = Path(folder) / "ws"
        shutil.copytree(fixture, ws / "packages/UsrPkg")
        assert not in_context_cli("index", INDEX, "index", {"path": str(ws)})[1]
        cases = [
            ("index", {"path": str(ws), "stats": True}),
            ("find", {"path": str(ws), "schema": "UsrOrder"}),
            ("find-text", {"path": str(ws), "pattern": "UsrOrder"}),
            ("lookups", {"path": str(ws)}),
            ("package", {"package": str(ws / "packages/UsrPkg")}),
            ("package", {"package": str(ws / "packages/UsrPkg"), "kind": "object"}),
        ]
        command_line, server = alike()
        with command_line, server:
            for name, given in cases:
                printed = in_context_cli("index", INDEX, name, given)
                answered = in_context_server(INDEX, name, given)
                assert printed == answered and not printed[1] and printed[0].startswith(f"<{name}>"), (name, printed, answered)
        # Hints come from the door's `call`: CLI produces a runnable CLI command, MCP a runnable tool call.
        assert "uncertain" in INDEX["find"].description and "read the source" in INDEX["find"].description
        (ws / "packages/UsrPkg/Files/cs").mkdir(parents=True, exist_ok=True)
        (ws / "packages/UsrPkg/Files/cs/UsrNote.cs").write_text('namespace Usr { public class UsrNote { string a = "UsrOrder"; string b = "UsrOrderStatus"; } }\n', encoding="utf-8")
        cli_find, cli_err = in_context_cli("index", INDEX, "find", {"path": str(ws), "schema": "UsrOrder"})
        mcp_find, mcp_err = in_context_server(INDEX, "find", {"path": str(ws), "schema": "UsrOrder"})
        assert not cli_err and not mcp_err and cli_find == mcp_find and "  used by: " in cli_find and "  mentioned by, uncertain: Files/cs/UsrNote.cs (csharp, literal)" in cli_find, cli_find
        cli_lk, cli_err = in_context_cli("index", INDEX, "lookups", {"path": str(ws)})
        mcp_lk, mcp_err = in_context_server(INDEX, "lookups", {"path": str(ws)})
        assert not cli_err and not mcp_err and cli_lk == mcp_lk and "used by 1, mentioned by 1" in cli_lk, cli_lk
        (ws / "packages/UsrPkg/Files/cs/UsrBroken.cs").write_bytes(b"\x98\xff")
        cli_out, failed = in_context_cli("index", INDEX, "find", {"path": str(ws), "schema": "UsrOrder", "limit": 1})
        assert not failed and "next: --offset 1; add --limit 0 for all" in cli_out, cli_out
        cli_hint = re.search(r"items unreadable \((.+?) lists them\)", cli_out).group(1)
        assert f"{PROGRAM} index package --kind error" in cli_hint and not command(*shlex.split(cli_hint)[3:])[1], cli_hint
        mcp_out, failed = in_context_server(INDEX, "find", {"path": str(ws), "schema": "UsrOrder", "limit": 1})
        assert not failed and "next: offset=1; add limit=0 for all" in mcp_out, mcp_out
        mcp_hint = re.search(r"items unreadable \((.+?) lists them\)", mcp_out).group(1)
        parsed = ast.parse(mcp_hint, mode="eval").body
        assert parsed.func.id == "describe" and parsed.args[0].value == "package", mcp_hint
        assert not tool("describe", {"action": "package", "package": parsed.args[1].value, "kind": parsed.keywords[0].value.value})[1], mcp_hint
        assert in_context_cli("index", INDEX, "find", {"path": str(ws), "schema": ""}) == ("error: find needs schema", True)
        try:
            command("index", "find", str(ws))
            raise AssertionError("missing required --schema")
        except SystemExit as stop:
            assert stop.code == 2


def test_index_hints_run_in_every_shell():
    import shutil
    fixture = Path(__file__).resolve().parents[3] / "creatio-knowledge-base/no-code/tools/pages/tests/fixtures/UsrPkg"
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for name, quoted in (("plain", False), ("my ws", True), ("my ws's", True)):
            ws = Path(folder) / name / "ws"
            shutil.copytree(fixture, ws / "packages/UsrPkg")
            (ws / "packages/UsrPkg/Files/cs").mkdir(parents=True, exist_ok=True)
            (ws / "packages/UsrPkg/Files/cs/UsrBroken.cs").write_bytes(b"\x98\xff")
            cli_out, failed = in_context_cli("index", INDEX, "find", {"path": str(ws), "schema": "UsrOrder"})
            assert not failed, cli_out
            cli_hint = re.search(r"items unreadable \((.+?) lists them\)", cli_out).group(1)
            pkg_posix = (ws / "packages/UsrPkg").as_posix()
            expected_arg = f'"{pkg_posix}"' if quoted else pkg_posix
            assert "\\" not in cli_hint and cli_hint == f"{PROGRAM} index package --kind error {expected_arg}", (name, cli_hint, expected_arg)
            if os.name == "nt":
                cmd_hint = cli_hint.replace(PROGRAM, f'"{sys.executable}" -m crt_ep.interfaces.cli', 1)
                env = dict(os.environ, PYTHONPATH=str(root), PYTHONUTF8="1")
                done = subprocess.run(f'cmd /c "{cmd_hint}"', env=env, capture_output=True, text=True, encoding="utf-8")
                assert done.returncode == 0 and "cannot read:" in done.stdout, (name, cmd_hint, done)


@needs_mcp
def test_the_server_caps_every_action_without_a_cap_of_its_own():
    import shutil
    fixture = Path(__file__).resolve().parents[3] / "creatio-knowledge-base/no-code/tools/pages/tests/fixtures/UsrPkg"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, patch.object(tempfile, "tempdir", folder):
        ws = Path(folder) / "ws"
        pkg = ws / "packages/UsrPkg"
        shutil.copytree(fixture, pkg)
        (pkg / "Files/cs").mkdir(parents=True, exist_ok=True)
        for n in range(70):
            (pkg / f"Files/cs/UsrLongSchemaName{n:03d}.cs").write_text(f"namespace Usr {{ public class UsrLongSchemaName{n:03d} {{ public void Run() {{ }} }} }}\n", encoding="utf-8")
        cli_out, cli_err = in_context_cli("index", INDEX, "package", {"package": str(pkg)})
        mcp_out, mcp_err = in_context_server(INDEX, "package", {"package": str(pkg)})
        assert not cli_err and not mcp_err and len(cli_out) > 6000 and "details: " not in cli_out, len(cli_out)
        assert len(mcp_out) <= 6000 and "\ndetails: " in mcp_out, (len(mcp_out), mcp_out[-200:])
        details_path = Path(mcp_out.splitlines()[-1].removeprefix("details: "))
        assert [json.loads(line) for line in details_path.read_text(encoding="utf-8").splitlines()] == cli_out.splitlines()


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


@needs_mcp
def test_a_plan_is_the_same_in_both_doors():
    levels = {"levels": [{"level": 1, "package": "UsrModel"}, {"level": 4, "package": "UsrPages"}]}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        ws = Path(folder) / "ws"
        for name, more in (("UsrOld", {}), ("UsrOlder", {"DependsOn": [{"Name": "CrtBase", "UId": "u"}]})):
            (ws / "packages" / name).mkdir(parents=True)
            (ws / "packages" / name / "descriptor.json").write_text(json.dumps({"Descriptor": {"Name": name, "UId": name, **more}}), encoding="utf-8")
        command_line, server = alike()
        with command_line, server:
            for has_map in (False, True):
                for given in ({}, {"section": "packages"}, {"section": "packages", "limit": 1}, {"of": "UsrOld"}, {"section": "none"}):
                    printed, answered = in_context_cli("merge", MERGE, "plan", {"path": str(ws), **given}), in_context_server(MERGE, "plan", {"path": str(ws), **given})
                    assert printed == answered and printed[1] == (not has_map or given.get("section") == "none"), (given, printed, answered)
                (ws / "architecture.json").write_text(json.dumps(levels), encoding="utf-8")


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
    with patch.object(mcp, "contexts", lambda skipped=None: CONTEXTS | {"schemas": [bridged]}):
        server = mcp.server()
    assert server.instructions.splitlines()[1:] == [
        "recipe (platform): search, get, api, overview, facts, evidence",
        "code_style (platform): get",
        "index_workspace (bridged): refresh",
        "find (bridged): schema, text, lookups",
        "describe (bridged): package",
        "merge (bridged): plan",
        "uses (bridged): deps",
    ]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and test() != "skipped":
            print("ok", name)
