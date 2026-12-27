"""Byte comparisons of knowledge answers on a fixed checkout."""

import json
import os
import re
import sys
from collections import Counter
from functools import partial
from pathlib import Path
from types import ModuleType

from run import Case, TREES

ROOT = TREES["current"].parents[1]
QUESTIONS = ROOT.parent / "dev/benchmark/kb-questions.md"
TOOLS = dict(overview="kb_overview", get="get_recipe", search="search_recipes", api="find_api",
             facts="search_facts", evidence="fact_evidence", style="get_code_style")
QUERIES = {
    "ClassicUI": ["filter a lookup field", "how to filter a lookup field"],
    "FreedomUI": ["upload file freedom ui"],
    "Backend": ["EntitySchemaQuery pagination", "event listener prevent save"],
    "Mobile": ["mobile request handler module"],
    "RemoteModule": ["custom angular component remote module", "freedom ui request handler remote module scopes"],
    "Clio": ["execute sql script", "run sql script with clio", "process must be published", "IsChanged before push-pkg"],
    "Tools": ["add a column to an object as package files", "rename a schema", "create a package sql script view",
              "business rule required field page", "scaffold entity", "data binding rows", "push package", "describe schema"],
}


def cut(action, text):
    return f"<{action}>{text}</{action}>"


class StandIn:
    def __init__(self, *args, **kwargs):
        pass

    def tool(self, *args, **kwargs):
        return lambda fn: fn


def next_page(text, named, query="", area="", limit=8, offset=0):
    size = max(1, min(limit, 25))
    old = f'next: recipe("search", query, offset={max(offset, 0) + size})'
    args = ("query, " if query.strip() else "") + (f"area={area!r}, " if area else "") + (f"limit={size}, " if size != 8 else "")
    if args != "query, " and old in text:
        named["next page keeps search arguments"] += 1
        return text.replace(old, old.replace("query, ", args))
    return text


def current(mode):
    # run.py gives this side its own temporary working directory.
    os.environ.update(KB_TOOLS=mode, CREATIO_KB_STATS_DIR=str(Path.cwd()), CREATIO_KB_ROOT=str(ROOT))
    for name in ("mcp", "mcp.types", "mcp.server", "mcp.server.mcpserver"):
        sys.modules[name] = ModuleType(name)
    sys.modules["mcp.types"].ToolAnnotations = StandIn
    sys.modules["mcp.server.mcpserver"].MCPServer = StandIn
    sys.path.insert(0, str(ROOT / "mcp-server"))
    import server
    from kb_tools import recipe
    from creatio_schemas import facts

    actions = {tool: action for action, tool in TOOLS.items()}
    server._with_details = lambda text, cap, name: cut(actions[name], text)
    if mode == "folder":
        from kb_index import KnowledgeBase

        root, changed = sample(server._fingerprint)
        base = KnowledgeBase(root)
        server.kb = lambda: base
        named = Counter()
        skipped = []
        for line in base.skipped:
            path, reason = line.split(": ", 1)
            skipped.append(Path(path).relative_to(root).as_posix() + ": " + reason)
            named["relative skipped path"] += 1
        outside = "../UsrGuide.md"
        old = recipe.get_code_style("", outside)
        assert old.startswith("## Order")
        # The new reader answers this existing outside guide just like a missing guide.
        refused = recipe.get_code_style("", "../UsrMissing.md").replace("../UsrMissing.md", outside)
        named["outside guide refused"] += 1
        assert named == {"relative skipped path": 2, "outside guide refused": 1}
        return json.dumps([changed, skipped, refused, recipe.get_code_style()]).encode()
    base = server.kb()
    server.kb = lambda: base
    ask = {key: getattr(recipe, tool) for key, tool in TOOLS.items()}
    named = Counter()
    ask["search"] = lambda *args: next_page(recipe.search_recipes(*args), named, *args)
    result = answers(mode, base.recipes, base.skipped, base.areas(), facts.load(), ask)
    assert named["next page keeps search arguments"] == (0 if mode == "flat" else 27), named
    return result


def sample(fingerprint):
    root = Path.cwd() / "UsrPkg"
    area = root / "code/Frontend/Mobile"
    area.mkdir(parents=True)
    (root.parent / "UsrGuide.md").write_bytes(b"## Order")
    (root / "CREATIO_CODE_STYLE.md").write_bytes(b"# Order")
    (area / "UsrOrder.ts").write_bytes(b"run()")
    before = fingerprint(root)
    bad = area / "UsrLead.ts"
    bad.write_bytes(b"\xff")
    os.utime(bad, (before[1] - 60,) * 2)
    return root, fingerprint(root) != before


