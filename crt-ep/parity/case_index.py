"""The index of a workspace: the store table by table, and the answers read from it.

Each side works on a copy of its own under the same relative path, `ws`: an absolute path is cut in the middle by an answer. Every file a change
writes gets the next second as its time, so the tables hold the same times without a rule."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import uuid
from collections import Counter
from contextlib import closing, contextmanager, nullcontext
from dataclasses import replace
from functools import partial
from pathlib import Path
from unittest.mock import patch

from run import TREES, Case
from shadow import without_itself
from workspaces import BROKEN_AT, add_nameless, break_files, fixture_workspace, shapes_workspace

TRAINING = TREES["current"].parents[4] / "training-ground"
WS = Path("ws")
TABLES = ("packages", "nodes", "files", "edges", "refs", "captions")
PASSES = ("site_columns", "site_schemas", "platform_captions")
TYPE = re.compile(r"\b(?:class|interface|struct|enum|record)\s+(\w+)")
TEXT_COLUMN = "8b3f29bb-ea14-4ce5-a5c5-293a929b6ba2"
CP1251 = " (cp1251)"
CASE = "a name in another case"  # `crt_ep` compares names by one rule; the current tree does it in some places, and in SQL for Latin letters only
ALONE = "an answer about one package"
LOOKUP = "the bindings and the users of a lookup"  # `crt_ep` shows the bindings of every package, and says of both when something could not be read
BROKEN_BASE = "a layer over an object whose file is broken"  # an error, as after a rebuild; the current tree keeps what it said before
BOTH = "{} is both a schema and an SQL script. Bindings, dependents and users are found by name, so both show the same ones."
REASONS = frozenset({"uid", "metadata", "type", "literal", "text"})
_REASON_WORD = r"(?:uid|metadata|type|literal|text)"
_REF_REASON = re.compile(rf" \({_REASON_WORD}\)$")
_USER_REASON = re.compile(rf", {_REASON_WORD}\)$")
_LOOKUP_USERS = re.compile(r"  used by (\d+), mentioned by (\d+)(?=$| in what could be read$)")
_UID_NOT_FOUND = re.compile(r"(?<=[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}) \(not found\)")
CHANGING = {  # what differs without a meaning -> what stands there on both sides; each is counted, and the counts are compared as well
    "store": (re.compile(r"\b(?:index|crt-ep-\d+)\.sqlite\b"), "<store>"), "log": (re.compile(r"\b(?:crt-ep-)?errors\.log\b(?!:)"), "<log>"),
    "raised in the index": (re.compile(r"\(raised at (?:index|build)\.py:\d+\)"), "(raised)"), "seconds": (re.compile(r"\bin [\d.]+ s\b"), "in <s>"),
    "built": (re.compile(r"\bbuilt \d\S+"), "built <at>"), "format of the store": (re.compile(r"(?<=KB, format )\d+\b"), "<format>"), "size": (re.compile(r"<store>: \d+ KB"), "<store>: <n> KB"),
    "time of a pass": (re.compile(r"\d{4}-\d\d-\d\dT[\d:]+Z"), "<at>"), "day of a pass": (re.compile(r"(?<=[( ])\d{4}-\d\d-\d\d(?=\))"), "<day>"),
    "hint": (re.compile(r"(?<=\()(?:describe\.py package .+? --kind error(?: \.\.\.)?|describe_package kind=error|package\(.+?\)(?:, package\(.+?\))*(?: \.\.\.)?)(?= lists (?:them|all)\))"), "<hint>")}


class Current:
    """The current tree."""

    STORE = "index.sqlite"

    def __init__(self):
        sys.modules["orjson"] = None  # its errors have other words than those of `json`, which `crt_ep` reads with
        from creatio_schemas import environment
        from creatio_schemas.describe import index
        self.index, self.environment = index, environment
        self.named = Counter()  # {a difference on purpose: how many}
        self._lookups = index.lookups
        index.lookups = self.lookups

    def lookups(self, path, limit: int = 40, offset: int = 0) -> str:
        """With the bindings its own `find` has, which are those of every package; and it says none only when it could read every binding, a number of users alone only when it could read every item."""
        said, whole = self._lookups(path, limit, offset).split("\n"), [line for line in self._lookups(path, 0).split("\n") if "  bindings: " in line]
        read = self.index.Indexed(path)
        objects = read.rows("select package, name from nodes where {pkgs} and kind = 'object' order by name")
        broken = read.rows("select package from nodes where {pkgs} and kind = 'data' and json_extract(entry, '$.error') is not null")
        partial = " in what could be read" if read.rows("select package from nodes where {pkgs} and coalesce(json_extract(entry, '$.error'), json_extract(entry, '$.deps_error')) is not null") else ""
        folders = iter(objects)
        places = [next(folder for folder, name in folders if name == line.split()[0]) for line in whole]  # both in one order
        shown = [at for at, line in enumerate(said) if "  bindings: " in line]
        for at, place in zip(shown, places[offset:]):
            found = ", ".join(f"Data/{name} ({count} rows{'' if package == place else f', {package}'})" for package, name, count in read.bindings(said[at].split()[0]))
            old, said[at] = said[at], re.sub(r"(?<=  bindings: ).*(?=  used by \d+$)", lambda _: found or ("not found in what could be read" if broken else "none"), said[at]) + partial
            self.named.update([LOOKUP] if old != said[at] else [])
        return "\n".join(said)

    def expected(self, rows: list[dict], mended: str, refused: dict[str, str]) -> list[dict]:
        """The rows of a state as they should be: a mended file has no label any more, and a file in UTF-16 is an error and not cp1251."""
        for row in rows:
            entry = json.loads(row["entry"]) if "entry" in row else {}
            if entry and row["name"] in (mended, *refused) and entry["summary"].endswith(CP1251):
                entry["summary"] = row["summary"] = entry["summary"].removesuffix(CP1251)
                self.named["the label of a mended file" if row["name"] == mended else "UTF-16 is not cp1251"] += 1
            if entry and row["name"] in refused:
                entry["error"] = refused[row["name"]]
                self.named["UTF-16 is an error"] += 1
            if "entry" in row:
                row["entry"] = json.dumps(entry, ensure_ascii=False)
            if "unreadable" in row:
                row["unreadable"] += sum((WS / "packages" / row["name"] / file.split(":")[0]).is_file() for file in refused.values())
        return rows

    def facts(self, names: list[str]) -> list[str]:
        """The lines of every package, and who uses each of the names."""
        read = self.index.Indexed(WS)
        said = [repr([one.lines(), one.lines("error"), one.lines("object")]) for one in read.indexes] + [repr(sorted((name.lower(), count) for name, count in read.referrer_counts().items()))]
        spelled = {name.lower(): name for name in reversed(names)}
        for name in names:
            edges, meant = sorted((package, kind, node, edge.line()) for package, kind, node, edge in read.dependents(name)), spelled[name.lower()]
            users = [read.referrers(meant), read.bindings(meant)]
            self.named.update([CASE] if [read.referrers(name), read.bindings(name)] != users else [])
            said.append(repr([*users, edges]))
        return said

    def with_a_script(self, alone: dict, script: dict, package: str, name: str) -> dict:
        """What is said of the object alone, and in its place what is the script's own. Who uses the name is the same for both."""
        rows, used = list(alone["rows"]), ("  bindings: ", "  dependents: ", "  used by: ")

        def of(row: dict) -> tuple:
            """As the store orders the items of a package: the bindings last."""
            item = row.get("node", row.get("name"))
            return row["table"], row.get("package"), item.startswith("Data/"), item

        for row in script["rows"]:
            if of(row)[1:] == (package, False, name):
                rows.insert(1 + max(at for at, other in enumerate(rows) if of(other)[:2] == of(row)[:2] and of(other) <= of(row)), row)
                self.named["a row of a script beside the object of its name"] += 1

        def blocks(lines: list[str]) -> list[list[str]]:
            starts = [at for at, line in enumerate(lines) if not line.startswith(" ")]
            return [lines[start:end] for start, end in zip(starts, [*starts[1:], len(lines)])]

        found = blocks(alone["answer"])
        at = next(at for at, block in enumerate(found) if package in block[0])
        users = {line[:12]: line for line in found[at] if line.startswith(used)}
        own = next(block for block in blocks(script["answer"]) if package in block[0])
        found.insert(at + 1, [users.pop(line[:12]) if line.startswith(used) else line for line in own])
        assert own[0].startswith(f"{name}  sql in ") and not users
        self.named["an answer about both"] += 1
        lookups = [re.sub(r"\d+$", lambda users: str(int(users[0]) + 1), line) if line.startswith("  UsrOrderStatus ") else line for line in alone["lookups"]]
        self.named["a lookup the script uses as well"] += lookups != alone["lookups"]
        return {"rows": rows, "answer": [BOTH.format(name), *(line for block in found for line in block)], "lookups": lookups}

    def of_it_alone(self, said: list[str], package: str) -> list[str]:
        """Both trees ask the rows of the one package only; `crt_ep` says so, and does not call it the workspace."""
        words = {"nothing in the workspace": f"nothing in {package}", "parent outside the workspace": f"their chain of parents leaves {package}"}
        self.named[ALONE] += len(said) + sum(text.count(old) for text in said for old in words)  # the line, and what is replaced
        said = [re.sub("|".join(words), lambda old: words[old[0]], text) for text in said]
        return [f"(asked of {package} alone: users and bindings in other packages are not shown; the path of the workspace shows them)\n{text}" for text in said]

    def without_label(self, said: list[str]) -> list[str]:
        """The answers after the file is mended; no other file of the workspaces has the label."""
        self.named["the label of a mended file, in an answer"] += sum(text.count(CP1251) for text in said)
        return [text.replace(CP1251, "") for text in said]


