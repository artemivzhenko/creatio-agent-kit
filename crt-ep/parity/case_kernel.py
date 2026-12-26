"""Kernel parity over the toolkit fixtures and the optional training ground."""

import json
import tempfile
import uuid
from contextlib import contextmanager
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from run import Case, TREES, difference

TOOLS = TREES["current"]
TRAINING = TOOLS.parents[4] / "training-ground" / "packages"


SAMPLE = """﻿# two objects, the lookup first
UsrContractType,Contract type,[S60-T01] contract kinds,lookup

UsrContract,Contract,[S60-T01] contracts register,,t
UsrNumber,Number,text,,rip
"UsrNote, long",Note,mtext
UsrAmount,Amount,dec2,,,0
"""


def fail(error: OSError) -> None:
    raise error


def round_trip(root, files, schema, resources, sqlscript) -> bytes:
    """Compare each write to its input before comparing the two trees."""
    results = []
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copy"
        for parent, _, names in root.walk(on_error=fail):
            if root == TOOLS and "fixtures" not in parent.parts:
                continue
            rendered = {}
            if any(name.startswith("resource.") and name.endswith(".xml") for name in names):
                rendered.update(resources.Resources(parent).files())
            if parent.parent.name == "SqlScripts" and "descriptor.json" in names:
                rendered.update(sqlscript.SqlScript(parent.parent.parent, parent.name).files())
            for name in names:
                path = parent / name
                if path in rendered:
                    text, bom = rendered[path]
                elif name == "descriptor.json":
                    text, bom = schema.Descriptor(path).text, files.read_text(path)[1]
                elif name == "metadata.json" or path.suffix in (".xml", ".sql"):
                    text, bom = files.read_text(path)
                else:
                    continue
                files.write_text(copy, text, bom)
                before, after = path.read_bytes(), copy.read_bytes()
                relative = path.relative_to(root).as_posix()
                if before != after:
                    at = next((i for i, pair in enumerate(zip(before, after)) if pair[0] != pair[1]), min(len(before), len(after)))
                    raise AssertionError(f"{relative} byte {at}: {before[at:at+16]!r} -> {after[at:at+16]!r}")
                results.append((relative, after))
    return counted({"files": (len(results), 502 if root == TOOLS else 1)}, b"".join(name.encode() + b"\0" + data for name, data in sorted(results)))


def current_files(root) -> bytes:
    from creatio_schemas import files, resources, schema, sqlscript
    return round_trip(root, files, schema, resources, sqlscript)


def new_files(root) -> bytes:
    from crt_ep.infrastructure.files import files, resources, schema, sqlscript
    return round_trip(root, files, schema, resources, sqlscript)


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
    if before == after:
        return ""
    old, new = (json.loads(side.partition(b"\n")[2]) for side in (before, after))
    old, new = ({name: json.dumps(value).encode() for name, value in side.items()} for side in (old, new))
    names = [name for name in {**old, **new} if old.get(name) != new.get(name)]
    if not names:  # the counts or the order of the inputs
        return difference(case, before, after)
    return f"{len(names)} input(s) differ, first {names[0]!r}: " + difference(case, old.get(names[0], b"absent"), new.get(names[0], b"absent"))


def part_case(name, part):
    """`part(tree)` gives (counts, {input: result}); a side hands in its own modules."""
    def side(tree):
        counts, results = part(tree())
        return counted(counts, json.dumps(results).encode())

    return counted_case(name, lambda: side(current), lambda: side(new), by_input)


@contextmanager
def fixed_ids():
    """The same identifiers on both sides, from 1 again for each input."""
    ids = count(1)
    with patch.object(uuid, "uuid4", lambda: uuid.UUID(int=next(ids))):
        yield


def rebuild(filters, expressions) -> dict:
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
            with fixed_ids():
                built = filters.build(root, grammar, lambda e: {**base, **PROBE_COLUMNS.get(e, {})},
                                      lambda value: expressions.encode(value, names),
                                      lambda schema, value: rows.get(value))
            assert filters.summarize(filters.load(built), decode=decode) == text, text
            results[f"{path.parent.name}, stored filter {number}"] = text, built
    return results