def new(mode):
    from crt_ep.application.knowledge import queries
    from crt_ep.infrastructure.knowledge.folder import Folder, default_root
    from crt_ep.interfaces.text import knowledge as text

    def call(action, args):
        if action is None:
            return args
        if args is None:
            return TOOLS[action]
        if mode == "flat":
            return f"{TOOLS[action]}({args})"
        family, verb = {"style": ("code_style", "get"), "facts": ("recipe", "facts")}.get(action, ("recipe", action))
        return f'{family}("{verb}"' + (f", {args})" if args else ")")

    if mode == "folder":
        root, changed = sample(lambda path: Folder(path).version())
        kb = queries.KnowledgeBase(Folder(root))
        refused = text.style(queries.style(kb, "", "../UsrGuide.md"), call, cut)
        return json.dumps([changed, kb.inventory()[1], refused, text.style(queries.style(kb), call, cut)]).encode()
    source = Folder(default_root())
    version = source.version()
    source.version = lambda: version
    kb = queries.KnowledgeBase(source)
    return answers(mode, *kb.inventory(), queries.overview(kb).areas, source.records(), {
        "overview": lambda: text.overview(queries.overview(kb), call),
        "get": lambda *args: text.get(queries.get(kb, *args), call, cut),
        "search": lambda *args: text.search(queries.search(kb, *args), call, cut),
        "api": lambda symbol, *args: text.api(symbol, queries.api(kb, symbol, *args), call),
        "style": lambda *args: text.style(queries.style(kb, *args), call, cut),
        "facts": lambda *args: text.facts(queries.facts(kb, *args)),
        "evidence": lambda name: text.evidence(queries.evidence(kb, name)),
    })


def answers(mode, recipes, skipped, areas, records, ask):
    get, search, api, style = (ask[key] for key in ("get", "search", "api", "style"))
    rows = [ask["overview"](), search("lookup"), get("HowToRunBackgroundTask"), get("P-999999"), style("5")]
    if mode == "families":
        rows.append(skipped)
        rows.extend((search("lookup", "classicui"), search("", "clio"), get(" /Backend/C#/HowToRunBackgroundTask "),
                     get("RunBackgroundTask"), style("", " CSharp "), style("3.8."), style("5", "csharp", True),
                     get("HowToRunBackgroundTask", "code", True)))
        for r in recipes.values():
            rows.append((r.id, r.title, r.area, r.topic, r.description, r.symbols))
            rows.extend(get(r.id, part) for part in ("", "summary", "code", "traps", "all"))
            rows.append(search(r.title))
        for area in areas:
            rows.append(search("", area))
            for query in QUERIES.get(area, []):
                rows.extend((search(query), search(query, area)))
        for limit, offset in ((0, -1), (1, 1), (25, 0), (26, 25), (100, 9999)):
            rows.append(search("", "Clio", limit, offset))
            rows.append(api("Request", limit))
        rows.extend((search("UsrUnknown"), search("", "UsrUnknown"), get("Backend/C#/HowToRunBackgroundTask.cs"),
                     get("HowToFilterLookupField"), get("UsrUnknown"), get("HowToRunBackgroundTask", "unknown"),
                     get("HowToRunBackgroundTask", "", True), api("OpenLookupPageRequest"), api("UsrUnknown")))
        rows.extend(api(symbol) for symbol in sorted({s for r in recipes.values() for s in r.symbols}))
        rows.append(style("", "unknown"))
        for guide in ("csharp", "frontend"):
            whole = style("", guide, True)
            rows.extend((whole, style("", guide), style("unknown section", guide)))
            for heading in re.findall(r"^#{2,3} (.+)$", whole, re.M):
                rows.append(style(heading, guide))
                number = re.match(r"\d+(?:\.\d+)?", heading)
                if number:
                    rows.append(style(number.group(), guide))
        facts = ask["facts"]
        for r in records:
            key = r["id"]
            rows.extend((get(key), facts(key), ask["evidence"](key), facts(r["statement"])))
        for field, pos in (("objects", 1), ("kinds", 2), ("platform", 3)):
            values = {value for r in records for value in (r["scope"] if pos == 3 else r)[field]}
            for value in sorted(values):
                rows.append(facts(*([""] * pos), value))
        rows.extend((facts("UsrUnknown"), ask["evidence"]("P-999999")))
        if QUESTIONS.exists():
            for line in QUESTIONS.read_text(encoding="utf-8").splitlines():
                if line.startswith("| Q") and line.split("|")[1].strip()[1:].isdigit():
                    query = line.split("|")[3].strip()
                    rows.extend((facts(query), search(query)))
    return json.dumps(rows, ensure_ascii=False).encode()


CASES = [Case("knowledge " + mode + (" (benchmark skipped)" if mode == "families" and not QUESTIONS.exists() else ""),
              partial(current, mode), partial(new, mode)) for mode in ("families", "flat", "folder")]
