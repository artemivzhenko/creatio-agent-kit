"""The ground of the model against the current tree, over the toolkit fixtures and the optional training ground.

The questions are here, the two trees that answer them in `sides.py`, and with them the differences on purpose."""

import json
import tempfile
from collections import Counter
from functools import partial
from pathlib import Path

from run import Case, TREES, difference
from sides import Current, New, kind_of

TOOLS = TREES["current"]
TRAINING = TOOLS.parents[4] / "training-ground" / "packages"


SAMPLE = """﻿# two objects, the lookup first
UsrContractType,Contract type,[S60-T01] contract kinds,lookup

UsrContract,Contract,[S60-T01] contracts register,,t
UsrNumber,Number,text,,rip
"UsrNote, long",Note,mtext
UsrAmount,Amount,dec2,,,0
"""


SAVED = {"UsrLegacy.cs": "\u041f\u0440\u0438\u0432\u0435\u0442".encode("cp1251"), "Schemas/UsrOrder/metadata.json": b"{}\r\n",
         "Schemas/UsrOrder/descriptor.json": '\ufeff{"Descriptor":{"UId":"u","Name":"UsrOrder","ModifiedOnUtc":"/Date(1)/"}}'.encode(),
         "Resources/UsrOrder.Entity/resource.en-US.xml": ('\ufeff<?xml version="1.0" encoding="utf-8"?>\r\n<Resources Culture="en-US">\r\n\t<Group Type="String">\r\n'
                                                          '\t\t<Items>\r\n\t\t\t<Item Name="UsrZ.Caption" Value="Z" />\r\n\t\t</Items>\r\n\t</Group>\r\n</Resources>').encode()}


def fail(error: OSError) -> None:
    raise error


def row_tree(row):
    return list(row), [row_tree(child) for child in row.sub]


def _stored_filters(node):
    if isinstance(node, dict):
        for v in node.values():
            yield from ([v] if isinstance(v, str) and "serializedFilterEditData" in v else _stored_filters(v))
    elif isinstance(node, list):
        for v in node:
            yield from _stored_filters(v)


PROBE_COLUMNS = {
    "Activity": {"ShowInScheduler": ("Boolean", None), "StartDate": ("DateTime", None), "DueDate": ("DateTime", None), "Owner": ("Lookup", "Contact"),
                 "Lead": ("Lookup", "Lead"), "IsAutoSubmitted": ("Boolean", None), "ActivityCategory": ("Lookup", "ActivityCategory")},
    "ActivityParticipant": {"Activity": ("Lookup", "Activity"), "Participant": ("Lookup", "Contact")},
    "City": {"TimeZone": ("Lookup", "TimeZone")}, "Contact": {"City": ("Lookup", "City")},
    "Opportunity": {"Account": ("Lookup", "Account"), "Stage": ("Lookup", "OpportunityStage")},
    "OpportunityStage": {"Successful": ("Boolean", None), "End": ("Boolean", None)}, "Account": {"Industry": ("Lookup", "AccountIndustry")},
    "Call": {"Lead": ("Lookup", "Lead")}, "FormSubmit": {"AdCampaign": ("Lookup", "AdCampaign"), "Contact": ("Lookup", "Contact")},
    "Lead": {"QualifyStatus": ("Lookup", "QualifyStatus"), "MovedToFinalStateOn": ("DateTime", None)}, "QualifyStatus": {"IsFinal": ("Boolean", None)},
}

class Names:
    def __init__(self, schema=None):
        self.names = {}
        self.ids = {}
        if schema:
            for parameter in schema["FJ1"]:
                self.add("Parameter", parameter)
            for element in schema["BK4"]:
                self.add("Element", element)
                for parameter in element.get("BP2", []):
                    self.add("Parameter", parameter, element["A2"])

    def add(self, kind, item, parent=None):
        self.names[item["UId"]] = item["A2"]
        self.ids[kind, item["A2"], parent] = item["UId"]

    def uid_of(self, kind, name, parent=None):
        return self.ids.get((kind, name, parent), name)

    def name_of(self, uid):
        return self.names.get(uid)


