"""What a save does to each file. Every test here guards against a loss."""

import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from crt_ep.application.sqlscript.change import change
from crt_ep.domain.sqlscript.model import new_script
from crt_ep.domain.schema.captions import set_text
from crt_ep.domain.schema.model import set_caption
from crt_ep.infrastructure.files.files import TextFile, read_text
from crt_ep.infrastructure.files.formats import CAPTIONS, DIFF, JSON, TEXT, Format
from crt_ep.infrastructure.files.package import read_package
from crt_ep.infrastructure.files.project import read_project
from crt_ep.infrastructure.files.schema import read_descriptor, read_schema, stored_schema
from crt_ep.infrastructure.files.sqlscript.reader import read_script, script_uids, scripts
from crt_ep.infrastructure.files.store import Part, Stored, read_part
from crt_ep.shared.errors import RefusedSave, UnreadableFile

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
STAMP = int(NOW.timestamp()) * 1000
DESCRIPTOR = '{\r\n  "Descriptor": {\r\n    "UId": "u",\r\n    "Name": "UsrOrder",\r\n    "ModifiedOnUtc": "\\/Date(1)\\/",\r\n    "Caption": "Order"\r\n  }\r\n}'
METADATA = '{\r\n  "MetaData": {\r\n    "Schema": {\r\n      "A2": "UsrOrder"\r\n    }\r\n  }\r\n}'
RESOURCE = ('<?xml version="1.0" encoding="utf-8"?>\r\n<Resources Culture="en-US">\r\n\t<Group Type="String">\r\n\t\t<Items>\r\n\t\t\t<Item Name="Caption" Value="Order" />\r\n'
            '\t\t</Items>\r\n\t</Group>\r\n</Resources>')
FOLDER = "Schemas/UsrOrder"
RESOURCES = "Resources/UsrOrder.Entity"
TREE = {f"{FOLDER}/descriptor.json": "\ufeff" + DESCRIPTOR, f"{FOLDER}/metadata.json": METADATA, f"{RESOURCES}/resource.en-US.xml": "\ufeff" + RESOURCE}