class New:
    """`crt_ep`, with the current tree behind the bridge (`types = {}`, matching the current tree; source-schema classes have their own case)."""

    def __init__(self):
        sys.modules["orjson"] = None
        from creatio_schemas import environment
        from crt_ep.application.index import coordinator
        from crt_ep.interfaces import index
        self.STORE, self.index, self.environment, self.coordinator = index.STORE_NAME, index, environment, coordinator
        self._all_symbols = coordinator.symbols
        coordinator.symbols = lambda reading, schemas: replace(self._all_symbols(reading, schemas), types={})

    def facts(self, names: list[str]) -> list[str]:
        """The lines of every package, and who uses each of the names."""
        from crt_ep.domain.schema.identity import NodeId, key_of
        from crt_ep.interfaces.text.index import edge_line, package
        with self.index.refreshed(WS) as (_, done, _):
            facts = done.store
            packages = [facts.entries(state.package) for state in done.states]
            counts = facts.referrer_counts()
            assert all(confirmed >= 0 and uncertain >= 0 for confirmed, uncertain in counts.values()), counts
            said = [repr([package(entries), package(entries, "error"), package(entries, "object")]) for entries in packages] + [repr(sorted((name, c + u) for name, (c, u) in counts.items()))]
            for name in names:
                node = NodeId("", "Schemas", name)
                users = facts.referrers(node)
                assert all(user.reason in REASONS for user in users), users
                said.append(repr([[(user.node.package, user.kind, user.node.name) for user in users],
                                  [(binding.node.package, binding.node.name, binding.rows) for binding in facts.bindings(node)],
                                  sorted((user.node.package, user.kind, key_of(user.node), edge_line(user.edge)) for user in facts.dependents(node))]))  # the current tree gives them no order
        return said

    def expected(self, rows, mended, refused):
        return rows

    def of_it_alone(self, said, package):
        return said

    def without_label(self, said):
        return said