def lookup_rows(node):
    if isinstance(node, list):
        for child in node:
            yield from lookup_rows(child)
    elif isinstance(node, dict):
        if "Name" in node and "value" in node:
            yield node["Name"], (node["value"], node["Name"])
        for child in node.values():
            yield from lookup_rows(child)


def counted(counts, payload):
    for label, (actual, minimum) in counts.items():
        assert actual >= minimum, f"{label}: {actual}, expected at least {minimum}"
    return json.dumps(counts).encode() + b"\n" + payload


def counted_case(name, current, new, compare=difference):
    """A case that prints how many inputs it had; `compare` finds the difference."""
    case = Case(name, current, new)

    def facts(before, after):
        counts = json.loads(before.partition(b"\n")[0])
        print(", ".join(f"{label} {n} (minimum {low})" for label, (n, low) in counts.items()))
        return compare(case, before, after)

    return Case(name, current, new, facts=facts)


def by_input(case, before, after) -> str:
    """The difference inside the first input whose results differ, with the name of that input."""
    (_, _, before), (_, _, after) = before.partition(b"\n"), after.partition(b"\n")
    if before == after:
        return ""
    old, new = json.loads(before), json.loads(after)
    old, new = ({name: json.dumps(value).encode() for name, value in side.items()} for side in (old, new))
    names = [name for name in {**old, **new} if old.get(name) != new.get(name)]
    if not names:  # the order of the inputs
        return difference(case, before, after)
    return f"{len(names)} input(s) differ, first {names[0]!r}: " + difference(case, old.get(names[0], b"absent"), new.get(names[0], b"absent"))


def part_case(name, part, on_purpose=None):
    """`part(tree)` gives (counts, {input: result}); a tree is `Current` or `New`. `on_purpose`: how many inputs differ under
    each name, exactly; None where the inputs are not in git."""
    def side(tree):
        tree = tree()
        counts, results = part(tree)
        if isinstance(tree, Current):
            assert on_purpose is None or tree.named == on_purpose, f"on purpose: {dict(tree.named)}, expected {on_purpose}"
            counts |= {f"on purpose: {name}": (n, 1) for name, n in tree.named.items()}
        return counted(counts, json.dumps(results).encode())

    return counted_case(name, lambda: side(Current), lambda: side(New), by_input)


def rebuild(tree) -> dict:
    filters, expressions = tree.filters, tree.expressions
    probe = TOOLS / "process/tests/fixtures/UsrFilterProbe/Schemas"
    results = {}
    for path in sorted(probe.glob("*/metadata.json")):
        metadata = json.loads(path.read_text(encoding="utf-8-sig"))
        names = Names(metadata["MetaData"]["Schema"])
        for number, raw in enumerate(dict.fromkeys(_stored_filters(metadata)), 1):
            stored = filters.load(raw)
            rows = dict(lookup_rows(stored))

            def decode(value):
                return expressions.decode(value, names)

            text = filters.summarize(stored, decode=decode)
            root, _, grammar = text.partition(" where ")
            base = {"Id": ("Guid", None), "CreatedOn": ("DateTime", None)}
            built = tree.build(root, grammar, lambda e: {**base, **PROBE_COLUMNS.get(e, {})},
                               lambda value: expressions.encode(value, names),
                               lambda schema, value: rows.get(value))
            assert filters.summarize(filters.load(built), decode=decode) == text, text
            results[f"{path.parent.name}, stored filter {number}"] = text, built
    return results


# ---------- the parts ----------

FIXTURES = {"descriptor": 130, "whole metadata": 28, "metadata diff": 45, "properties": 68, "captions": 294, "SQL body": 5, "data": 54}
CHANGED = {"the last line break stays": 25, "a date without the escaped slash stays so": 3}
DIFFS = {"LF in the values of a diff": 73, "LF between the lines of a diff": 1}