@contextmanager
def package(files):
    with tempfile.TemporaryDirectory() as temp:
        for name, text in files.items():
            path = Path(temp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
        yield Path(temp)


def content(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def refused(act, *words, error=RefusedSave) -> None:
    try:
        act()
    except error as problem:
        assert all(word in str(problem) for word in words), (words, problem)
    else:
        raise AssertionError(f"not refused: {words}")


def rewrite(format, source: str, change) -> str:
    """One file of a model read, changed and saved; its text on disk."""
    with package({"UsrX/descriptor.json": DESCRIPTOR, "UsrX/x": source}) as folder:
        sources = {}
        descriptor, value = read_part(folder, "UsrX/descriptor.json", JSON, sources), read_part(folder, "UsrX/x", format, sources)
        stored = Stored(folder, "UsrX", value, lambda model: {"UsrX/descriptor.json": Part(JSON, descriptor), "UsrX/x": Part(format, model)}, sources)
        assert stored.changes(NOW) == {}
        stored.model = change(value) or value
        stored.save(NOW)
        assert stored.changes(NOW) == {}
        return (folder / "UsrX/x").read_bytes().decode()


# ---------- the table ----------

def test_unchanged_nothing_is_written():
    odd = '{ "Descriptor" : {"Name":"UsrOrder", "Name": "UsrOrder", "UId":"\\u0075","ModifiedOnUtc":"/Date(1)/"}}\r\n\n'  # no BOM, by hand, a repeated key
    commented = "\ufeff" + RESOURCE.replace("\t\t</Items>", "\t\t\t<!-- by hand --></Items>")
    lines = '= MetaData.Schema.A2 "UsrOrder"\r\n'
    for files in (TREE, TREE | {f"{FOLDER}/descriptor.json": odd, f"{FOLDER}/metadata.json": lines, f"{RESOURCES}/resource.en-US.xml": commented}):
        with package(files) as folder:
            stored, before = read_schema(folder, "UsrOrder", "Entity"), content(folder)
            assert stored.changes(NOW) == {} and stored.diff(NOW) == "" and stored.save(NOW) == [] and content(folder) == before


def test_change_through_the_repository():
    uid = "5d2a1c3e-0000-4000-8000-000000000001"
    with package({}) as folder:
        repo = scripts(folder)
        paths = ["SqlScripts/UsrOrder/descriptor.json", "SqlScripts/UsrOrder/UsrOrder.sql"]
        assert repo.new(new_script("UsrOrder", uid, "select 1\n")).save(NOW) == paths
        before = content(folder)
        preview = change(repo, "UsrOrder", NOW, body="select 2\n", dry_run=True)
        assert "+select 2" in preview.diff and not preview.paths and content(folder) == before
        result = change(repo, "UsrOrder", NOW, body="select 2\n", engine="oracle")
        assert result.paths == paths and not result.problems
        assert content(folder) == {paths[0]: before[paths[0]].replace(b'"DBEngineType": 2', b'"DBEngineType": 1'), paths[1]: b"select 2\r\n"}
        stored, before = repo.open("UsrOrder"), content(folder)
        stored.model.body = "select 3"
        stored.model.descriptor["UId"] = uid[:-1] + "2"
        refused(lambda: stored.save(NOW), paths[0], f"the UId changed from {uid} to {uid[:-1]}2")
        assert content(folder) == before
        stored.model.descriptor["UId"] = uid.upper()
        assert stored.save(NOW) == paths and uid.upper().encode() in content(folder)[paths[0]]


def test_schema_uid_is_checked_before_preview_or_save():
    with package(TREE) as folder:
        stored, before = read_schema(folder, "UsrOrder", "Entity"), content(folder)
        del stored.model.descriptor["UId"]
        refused(lambda: stored.diff(NOW), stored.descriptor, "the UId changed from u to ")
        stored.model.descriptor["UId"] = "v"
        refused(lambda: stored.save(NOW), stored.descriptor, "the UId changed from u to v")
        assert content(folder) == before


def test_a_change_writes_its_file_and_stamps_the_descriptor():
    with package(TREE | {f"{RESOURCES}/resource.de-DE.xml": RESOURCE.replace("en-US", "de-DE")}) as folder:
        before, stored = content(folder), read_schema(folder, "UsrOrder", "Entity")
        set_text(stored.model.captions, "Caption", "Orders", ["en-US"])
        dry = stored.diff(NOW)
        assert content(folder) == before and '-\t\t\t<Item Name="Caption" Value="Order" />' in dry and f'+    "ModifiedOnUtc": "\\/Date({STAMP})\\/",' in dry
        assert [Path(path).name for path in stored.save(NOW)] == ["descriptor.json", "resource.en-US.xml"]
        assert content(folder) == before | {
            f"{RESOURCES}/resource.en-US.xml": before[f"{RESOURCES}/resource.en-US.xml"].replace(b'"Order"', b'"Orders"'),
            f"{FOLDER}/descriptor.json": before[f"{FOLDER}/descriptor.json"].replace(b"Date(1)", b"Date(%d)" % STAMP)}
        assert stored.save(datetime(2027, 1, 1, tzinfo=timezone.utc)) == []  # what was written is the source now


def test_a_changed_file_keeps_its_own_bom():
    with package({f"{FOLDER}/descriptor.json": DESCRIPTOR, f"{FOLDER}/metadata.json": "\ufeff" + METADATA}) as folder:  # each the other way round than a new file
        stored = read_schema(folder, "UsrOrder", "Entity")
        stored.model.descriptor["Name"] = stored.model.metadata["MetaData"]["Schema"]["A2"] = "UsrX"
        stored.save(NOW)
        assert [read_text(folder / FOLDER / name).bom for name in ("descriptor.json", "metadata.json")] == [False, True]


def test_the_stamp_keeps_the_form_of_the_file_and_the_rest_of_its_text():
    for old, new in ((r"\/Date(1)\/", rf"\/Date({STAMP})\/"), ("/Date(1)/", f"/Date({STAMP})/"), (r"\/Date(1+0200)\/", rf"\/Date({STAMP})\/"), ("", rf"\/Date({STAMP})\/"), ("never", "never")):
        text = '{ "Descriptor": {"UId":"u", "Name": "UsrOrder",   "ModifiedOnUtc": "%s", "Rate": 0.00} }\n'
        with package(TREE | {f"{FOLDER}/descriptor.json": text % old}) as folder:
            stored = read_schema(folder, "UsrOrder", "Entity")
            stored.model.metadata["MetaData"]["Schema"]["A2"] = "UsrX"
            stored.save(NOW)
            assert content(folder)[f"{FOLDER}/descriptor.json"].decode() == text % new


def test_a_refused_save_writes_nothing():
    twice = METADATA.replace('"A2": "UsrOrder"', '"A2": "UsrA",\r\n      "A2": "UsrOrder"')
    with package(TREE | {f"{FOLDER}/metadata.json": twice}) as folder:
        before, stored = content(folder), read_schema(folder, "UsrOrder", "Entity")
        set_caption(stored.model, "Orders")  # alone a good change
        assert {Path(path).name for path in stored.changes(NOW)} == {"descriptor.json", "resource.en-US.xml"}
        stored.model.metadata["MetaData"]["Schema"]["A3"] = 1
        refused(lambda: stored.save(NOW), "metadata.json", "would lose it", "nothing was written")
        assert content(folder) == before


def test_a_new_culture_is_written_and_a_removed_one_refused():
    with package(TREE) as folder:
        stored = read_schema(folder, "UsrOrder", "Entity")
        set_text(stored.model.captions, "Caption", "Auftrag", ["de-DE"])
        stored.save(NOW)
        assert read_text(folder / RESOURCES / "resource.de-DE.xml") == TextFile(RESOURCE.replace("en-US", "de-DE").replace("Order", "Auftrag"), bom=True)
        del stored.model.captions.cultures["en-US"]
        before = content(folder)
        refused(lambda: stored.save(NOW), "resource.en-US.xml", "deletes nothing")
        assert content(folder) == before


def test_a_file_that_was_not_read_is_not_written_over():
    with package(TREE) as folder:
        stored = read_schema(folder, "UsrOrder", "Entity")
        (folder / RESOURCES / "resource.de-DE.xml").write_text("made meanwhile", encoding="utf-8")
        set_text(stored.model.captions, "Caption", "Auftrag", ["de-DE"])
        refused(lambda: stored.save(NOW), "resource.de-DE.xml", "was not read")


def test_a_file_changed_on_disk_meanwhile_refuses_the_save_and_the_dry_run():
    for name in TREE:  # any file that was read, also one this save would not write
        with package(TREE | {f"{RESOURCES}/resource.de-DE.xml": RESOURCE.replace("en-US", "de-DE")}) as folder:
            stored = read_schema(folder, "UsrOrder", "Entity")
            (folder / name).write_bytes((folder / name).read_bytes() + b" ")
            assert stored.changes(NOW) == {}  # nothing to write, nothing to refuse
            set_text(stored.model.captions, "Caption", "Auftrag", ["de-DE"])
            before = content(folder)
            for act in (stored.save, stored.diff):
                refused(lambda: act(NOW), name, "not on disk as it was read", "nothing was written")
            assert content(folder) == before
            (folder / name).unlink()
            refused(lambda: stored.save(NOW), name, "not on disk as it was read")


def test_a_save_that_cannot_be_prepared_changes_nothing():
    new = {f"{FOLDER}/descriptor.json": DESCRIPTOR, f"{FOLDER}/metadata.json": METADATA, f"{RESOURCES}/resource.en-US.xml": RESOURCE}
    for full in (True, False):
        with package(new) as folder:
            before, stored = content(folder), read_schema(folder, "UsrOrder", "Entity")
            set_caption(stored.model, "Orders", ["en-US", "de-DE"])
            stored.model.metadata["MetaData"]["Schema"]["A2"] = "UsrX"
            locked = folder / RESOURCES / "resource.en-US.xml"
            if not full:
                os.chmod(locked, 0o444)
            real, seen = Path.write_text, []

            def write(self, *args, **more):
                seen.append(self)
                if full and len(seen) == 3:
                    real(self, "ha", encoding="utf-8")
                    raise OSError(28, "No space left on device")
                return real(self, *args, **more)

            with patch.object(Path, "write_text", write):
                refused(lambda: stored.save(NOW), "", error=OSError)
            os.chmod(locked, 0o666)
            assert content(folder) == before and stored.model.descriptor["ModifiedOnUtc"] == "/Date(1)/"
            assert len(stored.save(NOW)) == 4 and stored.changes(NOW) == {}


def test_a_new_schema_that_cannot_be_prepared_leaves_no_folder():
    with package(TREE) as other, package({}) as folder:
        stored = stored_schema(folder, read_schema(other, "UsrOrder", "Entity").model, "Entity")
        with patch.object(Path, "write_text", side_effect=OSError(28, "No space left on device")):
            refused(lambda: stored.save(NOW), "No space", error=OSError)
        assert list(folder.iterdir()) == []
        assert len(stored.save(NOW)) == 3


def test_a_save_that_stops_half_way_says_so_and_can_be_finished():
    for made_new in (False, True):
        for stop in (1, 2):
            with package(TREE) as folder, package({}) as empty:
                stored = read_schema(folder, "UsrOrder", "Entity")
                set_caption(stored.model, "Orders")
                stored.model.metadata["MetaData"]["Schema"]["A2"] = "UsrX"
                if made_new:
                    folder, stored = empty, stored_schema(empty, stored.model, "Entity")
                paths, before, real, done = sorted(stored.changes(NOW), key=lambda path: "descriptor" not in path), content(folder), os.replace, []

                def replace(source, target):
                    if len(done) == stop:
                        raise PermissionError(13, "Permission denied")
                    done.append(target)
                    real(source, target)

                with patch.object(os, "replace", replace):
                    try:
                        stored.save(NOW)
                    except PermissionError as error:
                        said, _, left = str(error).partition("not written")
                        assert all(path in said for path in paths[:stop]) and all(path in left for path in paths[stop:]), error
                    else:
                        raise AssertionError("the failure was swallowed")
                after = content(folder)
                assert set(after) == set(before) | set(paths[:stop]) and all(after[path] == before.get(path) for path in paths[stop:] if path in before)
                later = datetime(2026, 1, 2, tzinfo=timezone.utc)
                stored.save(later)
                again = read_schema(folder, "UsrOrder", "Entity")
                assert again.model == stored.model and again.model.caption == "Orders" and set(content(folder)) == set(before) | set(paths) and stored.changes(NOW) == {}
                assert again.model.descriptor["ModifiedOnUtc"] == f"/Date({int(later.timestamp()) * 1000})/"


def test_the_stamp_goes_to_the_own_field_of_the_descriptor():
    nested = '"DependsOn": [{"Name": "UsrA", "ModifiedOnUtc": "\\/Date(9)\\/"}]'
    for text in ('{"Descriptor": {"UId": "u", "Name": "UsrOrder", %s, "ModifiedOnUtc": "\\/Date(1)\\/"}}' % nested, '{"Descriptor": {"UId": "u", "Name": "UsrOrder", "ModifiedOnUtc": "\\/Date(1)\\/", %s}}' % nested):
        with package(TREE | {f"{FOLDER}/descriptor.json": text}) as folder:
            stored = read_schema(folder, "UsrOrder", "Entity")
            stored.model.metadata["MetaData"]["Schema"]["A2"] = "UsrX"
            stored.save(NOW)
            assert content(folder)[f"{FOLDER}/descriptor.json"].decode() == text.replace("Date(1)", f"Date({STAMP})") and stored.changes(NOW) == {}


def test_a_descriptor_that_stays_the_same_is_not_written():
    for date in ("", '"ModifiedOnUtc": "never", ', f'"ModifiedOnUtc": "\\/Date({STAMP})\\/", ', '"DependsOn": [{"ModifiedOnUtc": "\\/Date(9)\\/"}], '):
        with package(TREE | {f"{FOLDER}/descriptor.json": '{"Descriptor": {%s"UId": "u", "Name": "UsrOrder"}}' % date}) as folder:
            stored = read_schema(folder, "UsrOrder", "Entity")
            stored.model.metadata["MetaData"]["Schema"]["A2"] = "UsrX"
            assert list(stored.changes(NOW)) == [f"{FOLDER}/metadata.json"] == stored.save(NOW)
    with package(TREE | {f"{FOLDER}/descriptor.json": DESCRIPTOR.replace("Date(1)", f"Date({STAMP})")}) as folder:
        stored = read_schema(folder, "UsrOrder", "Entity")
        stored.model.descriptor["ModifiedOnUtc"] = "/Date(1)/"  # the stamp makes it what is on disk
        assert stored.changes(NOW) == {}


def test_a_model_without_a_descriptor_is_saved_without_a_stamp():
    with package({"Files/cs/UsrA.cs": "class UsrA { }\r\n"}) as folder:
        sources = {}
        text = read_part(folder, "Files/cs/UsrA.cs", TEXT, sources)
        stored = Stored(folder, "Files/cs", text, lambda model: {"Files/cs/UsrA.cs": Part(TEXT, model)}, sources)
        assert stored.changes(NOW) == {}
        stored.model += "class UsrB { }\n"
        assert len(stored.save(NOW)) == 1 and content(folder) == {"Files/cs/UsrA.cs": b"class UsrA { }\r\nclass UsrB { }\r\n"}


def test_a_stamp_that_could_not_be_written_is_not_forgotten():
    with package(TREE) as folder:
        before, stored = content(folder), read_schema(folder, "UsrOrder", "Entity")
        stored.model.metadata["MetaData"]["Schema"]["A2"] = "UsrX"  # the descriptor changes by its stamp alone
        real = os.replace

        def replace(source, target):
            if Path(target).name == "descriptor.json":
                raise PermissionError(13, "Permission denied")
            real(source, target)

        with patch.object(os, "replace", replace):
            refused(lambda: stored.save(NOW), "written: nothing", error=PermissionError)
        assert content(folder) == before
        assert {Path(path).name for path in stored.save(NOW)} == {"descriptor.json", "metadata.json"}
        assert f"Date({STAMP})".encode() in content(folder)[f"{FOLDER}/descriptor.json"]


def test_a_leftover_that_cannot_be_removed_hides_nothing():
    with package(TREE) as other, package({}) as folder:
        stored = stored_schema(folder, read_schema(other, "UsrOrder", "Entity").model, "Entity")
        real_write, real_unlink = Path.write_text, Path.unlink

        def write(self, *args, **more):
            if self.name == "resource.en-US.xml.saving":
                raise PermissionError(13, "held by another program")
            return real_write(self, *args, **more)

        def unlink(self, *args, **more):
            if self.name == "metadata.json.saving" and stuck:
                raise PermissionError(13, "cannot be removed")
            if self.name == "resource.en-US.xml.saving":
                raise PermissionError(13, "cannot be removed")
            return real_unlink(self, *args, **more)

        for stuck in (False, True):
            with patch.object(Path, "write_text", write), patch.object(Path, "unlink", unlink):
                refused(lambda: stored.save(NOW), "held by another program", error=PermissionError)
            assert [path.name for path in folder.rglob("*") if path.is_file()] == (["metadata.json.saving"] if stuck else [])
            assert (folder / FOLDER).exists() == stuck  # an empty folder goes, so the save can be tried again


def test_a_file_that_cannot_be_read_again_is_not_called_changed():
    with package(TREE) as folder:
        stored = read_schema(folder, "UsrOrder", "Entity")
        set_caption(stored.model, "Orders")
        with patch.object(Path, "read_bytes", side_effect=PermissionError(13, "held by another program")):
            refused(lambda: stored.save(NOW), "held by another program", error=PermissionError)


# ---------- the formats ----------

def test_json_keeps_its_spelling():
    source = '{\r\n\t"A": 0.00,\r\n\t"D": "\\/Date(5+0200)\\/",\r\n\t"P": "/Date(5)/",\r\n\t"U": "\\u0416"\r\n}\r\n'
    assert rewrite(JSON, source, lambda value: value.update(B=1)) == source.replace('\\u0416"', '\\u0416",\r\n\t"B": 1')


def test_line_ends_and_layout_of_a_changed_json():
    assert rewrite(JSON, '{\r\n  "A": 1,\n  "C": 2\r\n}', lambda value: value.update(B=1)) == '{\r\n  "A": 1,\r\n  "C": 2,\r\n  "B": 1\r\n}'
    assert rewrite(JSON, '{"A": [1, 2]}', lambda value: value.update(B=1)) == '{\n  "A": [\n    1,\n    2\n  ],\n  "B": 1\n}'
    assert rewrite(JSON, '{\r\n  "CH1": "a;\\r\\nb;\\nc;"\r\n}', lambda value: value.update(B=1)) == '{\r\n  "CH1": "a;\\r\\nb;\\nc;",\r\n  "B": 1\r\n}'


def test_a_text_with_mixed_line_ends_is_not_made_even():
    assert rewrite(TEXT, "select 'a\nb';\r\nselect 1;\r\n", lambda value: value.replace("1", "2")) == "select 'a\nb';\r\nselect 2;\r\n"
    assert rewrite(TEXT, "select 1;\r\n", lambda value: value + "select 2;\n") == "select 1;\r\nselect 2;\r\n"
    assert rewrite(TEXT, "select 1;\n", lambda value: value + "select 2;\n") == "select 1;\nselect 2;\n"


def test_a_diff_keeps_its_lines_and_its_last_line_break():
    def add(value):
        value.put("+", "MetaData.Schema.D1", True)

    assert rewrite(DIFF, '= MetaData.Schema.A2 "X\\/Y"\r\n', add) == '= MetaData.Schema.A2 "X\\/Y"\r\n+ MetaData.Schema.D1 true\r\n'
    inside = '+ MetaData.Schema.D2 {\n  "UId": "u",\n~ MetaData.Schema.D2 ["u"]\n  "A2": "X"\n}'  # its order line moves behind the value, as today
    assert rewrite(DIFF, inside, add) == '+ MetaData.Schema.D2 {\n  "UId": "u",\n  "A2": "X"\n}\n~ MetaData.Schema.D2 ["u"]\n+ MetaData.Schema.D1 true'
    refused(lambda: rewrite(DIFF, 'a note\n= MetaData.Schema.A2 "X"', add), "would lose it: a note")
    refused(lambda: rewrite(DIFF, '+ MetaData.Schema.D2 {"UId": "u", "A": 1, "A": 2}', lambda value: value.lines[0][3].update(B=1)), "'A' stands twice")


def test_a_resource_file_is_read_as_xml_and_loses_nothing():
    def put(culture):
        culture.values["UsrA"] = 'a "b"\n'

    item, added = '<Item Name="Caption" Value="Order" />', '\t\t\t<Item Name="UsrA" Value="a &quot;b&quot;&#xA;" />\r\n\t\t</Items>'
    assert rewrite(CAPTIONS, RESOURCE, put) == RESOURCE.replace("\t\t</Items>", added)
    assert rewrite(CAPTIONS, RESOURCE.replace(item, "<Item  Value='Order'\tName=\"Caption\"/>"), put) == RESOURCE.replace("\t\t</Items>", added)  # well formed is enough
    image = RESOURCE.replace('Name="Caption" Value', 'Name="Caption" Type="Image" FileExtension="a&amp;b" Value')
    assert rewrite(CAPTIONS, image, put) == image.replace("\t\t</Items>", added)
    undeclared = RESOURCE.partition("\r\n")[2]
    assert rewrite(CAPTIONS, undeclared, put) == undeclared.replace("\t\t</Items>", added)
    group = RESOURCE.replace("</Resources>", '\t<Group Type="Other">\r\n\t\t<Items />\r\n\t</Group>\r\n</Resources>')
    assert rewrite(CAPTIONS, group, put) == group.replace("\t\t</Items>", added) == rewrite(CAPTIONS, group.replace("Resources Culture", "Resources\nCulture"), put)
    for lost, words in ((item + "<!-- keep in step -->", "keep in step"), (item + item, "Caption"), (item + '<Item Name="UsrB" />', "UsrB"), (item + "words", "words"),
                        (item.replace(" />", "><b /></Item>"), "<b />")):
        refused(lambda: rewrite(CAPTIONS, RESOURCE.replace(item, lost), put), "x: ", words)
    refused(lambda: rewrite(CAPTIONS, "<!-- first -->" + undeclared, put), "would lose it")


def test_every_well_formed_resource_file_is_saved_or_refused_by_name():
    def put(culture):
        culture.values["UsrA"] = "a"

    whole = RESOURCE.replace("\t\t\t<Item Name=\"Caption\" Value=\"Order\" />\r\n", '\t\t\t<Item Name="UsrA" Value="a" />\r\n')
    head = RESOURCE.partition("\t<Group")[0]
    for empty in ('\t<Group Type="String" />\r\n</Resources>', "\t<Group Type='String'><Items/></Group >\r\n</Resources>", "</Resources>"):
        assert rewrite(CAPTIONS, head + empty, put) == whole, empty
    assert rewrite(CAPTIONS, head.replace('en-US">\r\n', 'en-US" />'), put) == whole
    for tail in ("<!-- tail -->", "\r\n<!-- </Resources> -->\r\n", "<?tail x?>"):
        refused(lambda: rewrite(CAPTIONS, RESOURCE + tail, put), "UsrX/x: ", "would lose")
        with package({"x": RESOURCE + tail}) as folder:
            assert read_part(folder, "x", CAPTIONS, {}).values == {"Caption": "Order"}  # it can be read all the same


def test_whatever_content_raises_refuses_the_save():
    def fail(text):
        raise RuntimeError("no idea")

    refused(lambda: rewrite(Format(TEXT.parse, TEXT.render, fail), "a", lambda value: "b"), "UsrX/x: ", "no idea", "nothing was written")


# ---------- files that cannot be read whole ----------

def test_a_broken_file_is_named_and_makes_no_model():
    for name, text, words in (("descriptor.json", "{", "Expecting"), ("descriptor.json", '{"Other": {}}', "expected one object 'Descriptor'"),
                              ("descriptor.json", '{"Descriptor": {}, "More": 1}', "expected one object 'Descriptor'"), ("metadata.json", '{"MetaData": ', "Expecting value"),
                              ("metadata.json", '= MetaData.Schema.D2 {"UId": ', "Expecting value"), ("metadata.json", "words", "neither JSON nor the lines of a diff"),
                              ("properties.json", "[]", "expected one object 'Properties'"), ("metadata.json", b"\x98\xff", "UnicodeDecodeError")):
        with package(TREE | {f"{FOLDER}/{name}": text}) as folder:
            refused(lambda: read_schema(folder, "UsrOrder", "Entity"), name, words, error=UnreadableFile)
    with package(TREE | {f"{RESOURCES}/resource.en-US.xml": "<Resources>"}) as folder:
        refused(lambda: read_schema(folder, "UsrOrder", "Entity"), "resource.en-US.xml", "not XML", error=UnreadableFile)
        refused(lambda: read_schema(folder, "UsrGone", "Entity"), "no schema UsrGone", error=FileNotFoundError)


def test_a_descriptor_that_does_not_say_whose_it_is_makes_no_model():
    for said, words in (("{}", "no UId"), ('{"UId": "u"}', "no Name"), ('{"UId": null, "Name": "UsrOrder"}', "no UId"), ('{"UId": "u", "Name": ""}', "no Name")):
        with package(TREE | {f"{FOLDER}/descriptor.json": f'{{"Descriptor": {said}}}', "descriptor.json": f'{{"Descriptor": {said}}}',
                             "SqlScripts/UsrFix/descriptor.json": f'{{"SqlScript": {said}}}'}) as folder:
            for read in (lambda: read_schema(folder, "UsrOrder", "Entity"), lambda: read_descriptor(folder, "UsrOrder"), lambda: read_package(folder),
                         lambda: read_script(folder, "UsrFix"), lambda: script_uids(folder.parent, "UsrFix")):
                refused(read, "descriptor.json", words, error=UnreadableFile)


def test_a_utf_16_text_is_refused():
    for encoding in ("utf-16-le", "utf-16-be"):
        with package({"x.sql": "\ufeffselect 1;".encode(encoding)}) as folder:
            refused(lambda: read_text(folder / "x.sql"), "x.sql", "UTF-16", error=UnreadableFile)


def test_a_time_without_a_zone_is_refused():
    with package(TREE) as folder:
        stored = read_schema(folder, "UsrOrder", "Entity")
        set_caption(stored.model, "Orders")
        refused(lambda: stored.save(datetime(2026, 1, 1)), "zone", error=ValueError)
        assert stored.sources[stored.descriptor].text == DESCRIPTOR and content(folder)[stored.descriptor] == TREE[stored.descriptor].encode()


def test_the_encoding_is_part_of_the_answer():
    word = "\u041f\u0440\u0438\u0432\u0435\u0442"
    with package({"a.cs": word.encode("cp1251"), "b.cs": "\ufeffx"}) as folder:
        assert read_text(folder / "a.cs") == TextFile(word, bom=False, encoding="cp1251") and read_text(folder / "b.cs") == TextFile("x", bom=True, encoding="utf-8")


def test_the_settings_of_a_project():
    with package({"a/project.json": '\ufeff{"culture": "de-DE"}', "b/project.json": "{", "c/project.json": "[]"}) as folder:
        assert read_project(folder / "a") == {"culture": "de-DE"} and read_project(folder) == {}
        for name in "bc":
            refused(lambda: read_project(folder / name), "project.json", error=UnreadableFile)


def test_all_script_uids_across_packages():
    relative = "SqlScripts/UsrFix/descriptor.json"
    with package({}) as root:
        first, last = root / "UsrOrder", root / "UsrShipment"
        for folder, uid in ((first, "b"), (last, "a")):
            scripts(folder).new(new_script("UsrFix", uid, "select 1")).save(NOW)
        assert script_uids(root, "UsrFix") == ["a", "b"]
        first = first.rename(root / "UsrStatus")
        assert script_uids(root, "UsrFix") == ["a", "b"]
        for folder in (first, last):
            path = folder / relative
            original = path.read_bytes()
            path.write_bytes(b"{")
            refused(lambda: script_uids(root, "UsrFix"), str(path), error=UnreadableFile)
            path.write_bytes(original)
        path = first / relative
        path.write_bytes(b'{"SqlScript":{"Name":"UsrFix","UId":"a"}}')
        assert script_uids(root, "UsrFix") == ["a"]
        path.write_bytes(b'{"SqlScript":{"Name":"UsrFix","UId":"b","ExtendParent":true,"Parent":{"UId":"A"}}}')
        assert script_uids(root, "UsrFix") == ["a"]


def test_a_save_cut_off_between_replacements():
    crash = """
import os, sys
from datetime import datetime, timezone
from pathlib import Path
from crt_ep.domain.sqlscript.model import set_install_type
from crt_ep.infrastructure.files.sqlscript.reader import read_script

replace = os.replace
def stop(source, target):
    replace(source, target)
    os._exit(17)

stored = read_script(Path(sys.argv[1]), "UsrFix")
set_install_type(stored.model, "before-package")
stored.model.body = "select 2"
os.replace = stop
stored.save(datetime.now(timezone.utc))
"""
    with package({}) as root:
        scripts(root).new(new_script("UsrFix", "a", "select 1")).save(NOW)
        assert subprocess.run([sys.executable, "-c", crash, str(root)]).returncode == 17
        stored = read_script(root, "UsrFix")
        body = "SqlScripts/UsrFix/UsrFix.sql"
        before = content(root)
        assert stored.model.install_type == "before-package" and stored.model.body == "select 1"
        assert before[body + ".saving"] == b"select 2"
        words = (body + ".saving", "save was cut off", "holds what was not written yet", "or delete it")
        refused(lambda: stored.changes(NOW), *words)
        stored.model.body = "select 3"
        refused(lambda: stored.diff(NOW), *words)
        refused(lambda: stored.save(NOW), *words)
        assert content(root) == before
        (root / (body + ".saving")).unlink()
        stored.save(NOW)
        assert (root / body).read_bytes() == b"select 3"


def test_a_new_file_of_a_save_cut_off_is_found_too():
    for pending in (f"{RESOURCES}/resource.uk-UA.xml.saving", f"{FOLDER}/properties.json.saving"):
        with package(TREE | {pending: "new"}) as folder:
            stored = read_schema(folder, "UsrOrder", "Entity")
            set_caption(stored.model, "Orders", ["en-US"])
            before = content(folder)
            refused(lambda: stored.save(NOW), "save was cut off", pending)
            assert content(folder) == before


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