# ---------- changes ----------

class Changes:
    """What happens to a workspace between two refreshes. A name is a step; it changes files and nothing else."""

    def __init__(self):
        self.packages, self.second = WS / "packages", 1_800_000_000
        objects = [folder for folder in sorted(self.packages.glob("*/Schemas/*")) if self.is_own_object(folder)]
        self.object = next(folder for folder in objects if list(folder.parents[1].glob(f"Resources/{folder.name}.*")))
        self.victim = next(folder for folder in objects if folder != self.object)
        self.package = self.object.parents[1]
        self.next = next(folder for folder in sorted(self.packages.iterdir()) if folder != self.package and (folder / "descriptor.json").is_file())
        self.renamed = self.package / "Schemas/UsrRenamedOne"
        self.legacy = self.package / "Files/cs/UsrLegacyNote.cs"

    @staticmethod
    def says(folder: Path) -> dict:
        return json.loads((folder / "descriptor.json").read_text(encoding="utf-8-sig"))["Descriptor"]

    def is_own_object(self, folder: Path) -> bool:
        if not (folder / "metadata.json").is_file() or not (folder / "descriptor.json").is_file():
            return False
        return self.says(folder).get("ManagerName") == "EntitySchemaManager" and not self.says(folder).get("ExtendParent")

    def write(self, path: Path, content: bytes) -> None:
        self.second += 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        os.utime(path, ns=(self.second * 10**9,) * 2)

    def copy_object(self, name: str, uid: str) -> None:
        old = self.object.name
        for folder in (self.object, *sorted(self.package.glob(f"Resources/{old}.*"))):
            for file in sorted(path for path in folder.rglob("*") if path.is_file()):
                text = re.sub(rf"\b{old}\b", name, file.read_bytes().decode()).replace(self.says(self.object)["UId"], uid)
                self.write(self.package / file.relative_to(self.package).as_posix().replace(old, name), text.encode())

    def a_schema_added(self):
        self.copy_object("UsrAddedOne", uid("added"))

    def a_schema_removed(self):
        shutil.rmtree(self.victim)

    def a_schema_renamed(self):
        self.copy_object(self.renamed.name, self.says(self.object)["UId"])
        for folder in (self.object, *self.package.glob(f"Resources/{self.object.name}.*")):
            shutil.rmtree(folder)

    def a_column_added(self):
        path = self.renamed / "metadata.json"
        text = path.read_bytes().decode("utf-8-sig")
        column = {"UId": uid("column"), "A2": "UsrNewColumn", "S2": TEXT_COLUMN}
        if text.startswith("{"):
            tree = json.loads(text)
            tree["MetaData"]["Schema"].setdefault("D2", []).append(column)
            text = json.dumps(tree, indent=2)
        else:
            text = text.rstrip() + "\r\n+ MetaData.Schema.D2 " + json.dumps(column, indent=2).replace("\n", "\r\n")
        self.write(path, text.encode())

    def a_binding_emptied(self):
        self.write(sorted(self.packages.glob("*/Data/*/data.json"))[0], b"")

    def a_type_renamed(self):
        files = [*sorted(self.packages.glob("*/Files/**/*.cs")), *sorted(self.packages.glob("*/Schemas/*/*.cs"))]
        path = next(path for path in files if TYPE.search(path.read_text(encoding="utf-8-sig")))
        text = path.read_bytes().decode()
        self.write(path, re.sub(rf"\b{TYPE.search(text)[1]}\b", "UsrRenamedType", text).encode())

    def a_layer_added(self):
        base, folder = self.says(self.renamed), self.next / "Schemas" / self.renamed.name
        says = {**base, "UId": uid("layer"), "ExtendParent": True, "Parent": {"UId": base["UId"], "Name": base["Name"]}}
        self.write(folder / "descriptor.json", json.dumps({"Descriptor": says}).encode())
        self.write(folder / "metadata.json", b"+ MetaData.Schema.D2 " + json.dumps({"UId": uid("next column"), "A2": "UsrLayerColumn", "S2": TEXT_COLUMN}).encode())

    def a_culture_added(self):
        """It has more keys than en-US, so every caption of the package is read again in it."""
        for path in sorted(self.package.glob("Resources/*/resource.en-US.xml")):
            text = path.read_bytes().decode().replace("en-US", "uk-UA").replace("</Items>", '<Item Name="UsrMore.Caption" Value="More" /></Items>', 1)
            self.write(path.with_name("resource.uk-UA.xml"), text.encode())

    def a_file_broken(self):
        self.kept = (self.renamed / "metadata.json").read_bytes()
        self.write(self.renamed / "metadata.json", self.kept[:200])

    def a_file_mended(self):
        self.write(self.renamed / "metadata.json", self.kept)

    def a_cp1251_file_added(self):
        self.write(self.legacy, "// \u041f\u0440\u0438\u0432\u0435\u0442\npublic class UsrLegacyNote { }\n".encode("cp1251"))

    def the_cp1251_file_mended(self):
        self.write(self.legacy, self.legacy.read_bytes().decode("cp1251").encode())


