#!/usr/bin/env python3
"""Make the skills name the tool list the MCP server publishes (S52-T03).

    python config/switch_tools.py flat|families [--check]

`families` rewrites `get_recipe(` to `recipe("get", ` (the action first and positional) and a backticked `get_recipe` to `recipe("get")`, by the FAMILIES table of
mcp-server/families.py, in skill/*/SKILL.md and skill/*/templates/*.md; `flat` maps back (the two runs round-trip byte for byte).
`--check` prints which list the skills name (flat, families, mixed, none) and exits 1 when mixed. `run_tests` is not touched."""
import re
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
SKILLS = KIT / "creatio-knowledge-base" / "skill"
sys.path.insert(0, str(KIT / "creatio-knowledge-base" / "mcp-server"))
from families import FAMILIES  # noqa: E402

TO_FAMILY = {tool: (family, action) for family, actions in FAMILIES.items() for action, tool in actions.items()}
FLAT_CALL = re.compile(r"(?<![\w.])(" + "|".join(TO_FAMILY) + r")\((\)?)")
FLAT_BARE = re.compile(r"`(" + "|".join(TO_FAMILY) + r")`")
FAMILY_CALL = re.compile(r"(?<![\w.])(" + "|".join(FAMILIES) + r')\("(\w+)"(, |,\)|\))')
FAMILY_BARE = re.compile(r"`(" + "|".join(FAMILIES) + r')\("(\w+)"\)`')


def to_families(text: str) -> str:
    def call(m):
        family, action = TO_FAMILY[m[1]]
        return f'{family}("{action}",)' if m[2] else f'{family}("{action}", '
    return FLAT_CALL.sub(call, FLAT_BARE.sub(lambda m: '`%s("%s")`' % (TO_FAMILY[m[1]][0], TO_FAMILY[m[1]][1]), text))


def to_flat(text: str) -> str:
    def tool(m):
        return FAMILIES[m[1]][m[2]]
    text = FAMILY_BARE.sub(lambda m: f"`{tool(m)}`" if m[2] in FAMILIES[m[1]] else m[0], text)
    return FAMILY_CALL.sub(lambda m: tool(m) + {", ": "(", ",)": "()", ")": "()"}[m[3]] if m[2] in FAMILIES[m[1]] else m[0], text)


def skill_files(root: Path = SKILLS) -> list[Path]:
    return sorted(root.glob("*/SKILL.md")) + sorted(root.glob("*/templates/*.md"))


def which(root: Path = SKILLS) -> str:
    text = "\n".join(p.read_text(encoding="utf-8") for p in skill_files(root))
    flat, fam = bool(FLAT_CALL.search(text) or FLAT_BARE.search(text)), bool(FAMILY_CALL.search(text) or FAMILY_BARE.search(text))
    return "mixed" if flat and fam else "flat" if flat else "families" if fam else "none"


def switch(target: str, root: Path = SKILLS) -> int:
    """Rewrite the skills under `root` to `target`; the number of files changed."""
    changed = 0
    for path in skill_files(root):
        with path.open(encoding="utf-8", newline="") as fh:
            old = fh.read()
        new = to_families(old) if target == "families" else to_flat(old)
        if new != old:
            with path.open("w", encoding="utf-8", newline="") as fh:
                fh.write(new)
            changed += 1
    return changed


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--check"]
    if len(args) != 1 or args[0] not in ("flat", "families"):
        print(__doc__)
        return 2
    if "--check" in argv:
        state = which()
        print(f"the skills name the {state} list" if state in ("flat", "families") else f"skills: {state}")
        return 1 if state == "mixed" else 0
    print(f"{switch(args[0])} file(s) rewritten to the {args[0]} list")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