def files_of(root):
    """(name, path, kind) of every file of the packages that the ground reads."""
    for parent, _, names in root.walk(on_error=fail):
        if root == TOOLS and "fixtures" not in parent.parts or ".creatio-index" in parent.parts:
            continue
        for path in (parent / name for name in names if name.endswith((".json", ".xml", ".sql"))):
            if kind := kind_of(path, path.read_text(encoding="utf-8-sig")):
                yield path.relative_to(root).as_posix(), path, kind


def unchanged_files(root, tree):
    results, kinds = {}, Counter()
    for name, path, kind in files_of(root):
        results[name] = tree.unchanged(path, kind)
        assert results[name].encode() == path.read_bytes(), f"{name} does not come back"
        kinds[kind] += 1
    return {kind: (kinds[kind], least if root == TOOLS else 1) for kind, least in FIXTURES.items()}, results


def changed_files(root, tree):
    results, kinds = {}, Counter()
    for name, path, kind in files_of(root):
        for how, text in tree.changed(path, kind).items():
            results[f"{name}, {how}"] = text
            kinds[f"{kind}, {how}"] += 1
    return {kind: (n, 1) for kind, n in kinds.items()}, results


def whole_schemas(root, tree):
    """Read whole by the one reader of the base, each is untouched. The current tree has a reader for each kind, so its side only says so."""
    results = {}
    for path in sorted(root.rglob("Schemas/*/metadata.json")):
        if (root != TOOLS or "fixtures" in path.parts) and (path.parent / "descriptor.json").is_file():
            results[path.relative_to(root).as_posix()] = isinstance(tree, Current) or tree.is_untouched(path.parents[2], path.parent.name)
    return {"schemas": (len(results), 72 if root == TOOLS else 1)}, results


def saves(tree):
    with tempfile.TemporaryDirectory() as folder:
        package = Path(folder)
        for name, data in SAVED.items():
            (package / name).parent.mkdir(parents=True, exist_ok=True)
            (package / name).write_bytes(data)
        results = {"a cp1251 file": tree.encoding(package / "UsrLegacy.cs")}
        for name, shown in tree.saves(package):
            results[name] = [shown, {file: (package / file).read_bytes().hex() for file in SAVED}]
        return {"inputs": (len(results), 3)}, results


def scripts(tree):
    results = {}
    for package in sorted({path.parents[2] for path in TOOLS.glob("*/tests/fixtures/**/SqlScripts/*/descriptor.json")}):
        results |= {f"{package.relative_to(TOOLS).as_posix()}, {name}": words for name, words in tree.scripts(package).items()}
    read = len(results)
    with tempfile.TemporaryDirectory() as folder:
        for given in (("UsrDemoPostgreSql", "select 1;\nselect 2;\n", "postgresql", "after-data"), ("UsrDemoPg", "do $$ x $$\nGO\n", "mssql", "before-package", True), ("UsrEmpty", "")):
            words = tree.create_script(Path(folder), *given)
            made = sorted((Path(folder) / "SqlScripts" / given[0]).iterdir())
            results[f"created {given[0]}"] = [words, {path.name: path.read_bytes().hex() for path in made}]
    return {"scripts": (read, 5), "created": (len(results) - read, 3)}, results


def fixtures(pattern) -> dict:
    """{name: path} of the test packages of every toolkit."""
    return {path.relative_to(TOOLS).as_posix(): path for path in sorted(TOOLS.glob(f"*/tests/fixtures/**/{pattern}"))}


def toon_blocks(tree):
    def rows(blocks):
        return [[row_tree(row) for row in block] for block in blocks]

    results = {name: rows(tree.toon.read_blocks(text)) for name, text in (
        ("quotes, comments and a BOM", SAMPLE),
        ("indented rows", "Head,x\nRead,read\n  entity,UsrContract\n  filter\n    UsrAmount,>,1\n  collection,\nDone,end\n"))}
    paths = fixtures("*.toon")
    results.update((name, rows(tree.read_toon(path))) for name, path in paths.items())
    return {"*.toon": (len(paths), 27)}, results