STEPS = ("a_schema_added", "a_schema_removed", "a_schema_renamed", "a_column_added", "a_binding_emptied", "a_type_renamed", "a_layer_added", "a_culture_added",
         "a_file_broken", "a_file_mended", "a_cp1251_file_added", "the_cp1251_file_mended")


def uid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, name))


# ---------- what is compared ----------

def tables(tree, names=TABLES) -> list[dict]:
    """Every row with all its columns but the time of the refresh, the format of the store, and what a side has for itself: the collection, the compared form of a
    name, what an item was made from, and in a head what the others have to be told or what it is in line with. The first two are held against the files and the name
    here. The rows of a package are in the order they were written; which package was saved last is no matter."""
    connection = sqlite3.connect(WS / ".creatio-index" / tree.STORE)
    rows = []
    for table in names:
        found = connection.execute(f"select * from {table} order by rowid")
        columns = [column[0] for column in found.description]
        for values in found:
            row = {"table": table, **dict(zip(columns, values))}
            row.pop("refreshed_at", None)
            if "head" in row:
                head = json.loads(row["head"])
                assert head.pop("built") and head.pop("seconds") >= 0
                assert (head.pop("store", None), head.pop("format", None)) == (("4", 9) if isinstance(tree, Current) else (None, None)), head  # `crt_ep` has one number, and it is that of the file
                head.pop("touched", None)
                assert isinstance(tree, Current) or all(head.pop(mine) for mine in ("names", "seen", "save", "strings", "descriptor")), head
                assert isinstance(tree, Current) or len(head.pop("depends_on_uids")) == len(head["depends_on"]) and isinstance(head.pop("uid"), str), head
                row["head"] = json.dumps(head, ensure_ascii=False)
            rows.append(row)
    connection.close()
    if isinstance(tree, New) and names is TABLES:
        items = {(row["package"], row["name"], row["collection"]) for row in rows if row["table"] == "nodes"}
        for row in rows:
            if row["table"] == "nodes":
                assert json.loads(row.pop("made_from")) is not None, row
                entry = json.loads(row["entry"])
                assert {path.split("/")[0] for path in entry["files"]} - {"Resources"} == {row["collection"]}, row
                reasons, layer, identity = entry.pop("reasons"), entry.pop("layer", None), entry.pop("identity", None)
                assert entry.pop("traits", ["x"]) and entry.pop("records", ["x"]) and entry.pop("defaults", ["x"]) and entry.pop("lookups", ["x"]), row  # never there when they say nothing
                assert not layer or row["collection"] == "Schemas" and len(layer) == 3 and layer[0] == identity[0], row
                assert not identity or row["collection"] in ("Schemas", "SqlScripts") and entry.get("uid", identity[0]) in (identity[0], None), row
                assert list(reasons) == entry["refs"] and set(reasons.values()) <= REASONS, (row, reasons)
                row["entry"] = json.dumps(entry, ensure_ascii=False)
            if row["table"] != "packages":
                assert (row["package"], row.get("node", row.get("name")), row.pop("collection")) in items, row
            if row["table"] == "edges":
                assert row.pop("to_key") == row["to_name"].lower(), row
            if row["table"] == "refs":
                assert row.pop("to_key") == row["to_name"].lower() and row.pop("reason") in REASONS, row
    return sorted(rows, key=lambda row: (TABLES.index(row["table"]), row.get("package", row.get("name")))) if names is TABLES else rows


_REF_PREFIXES = ("  refers to: ", "  mentions, uncertain: ", "  used by: ", "  mentioned by, uncertain: ")


def _check_paged_refs(full: str, paged: str, limit: int) -> str:
    """Verify `paged` cuts each ref/user list of `full` at `limit`, then strip those lines from `paged` (`full` compares all items)."""
    def split_line(line: str, prefix: str) -> list[str]:
        body = line[len(prefix):]
        return re.split(r"(?<=\)), ", body) if prefix in ("  used by: ", "  mentioned by, uncertain: ") else body.split(", ")

    expected: list[list[str]] = []
    for line in full.split("\n"):
        if prefix := next((p for p in _REF_PREFIXES if line.startswith(p)), None):
            body = line[len(prefix):]
            if prefix == "  used by: " and body in ("nothing in the workspace", "nothing confirmed", "not found in what could be read"):
                expected.append([line])
            else:
                items = split_line(line, prefix)
                tail = [f"  ... {len(items) - limit} more; next: offset={limit}; add limit=0 for all"] if len(items) > limit else []
                expected.append([prefix + ", ".join(items[:limit]), *tail])
    lines, out, actual, i = paged.split("\n"), [], [], 0
    while i < len(lines):
        if any(lines[i].startswith(p) for p in _REF_PREFIXES):
            group = [lines[i]]
            if i + 1 < len(lines) and lines[i + 1].startswith("  ... "):
                group.append(lines[i + 1])
                i += 1
            actual.append(group)
        else:
            out.append(lines[i])
        i += 1
    assert actual == expected, (actual, expected)
    return "\n".join(out)


def answers(tree) -> list[str]:
    index = tree.index
    names = sorted({folder.name for folder in WS.glob("packages/*/Schemas/*")})[::4] + ["UsrRenamedOne", "usrrenamedone", "UsrLegacyNote", "UsrNoSuch"]
    said = [index.index_workspace(WS, stats=True), index.lookups(WS, limit=0), index.lookups(WS, limit=2, offset=1)]
    for name in names:
        full, paged = index.find_schema(WS, name, 0), index.find_schema(WS, name, 2)
        said += [full, _check_paged_refs(full, paged, 2)]
    said += [index.find_text(WS, pattern, kind, context, limit) for pattern, kind, context, limit in (
        (r"Usr\w+Status", "", 1, 20), ("Caption", "resource", 0, 40), ("select", "sql", 0, 0), ("no such text", "page", 0, 40), ("no such text", "", 0, 40))]
    return said + tree.facts(names)


