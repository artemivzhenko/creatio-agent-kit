"""The parts put together, and the one table of what both doors offer: a new action is one entry here."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from inspect import Parameter, signature
from pathlib import Path

from crt_ep.application.knowledge import queries
from crt_ep.application.knowledge.queries import KnowledgeBase
from crt_ep.infrastructure.knowledge.folder import Folder, default_root
from crt_ep.interfaces.text import knowledge as text
from crt_ep.interfaces.text.knowledge import Call, Cut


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


def contexts() -> dict[str, list[Action]]:
    """The actions by context. The knowledge base is the folder in CREATIO_KB_ROOT, or the one beside this package."""
    root = Path(os.environ.get("CREATIO_KB_ROOT") or default_root()).expanduser().resolve()
    if not (root / "code").is_dir():
        raise SystemExit(f"No knowledge base at {root}: set CREATIO_KB_ROOT to the folder that holds code/ and no-code/.")
    return {"knowledge": _knowledge(KnowledgeBase(Folder(root)))}


def run(action: Action, arguments: dict, call: Call, cut: Cut) -> tuple[str, bool]:
    """The answer and whether it is an error: one that starts with `error: `, as in the old server. Arguments the action does not take are ignored."""
    given = {argument.name: arguments[argument.name] for argument in action.arguments}
    missing = [argument.name for argument in action.arguments if argument.default is Parameter.empty and not given[argument.name]]
    if missing:
        return f"error: {action.name} needs {missing[0]}", True
    try:
        answer = action.answer(call, cut, **given)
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
