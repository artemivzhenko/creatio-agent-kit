"""Knowledge answers."""

import json
from collections.abc import Callable

from crt_ep.application.knowledge.queries import PAGE_SIZE, Fact, Facts, Guide, Overview, Page, Selection
from crt_ep.application.knowledge.recipes import Recipe

# call(action, None) gives the action name alone for use in prose, call(None, args) the arguments alone.
Call = Callable[[str | None, str | None], str]
Cut = Callable[[str, str], str]


def _uncut(action: str, text: str) -> str:
    return text


def overview(base: Overview, call: Call) -> str:
    clio_search = call("search", "query, area='Clio'")
    clio_get = call("get", "'execute-sql-script'")
    clio_block = call("get", "'clio-sql-and-data'")
    csharp, frontend = call(None, "guide='csharp'"), call(None, "guide='frontend'")
    lines = [
        f"Creatio knowledge base at {base.place}", f"{base.count} recipes.",
        *([f"{len(base.unreadable)} more could not be read:", *(f"   {line}" for line in base.unreadable)] if base.unreadable else []),
        f"Before writing Creatio code, search with {call('search', '')} and read the full example with {call('get', '<id>')}.",
        f"Read {call('style', '')} before writing or reviewing code. Use {csharp} for C# and {frontend} for client code.",
        f"For Clio, {clio_search} finds block skills and command references. "
        f"{clio_get} shows syntax, options and examples. {clio_block} shows workflows and verified traps.",
        "",
    ]
    for area, topics in base.areas.items():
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


def search(result: Page, call: Call, cut: Cut = _uncut) -> str:
    query, area, offset = result.query, result.area, result.offset
    if not result.total:
        word = query.split()[0] if query.split() else "lookup"
        return (
            f'No recipe matched "{query}"'
            + (f" in area {area}" if area else "")
            + f".\nTry fewer or more general words, or call {call('overview', None)} to see what exists.\n"
            + f"try: {call('search', repr(word))}"
        )
    if result.single:
        recipe = result.single.recipe
        return f'1 recipe for "{query}": [{recipe.area}] {recipe.id}\n\n' + get(result.single, call, cut)
    page = result.recipes
    lines = []
    for recipe in page:
        sentence = recipe.summary(300).split(". ")[0][:160] if recipe.description.strip() else recipe.title
        lines.append(f"{recipe.id} [{recipe.area}] {sentence}")
    if offset + len(page) < result.total:
        args = ["query"] if query.strip() else []
        if area:
            args.append(f"area={area!r}")
        if result.limit != PAGE_SIZE:
            args.append(f"limit={result.limit}")
        args.append(f"offset={offset + len(page)}")
        lines.append(f"showing {len(page)} of {result.total}; next: {call('search', ', '.join(args))}")
    lines.append(f"Use {call('get', '<id>')} to read the full recipe with its code.")
    return cut("search", "\n".join(lines))


def get(result: Selection | Fact, call: Call, cut: Cut = _uncut) -> str:
    if isinstance(result, Fact):
        if result.record is None:
            return f"No fact with id {result.name}.\ntry: {call('facts', repr('ledger'))}"
        return json.dumps({**result.record, "evidencePath": result.path}, ensure_ascii=False)
    recipe, recipe_id = result.recipe, result.name
    if recipe is None:
        twins = result.twins
        if twins:
            lines = [f'"{recipe_id}" exists in more than one area. Pick one:', ""]
            lines += [f"[{r.area}] {r.id}" for r in twins]
            lines.append(f"try: {call('get', repr(twins[0].id))}")
            return "\n".join(lines)
        return (
            f'No recipe with id "{recipe_id}". '
            f"Use {call('search', None)} to find the right id.\n"
            f"try: {call('search', repr(recipe_id.rsplit('/', 1)[-1]))}"
        )
    if result.error:
        return f"error: {result.error}\ntry: " + call("get", repr(recipe.id) + ', part="code"')
    content = result.content
    if not content and result.part != "all":
        content = f"(this recipe has no {result.part} part)"
    text = _header(recipe) + content
    if result.size is not None:
        new = [line for line in result.traps.splitlines() if line not in text]
        if new:
            text += "\n\n" + "\n".join(new)
        text = text.rstrip() + f"\n\ncode: {result.size} lines - " + call("get", repr(recipe.id) + ', part="code"')
    text = text.rstrip()
    if not result.whole:
        text = cut("get", text)
    return text + (
        f"\n\nnext: {call('style', 'guide=<guide>')} before writing code. "
        "Use 'csharp' for C# and 'frontend' for client code."
    )


def _header(recipe: Recipe) -> str:
    return (
        f"# {recipe.title}\n"
        f"area: {recipe.area}"
        + (f" / {recipe.topic}" if recipe.topic else "")
        + f"\nfile: {recipe.path}\n"
        + "-" * 70
        + "\n"
    )


def facts(result: Facts) -> str:
    cap = None if result.by_id else 400
    lines = [f'{record["id"]} [{record["status"]}] {record["statement"]} {_clip(" ".join(record["detail"].split()), cap)}'.rstrip()
             for record in result.records]
    return "\n".join(lines) or "No facts matched."


def _clip(text: str, cap: int | None) -> str:
    return text if cap is None or len(text) <= cap else text[:cap].rsplit(" ", 1)[0] + " ..."


def evidence(result: Fact) -> str:
    record, path, id = result.record, result.path, result.name
    if record is None:
        return f"No fact with id {id}."
    if path is None:
        return f'{record["id"]} has no local evidence card.'
    if not result.paragraphs:
        return f'{record["id"]} evidence card {record["card"]} contains no explicit reference to the fact.'
    card = Recipe(id=record["card"], title=record["card"], area="Evidence", topic="",
                  path=path, description="")
    return _header(card) + "\n\n".join(result.paragraphs)


def api(symbol: str, hits: list[tuple[Recipe, int]], call: Call) -> str:
    if not hits:
        return (
            f'No recipe mentions "{symbol}". '
            f"It may be spelled differently - try {call('search', None)} with a description instead."
        )
    lines = [f'Recipes using "{symbol}":', ""]
    for recipe, count in hits:
        lines.append(f"[{recipe.area}] {recipe.id}   ({count} mention(s))")
        lines.append(f"    {recipe.title}")
    lines.append("")
    lines.append(f"Use {call('get', '<id>')} to read one.")
    return "\n".join(lines)


def style(result: Guide, call: Call, cut: Cut = _uncut) -> str:
    guide, section, text = result.name, result.section, result.text
    if text is None:
        return (f"No {guide} guide next to the knowledge base (csharp = CREATIO_CODE_STYLE.md, frontend = CREATIO_FRONTEND_CODE_STYLE.md).\n"
                f"try: {call('style', 'guide=' + repr('csharp'))}")
    if not result.found:
        return f'No section matches "{section}".\ntry: {call("style", "guide=" + repr(guide))}'
    if result.cut:
        text = cut("style", text.rstrip())
    return text.rstrip() + "\n\nnext: " + call("style", f"guide={guide!r}, section=<heading>")