def _unsplit_refs(text: str) -> str:
    """Put `refers to:` + `mentions, uncertain:` and `used by:` + `mentioned by, uncertain:` back into one sorted list, and add lookup counts."""
    lines, out, i = text.split("\n"), [], 0

    def split_items(line: str, prefix: str, pattern: re.Pattern, repl: str) -> list[str]:
        body = line[len(prefix):]
        if prefix in ("  used by: ", "  mentioned by, uncertain: "):
            return [pattern.sub(repl, item) for item in re.split(r"(?<=\)), ", body)]
        return [pattern.sub(repl, item) for item in body.split(", ")]

    while i < len(lines):
        line = lines[i]
        if _LOOKUP_USERS.search(line):
            out.append(_LOOKUP_USERS.sub(lambda m: f"  used by {int(m[1]) + int(m[2])}", line))
            i += 1
        elif line.startswith(("  refers to: ", "  mentions, uncertain: ")):
            items = split_items(line, "  refers to: " if line.startswith("  refers to: ") else "  mentions, uncertain: ", _REF_REASON, "")
            if line.startswith("  refers to: ") and i + 1 < len(lines) and lines[i + 1].startswith("  mentions, uncertain: "):
                items += split_items(lines[i + 1], "  mentions, uncertain: ", _REF_REASON, "")
                i += 1
            out.append("  refers to: " + ", ".join(sorted(items)))
            i += 1
        elif line.startswith("  used by: "):
            body = line[len("  used by: "):]
            if body in ("nothing in the workspace", "not found in what could be read"):
                out.append(line)
                i += 1
            else:
                items = [] if body == "nothing confirmed" else split_items(line, "  used by: ", _USER_REASON, ")")
                if i + 1 < len(lines) and lines[i + 1].startswith("  mentioned by, uncertain: "):
                    items += split_items(lines[i + 1], "  mentioned by, uncertain: ", _USER_REASON, ")")
                    i += 1
                out.append("  used by: " + ", ".join(sorted(items)))
                i += 1
        else:
            out.append(_UID_NOT_FOUND.sub("", line) if line.startswith("  depends on: ") else line)
            i += 1
    return "\n".join(out)


def told(named: dict | None, tree, states: dict[str, list]) -> bytes:
    """The result of a side. `named`: the differences on purpose, exactly; None where the workspace is not in git."""
    if isinstance(tree, Current):
        assert named is None or tree.named == named, f"on purpose: {dict(tree.named)}, expected {named}"
    counts, text = Counter(), {}
    for state, lines in states.items():
        text[state] = "\n".join(_unsplit_refs(line) if isinstance(line, str) else json.dumps(line, ensure_ascii=False, sort_keys=True) for line in lines)
        for label, (pattern, stays) in CHANGING.items():
            text[state], count = pattern.subn(stays, text[state])
            counts[label] += count
    return json.dumps({"taken out": dict(counts), "lines": {state: len(lines) for state, lines in states.items()}, **text}).encode()


def first_state(before: bytes, after: bytes) -> str:
    """The first state whose results differ, and its first line that does."""
    old, new = json.loads(before), json.loads(after)
    print(f"{sum(old['lines'].values())} lines in {len(old['lines'])} states; taken out: {old['taken out']}")
    for state in {**old, **new}:
        if old.get(state) != new.get(state):
            lines = zip(str(old.get(state)).split("\n"), str(new.get(state)).split("\n"))
            return f"{state}: " + next((f"\n  current {a[:600]}\n  new     {b[:600]}" for a, b in lines if a != b), "one side has more lines")
    return ""


def index_case(name: str, part, named: dict | None = None) -> Case:
    def side(kind):
        tree = kind()
        return told(named, tree, part(tree))
    return Case(name, partial(side, Current), partial(side, New), facts=first_state, bridged=True)


# ---------- the cases ----------

def training() -> None:
    shutil.copytree(TRAINING / "packages", WS / "packages")


@contextmanager
def built_anew(tree):
    """The rows a rebuild of the current tree gives, and then its store as it was. For the state it keeps something in that a rebuild does not."""
    store, kept, nodes = WS / ".creatio-index" / tree.STORE, Path("kept.sqlite"), lambda: [row for row in tables(tree) if row["table"] == "nodes"]
    before = nodes()
    for source, target in ((store, kept), (kept, store)):
        with closing(sqlite3.connect(source)) as one, closing(sqlite3.connect(target)) as other:
            one.backup(other)
        if target is kept:
            tree.index.index_workspace(WS, rebuild=True)
            tree.named[BROKEN_BASE] += sum(old != new for old, new in zip(before, nodes(), strict=True))
            yield


def after_each_change(make, tree) -> dict:
    make()
    tree.index.index_workspace(WS)
    changes, before = Changes(), tables(tree)
    states = {"a full build": before, "a full build, answers": answers(tree)}
    for step in STEPS:
        getattr(changes, step)()
        tree.index.index_workspace(WS)
        with built_anew(tree) if step == "a_file_broken" and isinstance(tree, Current) else nullcontext():
            rows = tree.expected(tables(tree), changes.legacy.relative_to(changes.package).as_posix() if step == STEPS[-1] else "", {})
            assert rows != before, f"{step} changed nothing"
            states[step], before = rows, rows
            said = answers(tree)
            states[f"{step}, answers"] = tree.without_label(said) if step == STEPS[-1] else said
    if isinstance(tree, Current):  # the label lives as long as the process: the answers of the next one are meant
        tree.index.LEGACY_ENCODED.clear()
    tree.index.index_workspace(changes.package, rebuild=True)
    states["the last change, answers"] = answers(tree)
    return states