def saves(tree):
    schema, files = tree.schema, tree.files

    class Sample(schema.Schema):
        RESOURCE_SUFFIX = "Entity"

        def load_metadata(self, text):
            self.text = text

        def render_metadata(self):
            return self.text

    with tempfile.TemporaryDirectory() as folder, patch.object(schema, "wcf_now", return_value="/Date(2)/"):
        package = Path(folder)
        legacy = package / "UsrLegacy.cs"
        legacy.write_bytes("\u041f\u0440\u0438\u0432\u0435\u0442".encode("cp1251"))
        results = {"a cp1251 file": [files.read_text(legacy), legacy.resolve() in files.LEGACY_ENCODED]}
        base = package / "Schemas/UsrOrder"
        base.mkdir(parents=True)
        files.write_text(base / "metadata.json", "{}\r\n", False)
        files.write_text(base / "descriptor.json", '{"Descriptor":{"ModifiedOnUtc":"/Date(1)/"}}', True)
        item = Sample(package, "UsrOrder")
        item.resources.set("UsrZ.Caption", "Z", ["en-US"])
        for path, (text, bom) in item.resources.files().items():
            files.write_text(path, text, bom)
        item = Sample(package, "UsrOrder")
        for name in ("saved without a change", "saved with a change"):
            result = results[name] = []
            if name == "saved with a change":
                item.text = '{"UsrOrder": true}\r\n'
                item.resources.set("UsrA.Caption", "A\tB")
                result.append(item.resources.rename_prefix("UsrA", "UsrB"))
            result.append(item.diff())
            item.save()
            result.append({path.relative_to(package).as_posix(): path.read_bytes().hex() for path in item.files()})
        return {"inputs": (len(results), 3)}, results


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
    results.update((name, rows(tree.toon.read_file(path))) for name, path in paths.items())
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
    filters, results = tree.filters, {}
    try:
        filters.build("UsrOrder", "UsrClient.X = 1", {"UsrClient": ("Lookup", "Account")})
    except KeyError as error:
        results["an unknown column"] = type(error).__name__, str(error), error.args
    else:
        raise AssertionError("unknown column accepted")
    columns = {"UsrNumber": ("ShortText", None), "UsrTotal": ("Float", None), "UsrA": ("ShortText", None)}
    for text in ("UsrA not contains z", "UsrNumber = A or UsrNumber = B; UsrTotal > 5"):
        with fixed_ids():
            built = filters.build("UsrOrder", text, columns)
        results[text] = [built, filters.summarize(filters.load(built))]
    rebuilt = rebuild(filters, tree.expressions)
    return {"stored filters": (len(rebuilt), 12)}, {**results, **rebuilt}


def diffs(tree):
    diff = tree.diff
    parent = {"D1": True, "D2": [{"UId": "c1", "A2": "Id", "E6": True}]}
    change = diff.SchemaDiff('= MetaData.Schema.A2 "X"')
    change.set(parent, diff.path_of("D10"), True)
    change.set(parent, diff.path_of("D2", ("c1",), "E6"), False)
    change.delete(parent, diff.path_of("D1"))
    paths = fixtures("metadata.json")
    results = {name: diff.parse_diff(path.read_text(encoding="utf-8-sig")) for name, path in paths.items()}
    return {"metadata.json": (len(paths), 73)}, {"a changed diff": [change.render(), change.apply(parent)], **results}


def outlines(tree):
    paths, results, members = fixtures("*.cs"), {}, 0
    for name, path in paths.items():
        outline = tree.source(path.parents[2], path)
        results[name] = [outline.describe(), outline.members()]
        for member in outline.members():
            results[f"{name}, member {member['name']}"] = outline.member(member["name"])
            members += 1
    return {"*.cs": (len(paths), 17), "members": (members, 47)}, results


def masks(tree):
    results = {text: tree.mask(text) for text in ('a = /[{"]/g; b = c / 2;', "x = `a{${b}`;\n// }")}
    paths = fixtures("*.cs")
    results.update((name, tree.mask(tree.files.read_text(path)[0])) for name, path in paths.items())
    return {"*.cs": (len(paths), 17)}, results


def current():
    from creatio_schemas.text import mask
    from creatio_schemas import schema, files, diff, expressions, filters, toon
    from creatio_schemas.csharp import CSharpSource
    return SimpleNamespace(toon=toon, expressions=expressions, filters=filters, diff=diff, source=CSharpSource, mask=mask, schema=schema, files=files)


def new():
    from crt_ep.domain import expressions
    from crt_ep.domain.expressions import filters
    from crt_ep.domain.schema import diff
    from crt_ep.shared.text import mask
    from crt_ep.infrastructure.files import schema, files, toon
    from crt_ep.infrastructure.files.csharp import CSharpSource
    return SimpleNamespace(toon=toon, expressions=expressions, filters=filters, diff=diff, source=CSharpSource, mask=mask, schema=schema, files=files)


CASES = [
    counted_case("fixture files", lambda: current_files(TOOLS), lambda: new_files(TOOLS)),
    part_case("TOON blocks", toon_blocks),
    part_case("expressions and meta paths", expression_texts),
    part_case("filters", filter_texts),
    part_case("metadata diffs", diffs),
    part_case("C# outlines", outlines),
    part_case("masked source text", masks),
    part_case("saved schemas and cp1251", saves),
]
if TRAINING.is_dir():
    CASES.append(counted_case("training files", lambda: current_files(TRAINING), lambda: new_files(TRAINING)))
else:
    print("skipped training files: needs the training ground")
