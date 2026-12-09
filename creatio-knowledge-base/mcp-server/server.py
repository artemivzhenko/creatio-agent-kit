"""
MCP server exposing the Creatio knowledge base.

All the indexing and ranking lives in kb_index.py; the tool bodies and their
descriptions live in kb_tools/, one module per family group of families.py. This
file is the MCP transport: the guards every call passes, the helpers the modules
share, and the registration of every tool in the published order.

Run directly for stdio:  python server.py
"""

from __future__ import annotations

import os
import json
import re
import sys
import tempfile
from collections import Counter
from functools import wraps
from inspect import signature
from pathlib import Path
from time import perf_counter, strftime

from mcp.types import ToolAnnotations

# The SDK renamed FastMCP to MCPServer in mcp 2.0. Both expose the same .tool()
# decorator and .run(), so one shim covers either version.
try:
    from mcp.server.mcpserver import MCPServer as _Server  # mcp >= 2.0
except ImportError:  # pragma: no cover - older SDK
    from mcp.server.fastmcp import FastMCP as _Server  # mcp 1.x

import tool_stats as stats_log
sys.path.insert(0, str(Path(__file__).resolve().parent))  # stopgap for a venv installed before `families` joined py-modules: goes when the venv is reinstalled
from families import CAPABILITIES, FAMILIES, FOLDED, PROFILES, SEARCH_KEYS  # noqa: E402


def _tools() -> str:
    tools = os.environ.get("KB_TOOLS", "families").strip().lower() or "families"
    if tools not in ("flat", "families"):
        print(f"creatio-kb: unknown KB_TOOLS {tools!r}, publishing the families list (flat or families)", file=sys.stderr)
        return "families"
    return tools


TOOLS = _tools()  # S52-T03/T09: `families` (default) one tool per noun with an `action`, `flat` one tool per function


def _call(tool: str, args: str = "") -> str:
    """How an agent calls `tool` on the published list: `get_recipe(<id>)` on flat, `recipe("get", <id>)` on families."""
    if TOOLS == "families" and tool in FOLDED:
        family, action = next((f, a) for f, acts in FAMILIES.items() for a, t in acts.items() if t == tool)
        return f'{family}("{action}"' + (f", {args})" if args else ")")
    return f"{tool}({args})"


_SEARCH, _STYLE = _call("search_recipes"), _call("get_code_style")
_CLIO_SEARCH, _CLIO_GET = _call("search_recipes", "query, area='Clio'"), _call("get_recipe", "'execute-sql-script'")
_CLIO_BLOCK = _call("get_recipe", "'clio-sql-and-data'")
_FACTS = _call("search_facts", "query")
from kb_index import KnowledgeBase, default_root

mcp = _Server(
    "creatio-kb",
    # A router, not a manual: what the server is, which family to start with,
    # the one rule that must never be missed; the rest lives in the tools'
    # docstrings and answers (S56-T01).
    instructions=(
        "The Creatio knowledge base provides curated development recipes for Classic UI, "
        "Freedom UI, remote modules, mobile and C#. It also provides style guides and platform facts. "
        f"Start with {_SEARCH} for recipes, {_STYLE} for code style and {_FACTS} for facts. "
        f"The Clio area covers CLI workflows and command reference through {_CLIO_SEARCH}. "
        "Check every version-sensitive claim against the facts before writing it."
    ),
)

_register = mcp.tool


def _role() -> str:
    role = os.environ.get("CREATIO_KB_ROLE", "all").strip().lower() or "all"
    if role != "all" and role not in PROFILES:
        print(f"creatio-kb: unknown CREATIO_KB_ROLE {role!r}, registering every tool (dev, tester or all)", file=sys.stderr)
        return "all"
    return role


ROLE = _role()


DEFINED: list[str] = []     # every tool this file defines
REGISTERED: list[str] = []  # the ones the profile let through
_FACT_COUNTS: Counter[str] = Counter()