def broken(tree) -> dict:
    fixture_workspace(WS)
    damaged = break_files(WS)
    assert len(damaged) == 12
    return {"first refresh": [tree.index.index_workspace(WS)], "tables": tables(tree), "answers": answers(tree),
            "the broken ones": [tree.index.find_schema(WS, path.split("/")[2]) for path in damaged]}


def by_one_rule(tree, rows: list[dict]) -> list[dict]:
    """The folder `usrorder` holds the schema `UsrOrder`: for the current tree the item names another one, which is itself."""
    if not isinstance(tree, Current):
        return rows
    entries = {(row["package"], row["name"]): json.loads(row["entry"]) for row in rows if row["table"] == "nodes"}
    found = [without_itself(row, entries) if row["table"] in ("nodes", "refs") else row for row in rows]
    tree.named[CASE] += sum(before != after for before, after in zip(rows, found))
    return [row for row in found if row]


def of_a_real_disk(tree) -> dict:
    shapes_workspace(WS)
    said = {"first refresh": [tree.index.index_workspace(WS)], "tables": by_one_rule(tree, tables(tree))}
    return said | {"answers": [tree.index.find_schema(WS, name) for name in ("UsrShipment", "UsrInside", "UsrBare", "UsrMade", "UsrStates")]}


def with_a_nameless_one(tree) -> dict:
    """A schema arrives whose descriptor says no UId. The current tree ends the refresh there and keeps what it had. What is expected is that, and of `crt_ep` the
    same rows beside those of the one item, which says what is missing."""
    shapes_workspace(WS)
    tree.index.index_workspace(WS)
    add_nameless(WS, "UsrNoUId")
    try:
        tree.index.index_workspace(WS)
        said = "refreshed"
    except KeyError as error:
        said = str(error)
        tree.named["a descriptor without a UId ends the refresh"] += 1
    rows = by_one_rule(tree, tables(tree))
    if isinstance(tree, New):
        own = [row for row in rows if row.get("node", row.get("name")) == "UsrNoUId"]
        assert said == "refreshed" and {row["table"] for row in own} == {"nodes", "files"} and "missing UId" in json.loads(own[0]["entry"])["error"], (said, own)
        rows = [row for row in rows if row not in own]
        next(row for row in rows if row["table"] == "packages" and row["name"] == "UsrShapes")["unreadable"] -= 1
    return {"tables": rows}


def utf_16(tree) -> dict:
    """The reader of the current tree takes it for cp1251 and finds nothing in it; the platform does not read it."""
    fixture_workspace(WS, "sqlscripts_UsrPkg", "describe_UsrPkg")
    script = sorted(WS.glob("packages/sqlscripts_UsrPkg/SqlScripts/*/*.sql"))[0]
    code = sorted(WS.glob("packages/describe_UsrPkg/Files/cs/*.cs"))[0]
    for path in (script, code):
        path.write_bytes(path.read_bytes().decode("utf-8-sig").encode("utf-16"))
        os.utime(path, (BROKEN_AT, BROKEN_AT))
    refused = {script.parent.name: f"SqlScripts/{script.parent.name}/{script.name}: UTF-16; the platform reads UTF-8",
               f"Files/cs/{code.name}": f"Files/cs/{code.name}: UTF-16; the platform reads UTF-8"}
    tree.index.index_workspace(WS)
    return {"tables": tree.expected(tables(tree), "", refused)}


def with_a_project(tree) -> dict:
    """The version picks the stock objects. One package is refreshed alone before the others hear of its change, and a folder lost its descriptor."""
    fixture_workspace(WS, "describe_UsrPkg", "objects_UsrPkg", "pages_UsrPkg", "process_UsrPkg")
    project = WS / "project.json"
    project.write_text(json.dumps({"environment": {"platformVersion": "8.2.3"}, "culture": "uk-UA"}), encoding="utf-8")
    index, states = tree.index, {}
    states["with the version"] = [index.index_workspace(WS, project=str(project)), *tables(tree), index.lookups(WS, limit=0)]
    changes = Changes()
    changes.a_schema_renamed()
    states["one package alone"] = [index.index_workspace(changes.package), *tables(tree), *tree.of_it_alone([index.find_schema(changes.package, changes.renamed.name), index.lookups(changes.package, limit=0)], changes.package.name)]
    states["and then all"] = [index.index_workspace(WS), *tables(tree)]
    (changes.renamed / "descriptor.json").unlink()
    code = sorted(WS.glob("packages/*/Files/cs/*.cs"))[0]
    states["found by"] = [index.find_schema(WS, name) for name in (code.stem, code.name, f"Files/cs/{code.name}", changes.renamed.name)]
    return states


