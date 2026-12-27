# frozen: ported to crt_ep/application/knowledge/{queries,facts,style}.py, crt_ep/interfaces/text/knowledge.py on 2026-12-27 (S76-T01)
"""The recipe and code_style families: recipes, facts, the API index and the code style guides."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import math
import re

from creatio_schemas import facts
from kb_index import Recipe
from kb_index import recipe_part
from kb_index import tokenize

import server


def kb_overview() -> str:
    """Recipe index: overview - browse areas and recipe counts.
    Map of the Creatio knowledge base: areas, topics and how many recipes each holds.

    Call this first when you do not know what the knowledge base covers. For a
    concrete task, go straight to search_recipes instead.
    """
    base = server.kb()
    lines = [
        f"Creatio knowledge base at {base.root}", f"{len(base.recipes)} recipes.",
        f"Before writing Creatio code, search with {server._SEARCH} and read the full example with {server._call('get_recipe', '<id>')}.",
        f"Read {server._STYLE} before writing or reviewing code. Use guide='csharp' for C# and guide='frontend' for client code.",
        f"For Clio, {server._CLIO_SEARCH} finds block skills and command references. "
        f"{server._CLIO_GET} shows syntax, options and examples. {server._CLIO_BLOCK} shows workflows and verified traps.",
        "",
    ]
    for area, topics in base.areas().items():
        lines.append(f"{area} ({sum(topics.values())})")
        for topic, count in topics.items():
            lines.append(f"   {count:>3}  {topic}")
        lines.append("")
    lines.append(
        "Areas: ClassicUI (Creatio 7.x pages, details, sections), "
        "FreedomUI (8.x pages), RemoteModule (Angular custom view elements), "
        "Mobile (Mobile SDK handler modules), Backend (C# server code), SQL, "
        "Clio (the clio CLI: one skill per functional block at the root and one "
        "reference page per command under reference/), "
        "Tools (tools/<name> - the file toolkits that build processes, business "
        "rules, objects and SQL scripts as package files). "
        "RemoteModule and Mobile recipes each sit next to a copyable project "
        "folder named in the recipe header."
    )
    return "\n".join(lines)


def search_recipes(query: str, area: str = "", limit: int = 8, offset: int = 0) -> str:
    """Recipe search: search - find implementation examples by task.
    Find knowledge base recipes for a Creatio task, by keyword, API name or symptom - ALWAYS before writing Creatio code
    (the recipes carry the idioms, naming rules and known traps of this codebase). `query` in plain words
    ("filter a lookup field", "crt.OpenLookupPageRequest"); `area` narrows to ClassicUI, FreedomUI, RemoteModule, Mobile,
    Backend, SQL, Clio or Tools (empty searches everything: Classic and Freedom often have one recipe each for the same
    task). One line per hit: id, area, the first sentence; `limit` (default 8, at most 25) hits a page, `offset` continues
    (the tail says `showing N of M; next: ...`). The recipe itself when exactly one matches; an empty `query` with an `area`
    lists the area; `get_recipe` reads one.
    """
    base = server.kb()
    limit, offset = max(1, min(limit, 25)), max(offset, 0)
    results = [(r, 0.0) for r in base.list(area=area)] if area and not query.strip() else base.search(query, area=area or None, limit=25)
    if not results:
        word = query.split()[0] if query.split() else "lookup"
        return (
            f'No recipe matched "{query}"'
            + (f" in area {area}" if area else "")
            + ".\nTry fewer or more general words, or call kb_overview to see what exists.\n"
            + f"try: {server._call('search_recipes', repr(word))}"
        )
    if len(results) == 1:
        return f"1 recipe for \"{query}\": [{results[0][0].area}] {results[0][0].id}\n\n" + server.get_recipe(results[0][0].id)
    page = results[offset:offset + limit]
    lines = []
    for recipe, _ in page:
        sentence = recipe.summary(300).split(". ")[0][:160] if recipe.description.strip() else recipe.title
        lines.append(f"{recipe.id} [{recipe.area}] {sentence}")
    if offset + len(page) < len(results):
        lines.append(f"showing {len(page)} of {len(results)}; next: {server._call('search_recipes', f'query, offset={offset + len(page)}')}")
    lines.append(f"Use {server._call('get_recipe', '<id>')} to read the full recipe with its code.")
    return server._with_details("\n".join(lines), server.CAPS["search_recipes"], "search_recipes")


def get_recipe(recipe_id: str, part: str = "", detail: bool = False) -> str:
    """Recipe content: get - read a summary, code, or a specific part.
    The text of one recipe. By default the concise form: the summary and the traps (the Trap / Do not / Verified / Gap lines)
    plus one line naming the size of the code. `part`: `code` (the code or the fenced blocks), `traps`, `summary` (the
    header) or `all`; `detail=true` or `part="all"` answers the whole recipe. `recipe_id`: the id search_recipes gave
    (`Frontend/ClassicUI/Fields/HowToFilterLookupField`); a bare file name when unambiguous; for clio a command name
    (`execute-sql-script`), a block skill (`clio-sql-and-data`) or a file toolkit (`tools/objects` ... `tools/uitests`).
    The code is a template: schema and column names and the generated attribute suffixes are replaced with the project's.
    A platform fact id returns its ledger record and evidence card path. An answer is cut at 12000 characters
    (the tail names a `details:` file) unless `detail=true` or `part="all"`.
    """
    if facts.FACT_ID.fullmatch(recipe_id):
        record, path = _fact_record(recipe_id)
        if record is None:
            return f"No fact with id {recipe_id}.\ntry: {server._call('search_facts', repr('ledger'))}"
        return json.dumps({**record, "evidencePath": path.relative_to(server._ROOT.parent).as_posix() if path else None},
                          ensure_ascii=False)
    base = server.kb()
    recipe = base.get(recipe_id)
    if recipe is None:
        twins = base.same_name(recipe_id)
        if twins:
            lines = [f'"{recipe_id}" exists in more than one area. Pick one:', ""]
            lines += [f"[{r.area}] {r.id}" for r in twins]
            lines.append(f"try: {server._call('get_recipe', repr(twins[0].id))}")
            return "\n".join(lines)
        return (
            f'No recipe with id "{recipe_id}". '
            "Use search_recipes to find the right id.\n"
            f"try: {server._call('search_recipes', repr(recipe_id.rsplit('/', 1)[-1]))}"
        )
    whole = detail or part == "all"
    text = _recipe_text(recipe, part or "all") if part or whole else _concise_recipe(recipe)
    if text.startswith("error:"):
        return f"{text}\ntry: " + server._call("get_recipe", repr(recipe.id) + ', part="code"')
    text = text.rstrip()
    if not whole:
        text = server._with_details(text, server.CAPS["get_recipe"], "get_recipe")
    return text + (
        f"\n\nnext: {server._call('get_code_style', 'guide=<guide>')} before writing code. "
        "Use 'csharp' for C# and 'frontend' for client code."
    )


def _concise_recipe(recipe: Recipe) -> str:
    """The summary, the traps it does not already hold, and one line that names the size of the code and the call that reads it."""
    text = _recipe_text(recipe, "summary")
    traps = recipe_part(recipe, "traps")
    new = [line for line in traps.splitlines() if line not in text]
    if not traps.startswith("(this recipe has no") and new:
        text += "\n\n" + "\n".join(new)
    code = recipe_part(recipe, "code")
    size = 0 if code.startswith("(this recipe has no") else len(code.splitlines())
    return text.rstrip() + f"\n\ncode: {size} lines - " + server._call("get_recipe", repr(recipe.id) + ', part="code"')


def _recipe_text(recipe: Recipe, part: str = "all") -> str:
    header = (
        f"# {recipe.title}\n"
        f"area: {recipe.area}"
        + (f" / {recipe.topic}" if recipe.topic else "")
        + f"\nfile: {recipe.rel_path}\n"
        + "-" * 70
        + "\n"
    )
    try:
        return header + recipe_part(recipe, part)
    except ValueError as e:
        return f"error: {e}"


def _fact_record(id: str) -> tuple[dict | None, Path | None]:
    record = next((record for record in facts.load() if record["id"] == id.upper()), None)
    if record is None or not record["card"]:
        return record, None
    story, task = record["card"].split("-")
    tasks = server._ROOT.parent / "dev" / "tasks"
    for folder in (tasks, tasks / "done"):
        path = next(iter(sorted(folder.glob(f"{story}-*/{task}-*.md"))), None)
        if path is not None:
            return record, path
    return record, None


def search_facts(query: str, object: str = "", kind: str = "", version: str = "") -> str:
    """Fact search: search - find platform facts by claim or detail.
    Search platform facts by claim or detail. Filter by stock object, schema kind or exact version."""
    fact_id = query.strip().upper()
    terms = set() if facts.FACT_ID.fullmatch(fact_id) else set(tokenize(query))
    candidates = []
    for record in facts.load():
        if object and object.casefold() not in {name.casefold() for name in record["objects"]}:
            continue
        if kind and kind.casefold() not in {name.casefold() for name in record["kinds"]}:
            continue
        if version and version not in record["scope"]["platform"]:
            continue
        candidates.append(record)
    if facts.FACT_ID.fullmatch(fact_id):
        candidates = [record for record in candidates if record["id"] == fact_id]
    elif query.strip():
        candidates = _rank_facts(candidates, terms)
    # S68-T07: 60 of the facts carry a title for a statement ("Who a process runs as."); the answer is the detail
    cap = None if facts.FACT_ID.fullmatch(fact_id) else 400
    lines = [f'{record["id"]} [{record["status"]}] {record["statement"]} {_clip(" ".join(record["detail"].split()), cap)}'.rstrip()
             for record in candidates[:10]]
    return "\n".join(lines) or "No facts matched."


def _clip(text: str, cap: int | None) -> str:
    return text if cap is None or len(text) <= cap else text[:cap].rsplit(" ", 1)[0] + " ..."


def _rank_facts(records: list[dict], terms: set[str]) -> list[dict]:
    """Rank matching statements and details by BM25."""
    if not records:
        return []
    documents = [Counter(tokenize(f'{record["statement"]} {record["detail"]}')) for record in records]
    lengths = [sum(document.values()) for document in documents]
    average = sum(lengths) / len(lengths) or 1
    frequencies = Counter(term for document in documents for term in terms & document.keys())
    weights = {term: math.log(1 + (len(records) - count + 0.5) / (count + 0.5))
               for term, count in sorted(frequencies.items())}
    scores = []
    for document, length in zip(documents, lengths):
        norm = 1.2 * (0.25 + 0.75 * length / average)
        scores.append(sum(weight * 2.2 * document[term] / (document[term] + norm)
                          for term, weight in weights.items()))
    order = sorted(range(len(records)), key=scores.__getitem__, reverse=True)
    return [records[index] for index in order if scores[index]]


def fact_evidence(id: str) -> str:
    """Fact evidence: read - locate supporting card paragraphs.
    Read evidence card paragraphs that mention a platform fact."""
    record, path = _fact_record(id)
    if record is None:
        return f"No fact with id {id}."
    if path is None:
        return f'{record["id"]} has no local evidence card.'
    source = path.read_text(encoding="utf-8-sig")
    mention = re.compile(rf"(?<![\w-]){re.escape(record['id'])}(?!\w|\.\d)")
    paragraphs = [paragraph for paragraph in re.split(r"\n\s*\n", source) if mention.search(paragraph)]
    if not paragraphs:
        return f'{record["id"]} evidence card {record["card"]} contains no explicit reference to the fact.'
    card = Recipe(id=record["card"], title=record["card"], area="Evidence", topic="",
                  path=str(path), rel_path=path.relative_to(server._ROOT.parent).as_posix(),
                  description="", source="\n\n".join(paragraphs))
    return _recipe_text(card)


def find_api(symbol: str, limit: int = 10) -> str:
    """Recipe API references: find - locate recipes that use a symbol.
    Reverse lookup: which recipes use a given Creatio API symbol.

    Use this when you already have a symbol in hand and want to see it used
    correctly - from a code review, an error message, or existing project code.

    symbol: an API name such as "crt.OpenLookupPageRequest", "EntitySchemaQuery",
            "UseAdminRights", "LookupMultiAddMixin", "ProcessModuleUtilities".
            A bare name also matches a dotted one ("OpenLookupPageRequest" finds
            "crt.OpenLookupPageRequest").

    Returns the recipes that mention it, the most frequent user first.
    """
    base = server.kb()
    hits = base.find_api(symbol, limit=max(1, min(limit, 25)))
    if not hits:
        return (
            f'No recipe mentions "{symbol}". '
            "It may be spelled differently - try search_recipes with a description instead."
        )
    lines = [f'Recipes using "{symbol}":', ""]
    for recipe, count in hits:
        lines.append(f"[{recipe.area}] {recipe.id}   ({count} mention(s))")
        lines.append(f"    {recipe.title}")
    lines.append("")
    lines.append(f"Use {server._call('get_recipe', '<id>')} to read one.")
    return "\n".join(lines)


def get_code_style(section: str = "", guide: str = "csharp", detail: bool = False) -> str:
    """Code style: get - read a guide or section.
    The code style and architecture guides of Creatio code, derived from the platform's own sources.

    guide="csharp" (default): back-end C# - formatting (tabs, CRLF, #region layout), naming, DI via
    [DefaultBinding], error handling, logging, concurrency, XML docs, a review checklist.
    guide="frontend": client code - Classic UI schemas (define, attributes, messages, methods, diff,
    business rules, JSDoc tags), Freedom UI schemas (viewConfigDiff, handlers, requests, validators,
    converters), the Angular remote modules and the mobile handler modules, a review checklist.

    Read the right guide BEFORE writing or reviewing Creatio code: recipes show WHAT to call;
    the guide says how the code must look.

    section: optional - a section number ("4") or words from its heading ("logging", "review checklist").
             Empty answers the headings of the guide; a heading answers that one section.
    detail:  true answers the whole guide when no section is given and lifts the cap of 8000 characters.
    """
    text = server.kb().code_style(section, guide)
    if text is None:
        return (f"No {guide} guide next to the knowledge base (csharp = CREATIO_CODE_STYLE.md, frontend = CREATIO_FRONTEND_CODE_STYLE.md).\n"
                f"try: {server._call('get_code_style', 'guide=' + repr('csharp'))}")
    if not text:
        return f'No section matches "{section}".\ntry: {server._call("get_code_style", "guide=" + repr(guide))}'
    if not section.strip() and not detail:
        text = "\n".join(line for line in text.splitlines() if line.startswith("## "))
    elif not detail:
        text = server._with_details(text.rstrip(), server.CAPS["get_code_style"], "get_code_style")
    return text.rstrip() + "\n\nnext: " + server._call("get_code_style", f"guide={guide!r}, section=<heading>")
