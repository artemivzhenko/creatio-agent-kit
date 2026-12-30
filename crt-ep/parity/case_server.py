"""The two servers through the client of the SDK: the knowledge tools and a sample of their answers. `case_knowledge.py` has the breadth."""

import asyncio
import json
import os
import re
import sys
import tempfile
from collections import Counter
from importlib.util import find_spec
from pathlib import Path

from case_knowledge import next_page
from run import Case, TREES

HAS_MCP = find_spec("mcp") and find_spec("mcp.server") and find_spec("mcp.server.mcpserver")
ROOT = TREES["current"].parents[1]
ID = "Backend/C#/HowToRunBackgroundTask"
QUESTIONS = [("recipe", given) for given in (
    {"action": "search", "area": "SQL", "limit": 3},
    {"action": "search", "query": "event"}, {"action": "search", "query": "event", "limit": 0}, {"action": "search", "query": "event", "limit": 3, "offset": 2},
    {"action": "search", "area": "SQL"}, {"action": "search", "query": "event", "limit": 25}, {"action": "search", "query": "zzqq"}, {"action": "search"},
    {"action": "get", "recipe_id": ID}, {"action": "get", "recipe_id": ID, "part": "traps", "query": "event"}, {"action": "get", "recipe_id": "P-A4"},
    {"action": "get", "recipe_id": "HowToCreateMobileRequestHandlerModule", "part": "code"}, {"action": "get", "recipe_id": "HowToCreateMobileRequestHandlerModule", "detail": True},
    {"action": "get", "recipe_id": "UsrLead"}, {"action": "get", "recipe_id": ID, "part": "unknown"}, {"action": "get"},
    {"action": "api", "symbol": "UserConnection"}, {"action": "api", "symbol": "UserConnection", "limit": 2}, {"action": "api", "symbol": "zzqq"}, {"action": "api"},
    {"action": "overview"}, {"action": "facts", "query": "process"}, {"action": "facts", "object": "Contact"}, {"action": "evidence", "id": "P-A4"}, {"action": "evidence"},
    {"action": "unknown"}, {"action": "search", "limit": "many"})] + [("code_style", given) for given in (
    {"action": "get"}, {"action": "get", "section": "5"}, {"action": "get", "section": "3"}, {"action": "get", "section": "3", "detail": True}, {"action": "get", "guide": "frontend"},
    {"action": "get", "guide": ""}, {"action": "get", "section": "zzqq"})]
BARE = {"search_recipes": 'recipe("search")', "kb_overview": 'recipe("overview")'}  # the old server names tools its own list does not have
NEEDED = {"get": "recipe_id", "api": "symbol", "evidence": "id"}


def current():
    # run.py gives this side its own temporary working directory.
    os.environ.update(KB_TOOLS="families", CREATIO_KB_STATS_DIR=str(Path.cwd()), CREATIO_KB_ROOT=str(ROOT))
    os.environ.pop("CREATIO_KB_ROLE", None)
    sys.path.insert(0, str(ROOT / "mcp-server"))
    import server

    names = {"search": "search_recipes", "get": "get_recipe", "style": "get_code_style"}
    tools, answers = asyncio.run(ask(server.mcp, lambda action: f"creatio-kb/{names[action]}-20261227-000000-1.jsonl"))
    tools = [tool for tool in tools if tool["name"] in ("recipe", "code_style")]
    named = Counter({"description": len(tools), "instructions": 1})  # written anew from the table; `ask` leaves them out
    for at, ((tool, given), (text, failed)) in enumerate(zip(QUESTIONS, answers)):
        for old, new in BARE.items():
            named["bare name"] += old in text
            text = text.replace(old, new)
        needed = NEEDED.get(given["action"]) if tool == "recipe" else None
        if needed and needed not in given:
            named["a needed argument is asked for"] += 1
            text, failed = f"error: {given['action']} needs {needed}", True
        elif text.startswith("error: ") and not failed:
            named["an error is marked as one"] += 1
            failed = True
        if given["action"] == "search" and not failed:
            text = next_page(text, named, given.get("query", ""), given.get("area", ""), given.get("limit") or 8, given.get("offset", 0))
        answers[at] = [text, failed]
    assert named == {"description": 2, "instructions": 1, "bare name": 6, "a needed argument is asked for": 3,
                     "an error is marked as one": 1, "next page keeps search arguments": 2}, named
    return json.dumps([tools, answers], ensure_ascii=False).encode()


def new():
    os.environ["CREATIO_KB_ROOT"] = str(ROOT)
    from crt_ep.interfaces.mcp.__main__ import server

    tools, answers = asyncio.run(ask(server(), lambda action: f"crt-ep/{action}-12345678.jsonl"))
    tools = [tool for tool in tools if tool["name"] in ("recipe", "code_style")]
    return json.dumps([tools, answers], ensure_ascii=False).encode()


async def ask(server, file_of):
    """The tools without their descriptions, and [the text, whether it is an error] of every question; a cut text with the lines of its file in the place of the path."""
    from mcp import Client

    async with Client(server) as client:
        tools = [tool.model_dump(mode="json", exclude={"description"}) for tool in (await client.list_tools()).tools]
        answers, cut = [], []
        for tool, given in QUESTIONS:
            action = "style" if tool == "code_style" else given["action"]
            if action in ("search", "get", "style"):
                # The path of the file takes room in a cut answer: with paths of one length both sides show the same lines.
                tempfile.tempdir = str(Path.cwd() / ("t" * (180 - len(str(Path.cwd())) - len(file_of(action)))))
            result = await client.call_tool(tool, given)
            text = result.content[0].text
            assert result.is_error or result.structured_content == {"result": text}
            text, count = re.subn(r"(?m)^details: (.+)$", lambda found: "details: " + Path(found[1]).read_text(encoding="utf-8"), text)
            cut += [action] * count
            answers.append([text, bool(result.is_error)])
    assert cut == ["search", "get", "style"], cut
    return tools, answers


if HAS_MCP:
    CASES = [Case("servers through the protocol", current, new)]
else:
    print("skipped servers through the protocol: needs mcp 2.0 or newer")
    CASES = []