def with_one_name(tree) -> dict:
    """An object and a script of one name in one package. The current tree makes one item of them: the facts of the object with the files of the script. It is
    right about each of them alone, so what is expected of both is its answer about the object, and the script's own part of its answer about the script."""
    fixture_workspace(WS, "pages_UsrPkg", "objects_UsrPkg", "data_UsrPkg")
    package, name, kept = WS / "packages/pages_UsrPkg", "UsrOrder", Path("kept")
    script, parts = package / "SqlScripts" / name, [package / "Schemas" / name, *sorted((package / "Resources").glob(f"{name}.*"))]
    alone, only_script = {}, {}

    def add_script():
        script.mkdir(parents=True)
        says = {"UId": uid("script"), "Name": name, "DBEngineType": 2, "InstallType": 1}
        for file, text in (("descriptor.json", json.dumps({"SqlScript": says})), (f"{name}.sql", 'select 1 from "UsrOrderStatus";')):
            (script / file).write_text(text, encoding="utf-8")
            os.utime(script / file, (BROKEN_AT, BROKEN_AT))

    def move(folders, target):
        for folder in folders:
            (target / folder.parent.name).mkdir(parents=True, exist_ok=True)
            folder.rename(target / folder.parent.name / folder.name)

    def seen() -> dict:
        tree.index.index_workspace(WS)
        return {"rows": tables(tree), "answer": tree.index.find_schema(WS, name, 0).splitlines(), "lookups": tree.index.lookups(WS, limit=0).splitlines()}

    def both() -> dict:
        found = seen()
        return tree.with_a_script(alone, only_script, package.name, name) if isinstance(tree, Current) else found

    states = {}
    alone |= seen()
    add_script()
    if isinstance(tree, Current):  # it has to see the script alone first
        move(parts, kept)
        only_script |= seen()
        move([kept / part.parent.name / part.name for part in parts], package)
    states["both"] = both()
    move(parts, kept)
    states["the script alone"] = seen()
    if isinstance(tree, Current):  # another package has an object of the name
        states["the script alone"]["answer"].insert(0, BOTH.format(name))
        tree.named["an answer about both"] += 1
    move([kept / part.parent.name / part.name for part in parts], package)
    states["both again"] = both()
    shutil.rmtree(package / "SqlScripts")
    states["the object alone"] = seen()
    assert states["the object alone"] == alone and states["both"] == states["both again"]
    return {f"{state}, {what}": lines for state, found in states.items() for what, lines in found.items()}


def with_other_spellings(tree) -> dict:
    """An object, and a child, a binding and a script that spell its name otherwise, in Latin and in Cyrillic letters; then it is asked for in that spelling. The current
    tree is right when all spell it alike, so what is expected is what it says then, with the spelling of the child put back."""
    kinds, package = ("UsrKind", "\u0423\u0441\u0440\u0412\u0438\u0434"), WS / "packages/UsrPkg"

    def make(spelled):
        files = {"descriptor.json": {"Descriptor": {"UId": uid("package"), "Name": "UsrPkg"}}}
        for number, kind in enumerate(kinds):
            named = spelled(kind)
            for name, parent in ((kind, {"UId": "11ab4bcb-9b23-4b6d-9c86-520fae925d75", "Name": "BaseLookup"}), (f"{kind}2", {"UId": uid(kind), "Name": named})):
                files[f"Schemas/{name}/descriptor.json"] = {"Descriptor": {"UId": uid(name), "Name": name, "ManagerName": "EntitySchemaManager", "Parent": parent}}
                files[f"Schemas/{name}/metadata.json"] = {"MetaData": {"Schema": {}}}
            files[f"Data/UsrRows{number}/descriptor.json"] = {"Descriptor": {"UId": uid(f"rows {number}"), "Name": f"UsrRows{number}", "Schema": {"UId": uid(kind), "Name": named}, "Columns": []}}
            files[f"Data/UsrRows{number}/data.json"] = {"PackageData": []}
            files[f"SqlScripts/UsrView{number}/descriptor.json"] = {"SqlScript": {"UId": uid(f"view {number}"), "Name": f"UsrView{number}", "DBEngineType": 2, "InstallType": 1}}
            files[f"SqlScripts/UsrView{number}/UsrView{number}.sql"] = f"select 1 from {named};"
        for path, content in files.items():
            (package / path).parent.mkdir(parents=True, exist_ok=True)
            (package / path).write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False), encoding="utf-8")
            os.utime(package / path, (BROKEN_AT, BROKEN_AT))
        tree.index.index_workspace(WS)

    def answers_about(names):
        return [tree.index.find_schema(WS, name, 0) for name in names] + [tree.index.lookups(WS, limit=0)]

    expected = None
    if isinstance(tree, Current):
        make(str)
        expected = answers_about([*kinds, *kinds, *(f"{kind}2" for kind in kinds)])
        for kind in kinds:
            expected = [text.replace(f"parent {kind}", f"parent {kind.swapcase()}") for text in expected]
        shutil.rmtree(WS)
    make(str.swapcase)
    rows, said = tables(tree), answers_about([*kinds, *(kind.swapcase() for kind in kinds), *(f"{kind}2" for kind in kinds)])
    if expected:
        tree.named[CASE] += sum(old != new for old, new in zip(said, expected, strict=True))
        said = expected
    return {"tables": rows, "answers": said}


class MadeUpSite:
    """The same rows for the same statement."""

    def __init__(self):
        self.asked = []

    def sql(self, text: str) -> list[dict]:
        self.asked.append(text)
        names = re.findall(r"'(Usr\w+|Account|Contact)'", text)
        if "information_schema" in text:
            columns = (("Id", "uuid", None), ("UsrExtraId", "uuid", None), ("UsrLost", "character varying", "50"))
            return [{"object": name, "column": column, "type": kind, "length": length} for name in names[:-1] for column, kind, length in columns]
        if "with recursive" in text:
            return [{"object": name, "key": "Columns.UsrExtra.Caption", "package": "UsrFar", "replacing": "false", "depth": "0", "caption": "Extra"} for name in names]
        return [{"name": "UsrOnlyThere", "uid": uid("there").upper(), "manager": "EntitySchemaManager", "package": "UsrFar", "caption": ""}]