def expression_texts(tree):
    expressions, results = tree.expressions, {}
    for text in ("UsrAmount >= 100; UsrStatus filled; UsrType not-contain x; UsrOwner = sys:CurrentUser; UsrNote = 'a;b'",
                 "UsrA = {Parameter:Counter}; UsrB = {Record:UsrC}", "Name = O'Brien; UsrAmount > 1"):
        results[text] = expressions.describe(expressions.parse(text))
    for text in ("{Parameter:Counter}", "{Element:Step1.Parameter:Result.EntityColumn:UsrName}"):
        encoded = expressions.encode(text, Names())
        results[text] = [encoded, expressions.decode(encoded, Names())]
    return {"texts": (len(results), 5)}, results


def filter_texts(tree):
    results = {}
    try:
        tree.build("UsrOrder", "UsrClient.X = 1", {"UsrClient": ("Lookup", "Account")})
    except KeyError as error:
        results["an unknown column"] = type(error).__name__, str(error), error.args
    else:
        raise AssertionError("unknown column accepted")
    columns = {"UsrNumber": ("ShortText", None), "UsrTotal": ("Float", None), "UsrA": ("ShortText", None)}
    for text in ("UsrA not contains z", "UsrNumber = A or UsrNumber = B; UsrTotal > 5"):
        built = tree.build("UsrOrder", text, columns)
        results[text] = [built, tree.filters.summarize(tree.filters.load(built))]
    rebuilt = rebuild(tree)
    return {"stored filters": (len(rebuilt), 12)}, {**results, **rebuilt}


def diffs(tree):
    diff = tree.diff
    parent = {"D1": True, "D2": [{"UId": "c1", "A2": "Id", "E6": True}]}
    change = diff.SchemaDiff('= MetaData.Schema.A2 "X"\n= MetaData.Schema.D2.["gone"].E6 true')
    change.set(parent, diff.path_of("D10"), True)
    change.set(parent, diff.path_of("D2", ("c1",), "E6"), False)
    change.delete(parent, diff.path_of("D1"))
    paths = fixtures("metadata.json")
    results = {name: tree.parse_diff(path.read_text(encoding="utf-8-sig")) for name, path in paths.items()}
    return {"metadata.json": (len(paths), 73)}, {"a changed diff": [tree.rendered(change), *tree.apply(change, parent)], **results}


def outlines(tree):
    paths, results, members = fixtures("*.cs"), {}, 0
    for name, path in paths.items():
        results[name], bodies, here = tree.outline(path.parents[2], path)
        results |= {f"{name}, member {member}": body for member, body in bodies.items()}
        members += here
    return {"*.cs": (len(paths), 17), "members": (members, 47)}, results


def masks(tree):
    results = {text: tree.mask(text) for text in ('a = /[{"]/g; b = c / 2;', "x = `a{${b}`;\n// }")}
    paths = fixtures("*.cs")
    results.update((name, tree.mask(tree.text(path))) for name, path in paths.items())
    return {"*.cs": (len(paths), 17)}, results


def file_cases(name, root, none=None, changed=None):
    return [part_case(f"{name} files, unchanged", partial(unchanged_files, root), none), part_case(f"{name} files, changed", partial(changed_files, root), changed),
            part_case(f"{name} schemas, read whole", partial(whole_schemas, root), none)]


CASES = [
    *file_cases("fixture", TOOLS, {}, CHANGED),
    part_case("SQL scripts", scripts, {}),
    part_case("saved schemas and cp1251", saves, {"the stamp in the dry run": 1}),
    part_case("TOON blocks", toon_blocks, {}),
    part_case("expressions and meta paths", expression_texts, {}),
    part_case("filters", filter_texts, {}),
    part_case("metadata diffs", diffs, DIFFS),
    part_case("C# outlines", outlines, {}),
    part_case("masked source text", masks, {}),
]
if TRAINING.is_dir():
    CASES += file_cases("training", TRAINING)
else:
    print("skipped training files: needs the training ground")