def _annotations(tools) -> ToolAnnotations:
    risks = {CAPABILITIES[tool][key] for tool in tools for key in ("risk", "write_risk")} - {""}
    return ToolAnnotations(readOnlyHint=risks == {"read"}, destructiveHint="destructive" in risks)


def _site_prerequisites(tool: str, arguments: dict) -> str:
    capability = CAPABILITIES[tool]
    risk = capability["write_risk"] if arguments.get("write") else capability["risk"]
    if capability["scope"] != "site" or risk == "read":
        return ""
    env = arguments["env"].strip()
    project = arguments.get("project", "").strip()
    env_project = env.endswith(".json")
    if env_project and project and Path(env).resolve() != Path(project).resolve():
        return f"refused: {tool} needs env and project to name the same project"
    project = project or (env if env_project else "")
    if not project:
        return f"refused: {tool} needs the site's kind - pass env=<project.json> (or project=) instead of the alias"
    try:
        settings = json.loads(Path(project).read_text(encoding="utf-8-sig"))["environment"]
        if not isinstance(settings, dict):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        return f"refused: {tool} needs a readable project.json environment"
    kind = settings.get("kind")
    for requirement in capability["requires"]:
        if requirement.startswith("kind:"):
            kinds = requirement.removeprefix("kind:").split("|")
            if kind not in kinds:
                declared = kind if isinstance(kind, str) and kind.isidentifier() else "unknown"
                return f"refused: {tool} needs kind {' or '.join(kinds)}, the project says {declared} (project.json environment.kind)"
        elif requirement == "mayBreak" and settings.get("mayBreak") is not True:
            return f"refused: {tool} needs project.json environment.mayBreak=true"
    clio_name = settings.get("clioName")
    if (capability["clio"] or not env_project) and (
        not isinstance(clio_name, str) or not clio_name.strip() or (env and not env_project and env != clio_name)
    ):
        return f"refused: {tool} needs the target to match project.json environment.clioName"
    arguments["env"] = clio_name if capability["clio"] else project
    if "project" in arguments:
        arguments["project"] = project
    return ""