def null_object_metadata(tree) -> dict:
    """An object whose metadata is `null` or `[]`: the current tree reads it as an object without columns, `crt_ep` makes it an error."""
    fixture_workspace(WS, "objects_UsrPkg")
    package = WS / "packages/objects_UsrPkg"
    targets = sorted(path.parent.name for path in package.glob("Schemas/*/metadata.json"))[:2]
    assert len(targets) == 2, targets
    for name, raw in zip(targets, ("null", "[]")):
        path = package / "Schemas" / name / "metadata.json"
        path.write_text(raw, encoding="utf-8")
        os.utime(path, (BROKEN_AT, BROKEN_AT))
    tree.index.index_workspace(WS)
    rows = tables(tree)
    if isinstance(tree, Current):
        tree.named["object metadata null or [] is an error"] += len(targets)
        rows = [row for row in rows if row.get("node", row.get("name")) not in targets]
    else:
        bad = [row for row in rows if row["table"] == "nodes" and row["name"] in targets]
        assert len(bad) == len(targets) and all("expected a JSON object" in json.loads(row["entry"]).get("error", "") for row in bad), bad
        next(row for row in rows if row["table"] == "packages" and row["name"] == "objects_UsrPkg")["unreadable"] -= len(targets)
        rows = [row for row in rows if row.get("node", row.get("name")) not in targets]
    return {"tables": rows}


def two_passes(tree) -> dict:
    fixture_workspace(WS, "describe_UsrPkg", "objects_UsrPkg", "pages_UsrPkg")
    strings = WS / "install/UsrBase/Resources/BaseEntity.Entity/resource.en-US.xml"
    strings.parent.mkdir(parents=True)
    strings.write_text('<Resources><Item Name="Columns.CreatedOn.Caption" Value="Created on" /><Item Name="Columns.UsrLost.Caption" Value="x" /></Resources>', encoding="utf-8")
    (WS / "project.json").write_text(json.dumps({"paths": {"platform": "install"}}), encoding="utf-8")
    made_up = MadeUpSite()
    tree.environment.open_environment = lambda name, project=None: made_up
    states = {turn: [tree.index.index_workspace(WS, env="dev"), *tables(tree, PASSES)] for turn in ("first", "again")}
    assert len(made_up.asked) == 6 and len(states["first"]) >= 11, (len(made_up.asked), len(states["first"]))
    tree.environment.open_environment = lambda name, project=None: {}[name]
    states["an unknown site"] = [tree.index.index_workspace(WS, env="dev")]
    return {**states, "asked": made_up.asked, "only there": [tree.index.find_schema(WS, "UsrOnlyThere")]}


CHANGES = {"the label of a mended file": 1, "the label of a mended file, in an answer": 3, BROKEN_BASE: 1}
CASES = [
    index_case("index of the fixtures, twelve changes", partial(after_each_change, partial(fixture_workspace, WS)), {**CHANGES, CASE: 11, LOOKUP: 39}),
    index_case("index of broken files", broken, {LOOKUP: 6}),
    index_case("index of the shapes of a real disk", of_a_real_disk, {CASE: 2}),
    index_case("index beside a descriptor without a UId", with_a_nameless_one, {"a descriptor without a UId ends the refresh": 1, CASE: 2}),
    index_case("index of files in UTF-16", utf_16, {"UTF-16 is not cp1251": 2, "UTF-16 is an error": 2}),
    index_case("index with a project", with_a_project, {ALONE: 3}),
    index_case("index of an object and a script of one name", with_one_name, {"a row of a script beside the object of its name": 10, "an answer about both": 3, "a lookup the script uses as well": 2, LOOKUP: 12}),
    index_case("index of a name in other spellings", with_other_spellings, {CASE: 5}),
    index_case("index of object metadata null and list", null_object_metadata, {"object metadata null or [] is an error": 2}),
    index_case("site and installation of the index", two_passes, {}),
]
def source_schema_classes() -> bytes:
    """Training ground built twice (without and with `SourceCodeSchemaManager` classes): only `refs` and `entry.refs`/`reasons` grow, all to a `source` schema."""
    training()
    tree = New()
    tree.index.index_workspace(WS, rebuild=True)
    without = tables(tree)
    with patch.object(tree.coordinator, "symbols", tree._all_symbols):
        tree.index.index_workspace(WS, rebuild=True)
    with_classes = tables(tree)
    sources = {r["name"] for r in with_classes if r["table"] == "nodes" and r["kind"] == "source"}
    before_refs = {(r["package"], r["node"], r["to_name"]) for r in without if r["table"] == "refs"}
    after_refs = {(r["package"], r["node"], r["to_name"]) for r in with_classes if r["table"] == "refs"}
    added = after_refs - before_refs
    assert before_refs < after_refs and len(added) == 4 and all(to in sources for _, _, to in added), added
    by_node: dict[tuple[str, str], set[str]] = {}
    for pkg, node, to in added:
        by_node.setdefault((pkg, node), set()).add(to)
    stripped = [
        {**r, "entry": json.dumps(json.loads(r["entry"]) | {"refs": [n for n in json.loads(r["entry"])["refs"] if n not in by_node[r["package"], r["name"]]]}, ensure_ascii=False)}
        if r["table"] == "nodes" and (r["package"], r["name"]) in by_node else r
        for r in with_classes if not (r["table"] == "refs" and (r["package"], r["node"], r["to_name"]) in added)
    ]
    assert stripped == without
    return b"ok"


if TRAINING.is_dir():
    CASES.append(index_case("index of the training ground, twelve changes", partial(after_each_change, training), {**CHANGES, CASE: 2, LOOKUP: 1}))
    CASES.append(Case("classes of a source schema on the training ground", lambda: b"ok", source_schema_classes, bridged=True))
else:
    print("skipped the index of the training ground: needs the training ground")
