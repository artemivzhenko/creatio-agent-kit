"""The parts put together, and the one table of what both doors offer: a new action is one entry here."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from inspect import Parameter, signature
from pathlib import Path

from crt_ep.application.knowledge import queries
from crt_ep.application.knowledge.queries import KnowledgeBase
from crt_ep.infrastructure.knowledge.folder import Folder, default_root
from crt_ep.interfaces.text import DEFAULT_LIMIT, Call, Cut
from crt_ep.interfaces.text import knowledge as text
from crt_ep.shared.errors import QueryError, RefusedSave, UnreadableFile


@dataclass(frozen=True)
class Action:
    name: str  # the command; an answer hands it to `call` and `cut`
    tool: str  # the server has it as `tool("verb")`
    verb: str
    source: str  # "platform": this package alone; "bridged": it still reads through the old library
    description: str
    answer: Callable[..., str]  # takes `call`, `cut` and its arguments, each a str, int or bool; one without a default is needed, and it is a str

    @property
    def arguments(self) -> list[Parameter]:
        return list(signature(self.answer).parameters.values())[2:]


def _build_knowledge() -> list[Action]:
    root = Path(os.environ.get("CREATIO_KB_ROOT") or default_root()).expanduser().resolve()
    if not (root / "code").is_dir():
        raise FileNotFoundError(f"No knowledge base at {root}: set CREATIO_KB_ROOT to the folder that holds code/ and no-code/.")
    return _knowledge(KnowledgeBase(Folder(root)))


def _index_door():
    from crt_ep.interfaces import index  # bridged: loaded on the first call, not at start
    return index


def _index() -> list[Action]:
    def refresh(call: Call, cut: Cut, path: str, rebuild: bool = False, stats: bool = False, env: str = "", project: str = "") -> str:
        return _index_door().index_workspace(path, rebuild=rebuild, stats=stats, env=env or None, project=project or None, call=call, cut=cut)

    def find_schema(call: Call, cut: Cut, path: str, schema: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
        return _index_door().find_schema(path, schema, limit=limit, offset=offset, call=call, cut=cut)

    def find_text(call: Call, cut: Cut, path: str, pattern: str, kind: str = "", context: int = 0, limit: int = DEFAULT_LIMIT) -> str:
        return _index_door().find_text(path, pattern, kind=kind, context=context, limit=limit, call=call, cut=cut)

    def lookups(call: Call, cut: Cut, path: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
        return _index_door().lookups(path, limit=limit, offset=offset, call=call, cut=cut)

    def package(call: Call, cut: Cut, package: str, kind: str = "") -> str:
        return _index_door().package_lines(package, kind=kind, call=call, cut=cut)

    return [
        Action("index", "index_workspace", "refresh", "bridged",
               "build or refresh the package index of a workspace or package; `rebuild` starts anew, `stats` adds the store's size and rows, `env` adds the site's extra columns and schemas, `project` picks the platform version",
               refresh),
        Action("find", "find", "schema", "bridged",
               "where a schema lives and what touches it: package, kind, files, bindings, what it depends on and who uses it; uncertain mentions are unconfirmed text or string hits, so read the source before acting on them",
               find_schema),
        Action("find-text", "find", "text", "bridged",
               "a regex over the lines of every indexed file; `kind` keeps one kind (or `resource` for resource XML), `context` adds lines around each hit",
               find_text),
        Action("lookups", "find", "lookups", "bridged",
               "every lookup object of a workspace or package: parent chain, own columns, data bindings and users",
               lookups),
        Action("package", "describe", "package", "bridged",
               "one line per schema of a package or workspace: kind, name, caption, summary; `kind='error'` lists those of which something could not be read",
               package),
    ]


def _merge() -> list[Action]:
    def plan(call: Call, cut: Cut, path: str, section: str = "", of: str = "", limit: int = DEFAULT_LIMIT, offset: int = 0, map: str = "") -> str:
        from crt_ep.interfaces import merge  # bridged: it asks the index, which is loaded on the first call
        return merge.show_plan(path, section=section, of=of, limit=limit, offset=offset, map=map, call=call, cut=cut)

    return [
        Action("plan", "merge", "plan", "bridged",
               "what would happen when the packages of a workspace are put together as its architecture.json says, and what stands against it; writes nothing. Without more, one page; `section` is upward, order, gaps, "
               "files, lines, packages, folds, names or objects; `of` keeps what has to do with a package, a schema or a path, and `limit` and `offset` page such an answer; `map` is another file than architecture.json", plan),
    ]


_BUILDERS: tuple[tuple[str, Callable[[], list[Action]]], ...] = (
    ("knowledge", _build_knowledge),
    ("index", _index),
    ("merge", _merge),
)


def contexts(skipped: list[str] | None = None) -> dict[str, list[Action]]:
    """The actions by context. A context that cannot be built is left out and its reason appended to `skipped`; with none at all the program ends."""
    offered: dict[str, list[Action]] = {}
    reasons: list[str] = []
    for name, build in _BUILDERS:
        try:
            offered[name] = build()
        except Exception as error:  # one missing context must not stop the others
            reasons.append(f"{name}: {error}")
    if not offered:
        raise SystemExit("\n".join(reasons))
    if skipped is not None:
        skipped.extend(reasons)
    return offered


def run(action: Action, arguments: dict, call: Call, cut: Cut) -> tuple[str, bool]:
    """The answer and whether it is an error: one that starts with `error: `, as in the old server. Arguments the action does not take are ignored."""
    given = {argument.name: arguments[argument.name] for argument in action.arguments}
    missing = [argument.name for argument in action.arguments if argument.default is Parameter.empty and not given[argument.name]]
    if missing:
        return f"error: {action.name} needs {missing[0]}", True
    try:
        answer = action.answer(call, cut, **given)
    except (UnreadableFile, RefusedSave, QueryError) as error:  # they say in their own words what is wrong
        return f"error: {error}", True
    except Exception as error:  # whatever stops one call must not stop the next
        return f"error: {type(error).__name__}: {error}", True
    return answer, answer.startswith("error: ")


def _knowledge(kb: KnowledgeBase) -> list[Action]:
    # `limit` 0 means "not given", as in the old server: the two actions that share it have different defaults.
    def search(call: Call, cut: Cut, query: str = "", area: str = "", limit: int = 0, offset: int = 0) -> str:
        return text.search(queries.search(kb, query, area, limit or queries.PAGE_SIZE, offset), call, cut)

    def get(call: Call, cut: Cut, recipe_id: str, part: str = "", detail: bool = False) -> str:
        return text.get(queries.get(kb, recipe_id, part, detail), call, cut)

    def api(call: Call, cut: Cut, symbol: str, limit: int = 0) -> str:
        return text.api(symbol, queries.api(kb, symbol, limit or 10), call)

    def overview(call: Call, cut: Cut) -> str:
        return text.overview(queries.overview(kb), call)

    def facts(call: Call, cut: Cut, query: str = "", object: str = "", kind: str = "", version: str = "") -> str:
        return text.facts(queries.facts(kb, query, object, kind, version))

    def evidence(call: Call, cut: Cut, id: str) -> str:
        return text.evidence(queries.evidence(kb, id))

    def style(call: Call, cut: Cut, section: str = "", guide: str = "csharp", detail: bool = False) -> str:
        return text.style(queries.style(kb, section, guide, detail), call, cut)

    return [
        Action("search", "recipe", "search", "platform",
               "find recipes by task, API name or symptom, before writing any Creatio code; `area` is ClassicUI, FreedomUI, RemoteModule, Mobile, Backend, SQL, "
               "Clio or Tools, and without a `query` it is listed; `limit` is 8, at most 25, counted from `offset`", search),
        Action("get", "recipe", "get", "platform",
               "read a recipe by the id a search gave, or a platform fact by its id; without more, the summary and the traps; `part` is summary, code, traps or all; "
               "`detail` gives the whole file", get),
        Action("api", "recipe", "api", "platform", "find the recipes that use an API `symbol`, the most frequent user first; `limit` is 10, at most 25", api),
        Action("overview", "recipe", "overview", "platform", "see the areas and topics and how many recipes each holds", overview),
        Action("facts", "recipe", "facts", "platform",
               "search the platform facts by claim or detail, before writing any claim that depends on the version; narrow by stock `object`, schema `kind` or exact platform `version`", facts),
        Action("evidence", "recipe", "evidence", "platform", "read the paragraphs that support a platform fact, by its `id`", evidence),
        Action("style", "code_style", "get", "platform",
               "read the code style before writing or reviewing code; `guide` is csharp or frontend; without more, its headings; `section` is a number or words "
               "of a heading; `detail` gives the whole guide or section", style),
    ]