def _guarded(tool, fn, layout=None):
    """Check the declared capability before dispatching a published tool."""
    layout = layout or signature(fn)

    @wraps(fn)
    def invoke(*args, **kwargs):
        start = perf_counter()
        call = layout.bind(*args, **kwargs)
        call.apply_defaults()
        supplied = call.arguments.copy()
        refusal = _site_prerequisites(tool, call.arguments)
        if not refusal:
            @wraps(fn)
            def answer(*args, **kwargs):
                text = fn(*args, **kwargs)
                return _with_facts(tool, text, supplied)

            logged = stats_log.instrument(answer)
            return logged(*call.args, **call.kwargs) if CAPABILITIES[tool]["requires"] else logged(*args, **kwargs)
        if stats_log.enabled():
            folder = stats_log.stats_folder()
            row = {"ts": stats_log.datetime.now().isoformat(timespec="seconds"), "tool": tool,
                   "args": stats_log.lengths(fn, args, kwargs), "chars": len(refusal),
                   "ms": int((perf_counter() - start) * 1000), "truncated": False, "refused": True}
            try:
                folder.mkdir(parents=True, exist_ok=True)
                with (folder / f"{stats_log.date.today().isoformat()}.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row) + "\n")
            except OSError:
                pass
        return refusal

    return invoke


def _with_facts(tool: str, text: str, arguments: dict) -> str:
    """Append matching ledger facts within the space left by the tool's answer."""
    if not isinstance(text, str) or text.startswith(("error:", "refused:")):
        return text
    terms = {word for value in arguments.values() if isinstance(value, str)
             for word in re.findall(r"[\w-]+", value.casefold())}
    if not terms:
        return text
    try:
        attached = [record for record in facts.load() if tool in record.get("attachTo", ())
                    and terms.intersection(name.casefold() for name in record["objects"] + record["kinds"])]
    except (OSError, ValueError):
        return text
    if not attached:
        return text
    project = arguments.get("project") or arguments.get("env", "")
    version = _platform_version(project)
    cap = 600
    if not arguments.get("detail") and arguments.get("part") != "all" and tool in CAPS:
        cap = min(cap, CAPS[tool] - len(text))
    elif tool == "env_sql":
        cap = min(cap, ENV_SQL_CAP - len(text))
    elif tool in ("process_runs", "process_error", "verify_pushed", "schema_layers"):
        cap = min(cap, DETAILS_CAP - len(text))
    lines = []
    for record in sorted(attached, key=lambda record: record.get("severity") != "hard"):
        scope = record["scope"]["platform"]
        if version and scope and not any(version == v or version.startswith(v + ".") for v in scope):
            continue
        fact_id = record["id"]
        statement = " ".join(record["statement"].split())
        line = f'fact {fact_id}: {statement} ({_call("get_recipe", json.dumps(fact_id))})'
        if len(line) + 1 <= cap:
            lines.append(line)
            cap -= len(line) + 1
        if len(lines) == 3:
            break
    if lines and stats_log.enabled():
        _FACT_COUNTS[tool] += len(lines)
    return "\n".join([text, *lines])


def _counted_tool(*args, **kwargs):
    """`mcp.tool()` with every tool's call logged (tool_stats.py: names and sizes, never values) and the role profile applied: a tool
    outside it is not registered, the function stays importable. The one place tools are registered."""
    def wrap(fn):
        DEFINED.append(fn.__name__)
        annotations = _annotations((fn.__name__,))
        if TOOLS == "families" and fn.__name__ in FOLDED:  # a dispatcher below calls it
            return fn
        if ROLE != "all" and fn.__name__ not in PROFILES[ROLE]:
            return fn
        REGISTERED.append(fn.__name__)
        _register(*args, **kwargs, annotations=annotations)(_guarded(fn.__name__, fn))
        return stats_log.instrument(fn)
    return wrap


mcp.tool = _counted_tool

_ROOT: Path = default_root()
_KB: KnowledgeBase | None = None
_FINGERPRINT: tuple[int, float] | None = None


def _fingerprint(root: Path) -> tuple[int, float]:
    """Cheap staleness check: file count plus the newest mtime."""
    count = 0
    newest = 0.0
    for sub in ("code", "no-code"):
        base = root / sub
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in (".js", ".ts", ".cs", ".sql", ".md"):
                count += 1
                newest = max(newest, path.stat().st_mtime)
    return count, newest


def kb() -> KnowledgeBase:
    """Return the index, rebuilding it when the knowledge base changed on disk."""
    global _KB, _FINGERPRINT
    current = _fingerprint(_ROOT)
    if _KB is None or current != _FINGERPRINT:
        _KB = KnowledgeBase(_ROOT)
        _FINGERPRINT = current
    return _KB


def _tools_path() -> None:
    import sys
    tools = str(_ROOT / "no-code" / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)


_tools_path()
from creatio_schemas import facts  # noqa: E402
from creatio_schemas.describe import DEFAULT_LIMIT  # noqa: E402


def _site_fingerprint(project: str, cfg: dict) -> dict:
    """Read the project's local site fingerprint when present."""
    try:
        workspace = (cfg.get("paths") or {}).get("workspace") or cfg["package"]["workspace"]
        file = Path(project).resolve().parent / workspace / ".creatio-env" / f"{cfg['environment']['clioName']}.json"
        return json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _platform_version(project: str) -> str:
    """Prefer the cached platform version to the version declared in the project."""
    if not project.endswith(".json"):
        return ""
    try:
        cfg = json.loads(Path(project).read_text(encoding="utf-8-sig"))
        return _site_fingerprint(project, cfg).get("platformVersion") or cfg["environment"].get("platformVersion", "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def _site_line(project: str) -> str:
    """Format the project's cached site fingerprint for a tool answer."""
    try:
        cfg = json.loads(Path(project).read_text(encoding="utf-8-sig"))
        return f"site {_site_fingerprint(project, cfg)['fingerprint'][:8]}\n"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def _package_path(package: str, project: str = "") -> str:
    """A package folder as given, or a package name looked up under the project's workspace (`paths.workspace` of
    project.json, relative to it) and then under the current folder (`packages/<name>`, `<name>`)."""
    if not package.strip() or (Path(package) / "descriptor.json").is_file():
        return package
    roots = [Path.cwd()]
    if project and Path(project).is_file():
        try:
            config = json.loads(Path(project).read_text(encoding="utf-8-sig"))
            ws = (config.get("package") or {}).get("workspace") or (config.get("paths") or {}).get("workspace")
        except ValueError:
            ws = None
        if ws:
            roots.insert(0, Path(project).resolve().parent / ws)
    for root in roots:
        for candidate in (root / "packages" / package, root / package):
            if (candidate / "descriptor.json").is_file():
                return str(candidate)
    return package


def _site(env: str):
    """The site of every `env` tool: a clio environment name, or a project.json path (its `environment`)."""
    from creatio_schemas.environment import open_environment
    env = env.strip()
    if not env:
        raise ValueError("env must be a clio environment name or a project.json path")
    project = env if env.endswith(".json") else None
    return open_environment(None if project else env, project)


ENV_SQL_CAP = 8000
DETAILS_CAP = 6000
CAPS = {"get_recipe": 12000, "search_recipes": 4000, "get_code_style": 8000, "env_sql": ENV_SQL_CAP, "describe_brief": 8000,  # characters (S54-T03, T10); a longer answer is cut with a `details:` file
        **dict.fromkeys(("process_runs", "process_error", "verify_pushed", "schema_layers", "cases_from_package", "sample_records", "lookup_values",
                         "find_record", "record_context", "record_history", "role_members", "user_roles", "role_diff"), DETAILS_CAP)}

_GUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_NAMED_ID = re.compile(rf"(?<=\S) \({_GUID}\)")  # `Name (guid)`
_RECORD_HEAD = re.compile(rf"^(\S+) ({_GUID})$")  # `UsrOrder <guid>`
_MORE = re.compile(r"^  \.\.\. (\d+) more(?:; next: offset=(\d+))?")


def _ids_last(text: str) -> str:
    """Contract rule 1 for record blocks: `Name (guid)` reads `Name`; a record's `Id` is printed once, as the last line of its block."""
    out, head, body = [], None, []

    def close():
        if head:
            out.extend([head[0], *[l for l in body if not l.startswith("  Id = ")], f"  Id = {head[1]}"])

    for line in _NAMED_ID.sub("", text).split("\n"):
        match = _RECORD_HEAD.match(line)
        if match or not (head and line.startswith("  ") and not line.startswith("  ...")):
            close()
            head, body = match.groups() if match else None, []
            if not match:
                out.append(line)
        else:
            body.append(line)
    close()
    return "\n".join(out)


def _tail(text: str, tool: str, args: str) -> str:
    """Contract rule 2: a `  ... N more` tail reads `showing K of M; next: <the call that continues>`."""
    head, _, last = text.rpartition("\n")
    match = _MORE.match(last)
    if not match:
        return text
    shown = int(match[2]) if match[2] else len(head.split("\n"))
    more = f"offset={shown}" if match[2] else "limit=0"
    return f"{head}\nshowing {shown} of {shown + int(match[1])}; next: {_call(tool, f'{args}, {more}')}"


def _with_details(text: str, cap: int, name: str, *, preview: str | None = None) -> str:
    """Return a line-bounded preview and save an oversize result as JSONL."""
    inline = text if preview is None else preview
    if len(inline) <= cap and (preview is None or len(text) <= cap):
        return inline

    folder = Path(tempfile.gettempdir()) / "creatio-kb"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = strftime("%Y%m%d-%H%M%S")
    sequence = 1
    sql = name == "env_sql"
    lines = text.split("\n") if text else []
    while True:
        path = folder / f"{name}-{stamp}-{sequence}.jsonl"
        try:
            file = path.open("x", encoding="utf-8", newline="\n")
        except FileExistsError:
            sequence += 1
            continue
        with file:
            for line in lines:
                file.write((line if sql else json.dumps(line, ensure_ascii=False)) + "\n")
        break

    details = f"details: {path}"
    if sql:
        details += " (jsonl, one row per line; Read it with limit=)"
    shown = []
    size = rows = 0
    tail = f"showing 0 of {len(lines)} rows; {details}" if sql else details
    for line in inline.split("\n"):
        if sql and line.startswith("  ... "):
            continue
        next_rows = rows + (sql and line.startswith("{"))
        next_tail = f"showing {next_rows} of {len(lines)} rows; {details}" if sql else details
        if size + len(line) + 1 + len(next_tail) > cap:
            break
        shown.append(line)
        size += len(line) + 1
        rows, tail = next_rows, next_tail
    return "\n".join([*shown, tail])


def _answer(env: str, work, limit: int = DEFAULT_LIMIT, *, details: str = "", detail: bool = False, args: str = "") -> str:
    """`work(Environment)` -> text, cut to the tool's `CAPS` size (`detail` lifts it) and to `limit` lines (the tail names the call `tool(args, ...)`
    that continues); a failure is `error: ...`."""
    from creatio_schemas.describe import cut
    _tools_path()
    try:
        text = work(_site(env))
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    if details and not detail:
        text_with_details = _with_details(text, CAPS.get(details, DETAILS_CAP), details)
        if text_with_details != text:
            return text_with_details
    shown = "\n".join(cut(text.splitlines(), limit, "lines")) or "(nothing)"
    return _tail(shown, details, args) if args else shown


# The tools live in kb_tools/, one module per family group (families.py); they are registered here, in the published order.
sys.modules.setdefault("server", sys.modules[__name__])  # the modules `import server`; run as a script this file is __main__
import kb_tools.ci, kb_tools.describe, kb_tools.diff, kb_tools.env, kb_tools.merge  # noqa: E401, E402
import kb_tools.process, kb_tools.push, kb_tools.recipe, kb_tools.spec, kb_tools.stats  # noqa: E401, E402

_ci, _push_liveness = kb_tools.ci._ci, kb_tools.push._push_liveness  # the seams the tests patch: the modules call them as server.<name>
kb_overview = mcp.tool()(kb_tools.recipe.kb_overview)
search_recipes = mcp.tool()(kb_tools.recipe.search_recipes)
get_recipe = mcp.tool()(kb_tools.recipe.get_recipe)
search_facts = mcp.tool()(kb_tools.recipe.search_facts)
fact_evidence = mcp.tool()(kb_tools.recipe.fact_evidence)
find_api = mcp.tool()(kb_tools.recipe.find_api)
get_code_style = mcp.tool()(kb_tools.recipe.get_code_style)
describe_package = mcp.tool()(kb_tools.describe.describe_package)
describe_brief = mcp.tool()(kb_tools.describe.describe_brief)
describe_schema = mcp.tool()(kb_tools.describe.describe_schema)
describe_item = mcp.tool()(kb_tools.describe.describe_item)
spec_validate = mcp.tool()(kb_tools.spec.spec_validate)
spec_scaffold = mcp.tool()(kb_tools.spec.spec_scaffold)
spec_apply = mcp.tool()(kb_tools.spec.spec_apply)
index_workspace = mcp.tool()(kb_tools.describe.index_workspace)
list_lookups = mcp.tool()(kb_tools.describe.list_lookups)
resolve_caption = mcp.tool()(kb_tools.describe.resolve_caption)
find_schema = mcp.tool()(kb_tools.describe.find_schema)
find_text = mcp.tool()(kb_tools.describe.find_text)
schema_deps = mcp.tool()(kb_tools.describe.schema_deps)
schema_impact = mcp.tool()(kb_tools.describe.schema_impact)
merge_plan = mcp.tool()(kb_tools.merge.merge_plan)
merge_layers = mcp.tool()(kb_tools.merge.merge_layers)
merge_package = mcp.tool()(kb_tools.merge.merge_package)
merge_run = mcp.tool()(kb_tools.merge.merge_run)
push_package = mcp.tool()(kb_tools.push.push_package)
env_sql = mcp.tool()(kb_tools.env.env_sql)
describe_table = mcp.tool()(kb_tools.env.describe_table)
env_call = mcp.tool()(kb_tools.env.env_call)
env_odata = mcp.tool()(kb_tools.env.env_odata)
run_process = mcp.tool()(kb_tools.process.run_process)
process_runs = mcp.tool()(kb_tools.process.process_runs)
process_timers = mcp.tool()(kb_tools.process.process_timers)
fire_timer = mcp.tool()(kb_tools.process.fire_timer)
process_error = mcp.tool()(kb_tools.process.process_error)
find_record = mcp.tool()(kb_tools.env.find_record)
record_context = mcp.tool()(kb_tools.env.record_context)
record_history = mcp.tool()(kb_tools.env.record_history)
column_transitions = mcp.tool()(kb_tools.env.column_transitions)
lookup_values = mcp.tool()(kb_tools.env.lookup_values)
sample_records = mcp.tool()(kb_tools.env.sample_records)
make_fixture = mcp.tool()(kb_tools.env.make_fixture)
shell_source = mcp.tool()(kb_tools.describe.shell_source)
env_diff = mcp.tool()(kb_tools.diff.env_diff)
set_feature = mcp.tool()(kb_tools.env.set_feature)
role_members = mcp.tool()(kb_tools.env.role_members)
user_roles = mcp.tool()(kb_tools.env.user_roles)
role_diff = mcp.tool()(kb_tools.env.role_diff)
sys_setting = mcp.tool()(kb_tools.env.sys_setting)
schema_diff = mcp.tool()(kb_tools.diff.schema_diff)
review_download = mcp.tool()(kb_tools.diff.review_download)
verify_pushed = mcp.tool()(kb_tools.push.verify_pushed)
precommit_check = mcp.tool()(kb_tools.push.precommit_check)
ci_check = mcp.tool()(kb_tools.ci.ci_check)
ci_hierarchy = mcp.tool()(kb_tools.ci.ci_hierarchy)
ci_lint = mcp.tool()(kb_tools.ci.ci_lint)
ci_build = mcp.tool()(kb_tools.ci.ci_build)
ci_deploy = mcp.tool()(kb_tools.ci.ci_deploy)
ci_backup = mcp.tool()(kb_tools.ci.ci_backup)
ci_verify = mcp.tool()(kb_tools.ci.ci_verify)
ci_push_all = mcp.tool()(kb_tools.ci.ci_push_all)
who_sets = mcp.tool()(kb_tools.describe.who_sets)
who_reads_message = mcp.tool()(kb_tools.describe.who_reads_message)
page_audit = mcp.tool()(kb_tools.describe.page_audit)
resolve_uid = mcp.tool()(kb_tools.describe.resolve_uid)
schema_layers = mcp.tool()(kb_tools.diff.schema_layers)
schema_snapshot = mcp.tool()(kb_tools.diff.schema_snapshot)
snapshot_compare = mcp.tool()(kb_tools.diff.snapshot_compare)
cases_from_package = mcp.tool()(kb_tools.push.cases_from_package)
tool_stats = mcp.tool()(kb_tools.stats.tool_stats)
report_gap = mcp.tool()(kb_tools.stats.report_gap)


_TYPE_DEFAULT = {str: "", int: 0, bool: False}


def _family_tool(name: str, actions: dict[str, str], enforce: bool = False):
    """The dispatcher of one family: `action` first, then the folded tools' parameters (the shared first one under its own name),
    each call forwarded to the member with the parameters it declares; a value left at the dispatcher's default is not forwarded,
    so the member's own default stays in force."""
    import inspect
    import typing
    from typing import Literal
    members = {action: globals()[tool] for action, tool in actions.items()}
    sigs = {action: inspect.signature(fn) for action, fn in members.items()}
    hints = {action: typing.get_type_hints(fn) for action, fn in members.items()}
    firsts = {next(iter(sig.parameters), None) for sig in sigs.values()}
    shared = firsts.pop() if len(firsts) == 1 else None
    order: list[str] = [shared] if shared else []
    for sig in sigs.values():
        order += [p for p in sig.parameters if p not in order]
    params = [inspect.Parameter("action", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Literal[tuple(actions)])]
    defaults: dict[str, object] = {}
    for p in order:
        have = [(a, sigs[a].parameters[p]) for a in actions if p in sigs[a].parameters]
        kind = hints[have[0][0]].get(p, str)
        member_defaults = [q.default for _, q in have if q.default is not inspect.Parameter.empty]
        required = p == shared and len(member_defaults) == 0
        # one default when every member agrees on it, else the type's empty value
        agreed = member_defaults[0] if len(member_defaults) == len(have) and all(d == member_defaults[0] for d in member_defaults) else _TYPE_DEFAULT.get(kind, None)
        defaults[p] = agreed
        params.append(inspect.Parameter(p, inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=kind,
                                        default=inspect.Parameter.empty if required else agreed))

    def dispatcher(action, *args, **kwargs):
        if action not in actions:
            return f"error: unknown action {action}; actions: {', '.join(actions)}"
        kwargs.update(zip(sigs[action].parameters, args))  # recipe("get", "x"): the extras are the member's own parameters, in its order
        fn = globals()[actions[action]]  # looked up per call: the module's function, as the flat tool is
        send = {}
        for p, q in sigs[action].parameters.items():
            if p in kwargs and not (q.default is not inspect.Parameter.empty and kwargs[p] == defaults[p]):
                send[p] = kwargs[p]
        return _guarded(actions[action], fn, sigs[action])(**send) if enforce else fn(**send)

    dispatcher.__name__ = dispatcher.__qualname__ = name
    dispatcher.__signature__ = inspect.Signature(params, return_annotation=str)
    dispatcher.__annotations__ = {p.name: p.annotation for p in params} | {"return": str}
    clauses = []
    for action, fn in members.items():
        text = " ".join((fn.__doc__ or "").split())
        text = text.split(". ", 1)[1].split(". ")[0]
        if len(text) > 160:  # whole words only
            text = text[:160] if text[160] == " " else text[:160].rsplit(" ", 1)[0]
        clauses.append(f"{action}: {text}")
    dispatcher.__doc__ = f"{SEARCH_KEYS[name]} {name}: " + "; ".join(clauses)
    return dispatcher


if TOOLS == "families":
    for _name, _actions in FAMILIES.items():
        _fn = _family_tool(_name, _actions, enforce=True)
        _in_profile = ROLE == "all" or any(t in PROFILES[ROLE] for t in _actions.values())
        DEFINED.append(_name)
        if _in_profile:
            REGISTERED.append(_name)
            _register(annotations=_annotations(_actions.values()))(_fn)
    DEFINED[:] = [n for n in DEFINED if n not in FOLDED]


def main() -> None:
    """Console entry point: serve over stdio."""
    global _ROOT
    _ROOT = default_root()
    if not (_ROOT / "code").is_dir():
        raise SystemExit(
            f"No knowledge base found at {_ROOT}. "
            "Set CREATIO_KB_ROOT to the folder that contains code/ and no-code/."
        )
    mcp.run()


if __name__ == "__main__":
    main()
