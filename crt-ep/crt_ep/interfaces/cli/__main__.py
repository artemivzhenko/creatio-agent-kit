"""The command line:  python -m crt_ep.interfaces.cli knowledge search "filter a lookup field" --area ClassicUI

It gives 0 for an answer, 1 for an error and 2 for wrong usage. The first argument of an action has a place, the others are options.
"""

import argparse
import ast
import errno
import os
import re
import shlex
import sys
from functools import partial

from crt_ep.interfaces.actions import Action, contexts, run

QUOTED_OR_OPEN = re.compile(r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|<(\w+)>""")


def main(argv: list[str] | None = None, program: str = "crt-ep") -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    skipped: list[str] = []
    parser = _parser(program, skipped)
    if skipped:
        print("\n".join(skipped), file=sys.stderr, flush=True)
    given = vars(parser.parse_args(argv))
    answer, failed = run(given["action"], given, given["call"], _whole)
    stream = sys.stderr if failed else sys.stdout
    try:
        print(answer, file=stream, flush=True)
    except OSError as error:
        if error.errno not in (errno.EPIPE, errno.EINVAL):  # the reader (`| head`) has enough; Windows calls it an invalid argument
            raise
        # Python must not try the rest again at its end
        os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())
    return int(failed)


def _parser(program: str, skipped: list[str] | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=program, description="The engineering platform for Creatio.")
    groups = parser.add_subparsers(metavar="context", required=True)
    for context, actions in contexts(skipped).items():
        commands = groups.add_parser(context, help=", ".join(action.name for action in actions)).add_subparsers(metavar="command", required=True)
        call = partial(_call, f"{program} {context}", {action.name: action for action in actions})
        for action in actions:
            command = commands.add_parser(action.name, help=action.description, description=action.description)
            command.set_defaults(action=action, call=call)
            for place, argument in enumerate(action.arguments):
                if place == 0:
                    command.add_argument(argument.name, type=argument.annotation, default=argument.default, nargs=None if argument.default is argument.empty else "?")
                elif argument.annotation is bool:
                    command.add_argument(f"--{argument.name}", action="store_true")
                elif argument.default is argument.empty:
                    command.add_argument(f"--{argument.name}", type=argument.annotation, required=True)
                else:
                    command.add_argument(f"--{argument.name}", type=argument.annotation, default=argument.default)
    return parser


def _call(program: str, actions: dict[str, Action], name: str | None, args: str | None) -> str:
    """The server's form as a command: `'UsrOrder', part="code"` is `get --part code UsrOrder`; what is open there, `query` or `<id>`, is `<query>` or `<id>`."""
    call = ast.parse(f"f({QUOTED_OR_OPEN.sub(lambda found: found[1] or found[0], args or '')})", mode="eval").body
    names = [argument.name for argument in actions[name].arguments] if name else []
    given = {key: _word(value) for key, value in zip(names, call.args)} | {keyword.arg: _word(keyword.value) for keyword in call.keywords}
    first = given.pop(names[0], None) if names else None
    words = [f"--{key} {word}" for key, word in given.items()]
    if first:
        words += ["--", first] if first.lstrip("'\"").startswith("-") else [first]
    return " ".join([program, name, *words] if name else words)


def _word(value: ast.expr) -> str:
    """Double quotes where they are safe: they are the only ones that cmd, PowerShell and a POSIX shell all take.
    shortcut: a word with `%`, `"`, `$`, `!`, a backtick or a backslash gets single quotes, which cmd does not know; when somebody needs such a hint in cmd."""
    if isinstance(value, ast.Name):
        return f"<{value.id}>"
    word = str(value.value)
    if re.fullmatch(r"[\w./:-]+", word):
        return word
    return shlex.quote(word) if re.search(r'["$`\\%!]', word) else f'"{word}"'


def _whole(name: str, text: str) -> str:
    return text


if __name__ == "__main__":
    raise SystemExit(main(program="python -m crt_ep.interfaces.cli"))
