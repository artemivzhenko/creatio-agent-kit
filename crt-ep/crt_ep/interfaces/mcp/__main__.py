"""The server over stdio, with the tools and the calls of the old one:  python -m crt_ep.interfaces.mcp"""

import json
import sys
import tempfile
from collections.abc import Callable
from functools import partial
from inspect import Parameter, Signature
from pathlib import Path
from typing import Literal

from crt_ep.interfaces.actions import Action, contexts, run
from crt_ep.interfaces.text import Call

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.types import CallToolResult, TextContent, ToolAnnotations
except ModuleNotFoundError as error:
    raise SystemExit(f'crt-ep-mcp needs the package mcp, 2.0 or newer: pip install "mcp>=2.0" ({error})')

DEFAULT_CAP = 6000
CAPS = {"get": 12000, "search": 4000, "style": 8000}  # characters of an answer; a longer one goes to a file


def server() -> MCPServer:
    skipped: list[str] = []
    offered = contexts(skipped)
    if skipped:
        print("\n".join(skipped), file=sys.stderr, flush=True)
    made = MCPServer("crt-ep", instructions=_instructions([action for actions in offered.values() for action in actions], skipped))
    for actions in offered.values():
        call = partial(_call, {action.name: action for action in actions})
        for name, own in _by_tool(actions).items():
            made.add_tool(_tool(name, own, call), description="; ".join(f"{action.verb}: {action.description}" for action in own),
                          annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    return made


def _instructions(actions: list[Action], skipped: list[str] = ()) -> str:
    lines = ["The engineering platform for Creatio. Its tools with their source and their actions "
             "(platform: the new code alone; bridged: it still reads through the old library):"]
    for name, own in _by_tool(actions).items():
        lines.append(f"{name} ({', '.join(sorted({action.source for action in own}))}): {', '.join(action.verb for action in own)}")
    if skipped:
        lines.extend(f"unavailable: {reason}" for reason in skipped)
    return "\n".join(lines)


def _by_tool(actions: list[Action]) -> dict[str, list[Action]]:
    return {name: [action for action in actions if action.tool == name] for name in dict.fromkeys(action.tool for action in actions)}


def _tool(name: str, actions: list[Action], call: Call) -> Callable:
    """A function whose signature is `action` and the arguments of all its actions; one that is needed gets the empty value of its type, because only some need it."""
    by_verb = {action.verb: action for action in actions}

    def tool(action: str, **arguments) -> str | CallToolResult:
        answer, failed = run(by_verb[action], arguments, call, _cut)
        return CallToolResult(content=[TextContent(type="text", text=answer)], is_error=True) if failed else answer

    shared = {argument.name: argument for action in actions for argument in action.arguments}
    tool.__name__ = name
    tool.__signature__ = Signature(
        [Parameter("action", Parameter.POSITIONAL_OR_KEYWORD, annotation=Literal[tuple(by_verb)]),
         *(argument.replace(default=argument.annotation()) if argument.default is Parameter.empty else argument for argument in shared.values())],
        return_annotation=str)
    return tool


def _call(actions: dict[str, Action], name: str | None, args: str | None) -> str:
    if name is None:
        return args
    return f'{actions[name].tool}("{actions[name].verb}"' + (f", {args})" if args else ")")


def _cut(name: str, text: str) -> str:
    """The text, or its first whole lines and the file that holds them all, a JSON string per line."""
    cap = CAPS.get(name, DEFAULT_CAP)
    if len(text) <= cap:
        return text
    folder = Path(tempfile.gettempdir()) / "crt-ep"
    folder.mkdir(parents=True, exist_ok=True)
    lines = text.split("\n")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", prefix=f"{name}-", suffix=".jsonl", dir=folder, delete=False) as file:
        file.writelines(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
    details = f"details: {file.name}"
    shown, room = [], cap - len(details)
    for line in lines:
        room -= len(line) + 1
        if room < 0:
            break
        shown.append(line)
    return "\n".join([*shown, details])


def main() -> None:
    server().run()


if __name__ == "__main__":
    main()
