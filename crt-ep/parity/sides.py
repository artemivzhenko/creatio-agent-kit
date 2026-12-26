"""The two trees behind one set of questions, for `case_kernel.py`: their classes differ, their answers must not.

Where `crt_ep` differs on purpose, `Current` gives the value expected instead, made from its own exact result, and `named` counts it.
A side imports its tree in `__init__`, because each runs in a process that has only its own.
"""

import json
import re
import uuid
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from unittest.mock import patch

STAMP = r"\/Date(7000)\/"
NOW = datetime.fromtimestamp(7, timezone.utc)


def new_ids():
    """The same identifiers on both sides, from 1 again for each input."""
    ids = count(1)
    return lambda: str(uuid.UUID(int=next(ids)))


def root_of(text: str) -> str:
    return next(iter(json.loads(text)))


class Current:
    """The current tree."""

    def __init__(self):
        from creatio_schemas import diff, expressions, files, filters, resources, schema, sqlscript, toon
        from creatio_schemas.csharp import CSharpSource
        from creatio_schemas.data.binding import JsonFile
        from creatio_schemas.text import mask
        self.diff, self.expressions, self.files, self.filters, self.resources, self.schema, self.sqlscript, self.toon = (
            diff, expressions, files, filters, resources, schema, sqlscript, toon)
        self.source, self.json_file, self.mask, self.read_toon = CSharpSource, JsonFile, mask, toon.read_file
        schema.wcf_now = lambda: STAMP
        self.named = Counter()  # {a difference on purpose: how many inputs}

    def text(self, path):
        return self.files.read_text(path)[0]

    def encoding(self, path):
        text, bom = self.files.read_text(path)
        return [text, bom, "cp1251" if path.resolve() in self.files.LEGACY_ENCODED else "utf-8"]

    def build(self, *args):
        ids = new_ids()
        with patch.object(uuid, "uuid4", ids):
            return self.filters.build(*args)

    def rendered(self, diff):
        self.named["LF between the lines of a diff"] += 1
        return diff.render().replace("\r\n", "\n")

    def parse_diff(self, text):
        self.named["LF in the values of a diff"] += 1
        return [(op, path, value.replace("\r\n", "\n")) for op, path, value in self.diff.parse_diff(text)]

    def apply(self, diff, parent):
        return [diff.apply(parent), diff.unresolved]

    def outline(self, package, path):
        source = self.source(package, path)
        members = source.members()
        return [source.describe(), members, source.usings, source.namespaces, source.regions, source.operations()], {
            member["name"]: source.member(member["name"]) for member in members}, len(members)

    # ---------- files ----------

    def unchanged(self, path: Path, kind: str) -> str:
        if kind == "captions":
            text, bom = self.resources.Resources(path.parent).files()[path]
        elif kind == "SQL body":
            text, bom = self.sqlscript.SqlScript(path.parents[2], path.parent.name).files()[path]
        elif kind == "descriptor":
            text, bom = self.schema.Descriptor(path, root=root_of(self.text(path))).text, self.files.read_text(path)[1]
        else:
            text, bom = self.files.read_text(path)
        return ("\ufeff" if bom else "") + text

    def changed(self, path: Path, kind: str) -> dict[str, str]:
        """{what was changed: the text the tree writes}."""
        return getattr(self, "_" + kind.replace(" ", "_"))(path, self.text(path))

    def _with_end(self, source: str, text: str) -> str:
        """On purpose: the last line break of a changed file stays. Today it goes."""
        kept = source[len(source.rstrip()):]
        if kept:
            assert not text.endswith("\n")
            self.named["the last line break stays"] += 1
        return text + kept

    def _descriptor(self, path, source):
        root = root_of(source)

        def after(change):
            descriptor = self.schema.Descriptor(path, root=root)
            change(descriptor)
            descriptor.touch()
            return descriptor.text

        text = self._with_end(source, after(lambda descriptor: descriptor.set("UsrX", 1)))
        if '"/Date(' in source:  # on purpose: a date without the escaped slash stays so
            self.named["a date without the escaped slash stays so"] += 1
            text = text.replace(STAMP, STAMP.replace("\\", ""))
        found = {"a key set": text, "only stamped": after(lambda descriptor: None)}
        if "Caption" in json.loads(source)[root]:
            found["a caption set"] = after(lambda descriptor: descriptor.set_caption('Orders "x"'))
        return found

    def _whole_metadata(self, path, source):
        tree = json.loads(source)
        tree["MetaData"]["Schema"]["UsrX"] = "1"
        return {"a key set": self._with_end(source, self.files.dump_json(tree, self.files.newline_of(source)))}

    def _properties(self, path, source):
        tree = json.loads(source)
        tree["Properties"]["UsrX"] = "1"
        return {"a key set": self._with_end(source, self.files.dump_json(tree, self.files.newline_of(source)))}

    def _data(self, path, source):
        file = self.json_file(path)
        file.obj["UsrX"] = 1
        return {"a key set": file.render()}

    def _metadata_diff(self, path, source):
        added, edited = (self.diff.SchemaDiff(source, self.files.newline_of(source)) for _ in range(2))
        added.put("+", "MetaData.Schema.UsrX", 1)
        found = {"a line added": self._with_end(source, added.render())}
        items = [line[3] for line in edited.lines if isinstance(line[3], dict)]
        if items:
            items[0]["UsrX"] = 1
            found["an item edited"] = self._with_end(source, edited.render())
        return found

    def _captions(self, path, source):
        culture = path.name[len("resource."):-len(".xml")]

        def after(change):
            resources = self.resources.Resources(path.parent)
            change(resources, next(iter(resources.cultures[culture]), None))
            return resources.render(culture)

        found = {"a key added": after(lambda resources, first: resources.set("UsrX.Caption", 'a "b"\t', [culture]))}
        if self.resources.Resources(path.parent).cultures[culture]:
            found["a value set"] = after(lambda resources, first: resources.set(first, "Orders", [culture]))
            found["a key removed"] = after(lambda resources, first: resources.remove(lambda key: key == first))
        return found

    def _SQL_body(self, path, source):
        script = self.sqlscript.SqlScript(path.parents[2], path.parent.name)
        script.set_body(script.body + "\nselect 1;")
        return {"a line added": script.body}

    # ---------- whole items ----------

    def saves(self, package):
        """(what was done, the dry run) after each save."""
        class Sample(self.schema.Schema):
            RESOURCE_SUFFIX = "Entity"

            def load_metadata(self, text):
                self.text = text

            def render_metadata(self):
                return self.text

        item = Sample(package, "UsrOrder")
        shown = item.diff()
        item.save()
        yield "saved without a change", shown
        item.text = '{\r\n  "UsrOrder": true\r\n}\r\n'
        item.resources.set("UsrA.Caption", "A\tB")
        item.resources.rename_prefix("UsrA", "UsrB")
        item.descriptor.touch()  # on purpose: the dry run shows the stamp as well
        self.named["the stamp in the dry run"] += 1
        shown = item.diff()
        item.save()
        yield "saved with a change", shown

    def scripts(self, package):
        return {script.name: script.describe() for script in self.sqlscript.SqlScript.all(package)}

    def create_script(self, package, *given):
        with patch.object(uuid, "uuid4", new_ids()):
            script = self.sqlscript.SqlScript.create(package, *given)
        script.add_dependency("UsrA", str(uuid.UUID(int=5)))
        script.save()
        return script.describe()


class New:
    """`crt_ep`, by the functions its users call."""

    def __init__(self):
        from crt_ep.domain import expressions
        from crt_ep.domain.csharp import outline
        from crt_ep.domain.expressions import filters
        from crt_ep.domain.schema import captions, diff
        from crt_ep.domain.sqlscript import model, rules
        from crt_ep.infrastructure.files import csharp, files, formats, schema, store, toon as toon_file
        from crt_ep.infrastructure.files.sqlscript import reader
        from crt_ep.interfaces.text import csharp as csharp_text
        from crt_ep.interfaces.text import sqlscript as script_text
        from crt_ep.shared import toon
        from crt_ep.shared.text import mask
        self.captions, self.diff, self.expressions, self.filters, self.model, self.rules, self.toon, self.mask = (
            captions, diff, expressions, filters, model, rules, toon, mask)
        self.csharp, self.files, self.formats, self.reader, self.schema, self.store = csharp, files, formats, reader, schema, store
        self.csharp_text, self.script_text, self.source, self.read_toon = csharp_text, script_text, outline, toon_file.read_file

    def text(self, path):
        return self.files.read_text(path).text

    def encoding(self, path):
        file = self.files.read_text(path)
        return [file.text, file.bom, file.encoding]

    def build(self, *args):
        return self.filters.build(*args, new_id=new_ids())

    def rendered(self, diff):
        return diff.render()

    def parse_diff(self, text):
        return self.diff.parse_diff(text)

    def apply(self, diff, parent):
        return list(diff.apply(parent))

    def outline(self, package, path):
        source = self.csharp.read_outline(path)
        members = self.source.members(source)
        return [self.csharp_text.describe(path.relative_to(package).as_posix(), source), [asdict(member) for member in members], source.usings,
                source.namespaces, source.regions, self.source.operations(source)], {
            member.name: self.source.member(source, member.name) for member in members}, len(members)

    # ---------- files ----------

    def _saved(self, path: Path, format, change=lambda value: None) -> str:
        """The text a save gives the file after `change(value)`. The model is this one file."""
        sources: dict = {}
        value = self.store.read_part(path.parent, path.name, format, sources)
        change(value)
        parts = {path.name: self.store.Part(format, value)}
        found = self.store.changes(self.store.Stored(path.parent, "", None, lambda _: parts, sources), NOW)
        return (found[path.name].after if path.name in found else sources[path.name]).text

    def unchanged(self, path: Path, kind: str) -> str:
        format = {"metadata diff": self.formats.DIFF, "captions": self.formats.CAPTIONS, "SQL body": self.formats.TEXT}.get(kind, self.formats.JSON)
        return ("\ufeff" if self.files.read_text(path).bom else "") + self._saved(path, format)

    def changed(self, path: Path, kind: str) -> dict[str, str]:
        return getattr(self, "_" + kind.replace(" ", "_"))(path)

    def _descriptor(self, path):
        root, JSON, part = root_of(self.text(path)), self.formats.JSON, self.store.Part
        sources: dict = {}
        parts = {path.name: part(JSON, self.store.read_part(path.parent, path.name, JSON, sources)), "a new file": part(self.formats.TEXT, "x")}
        changes = self.store.changes(self.store.Stored(path.parent, "", None, lambda _: parts, sources), NOW)
        stamped = changes[path.name].after if path.name in changes else sources[path.name]  # one without a date stays as it is
        found = {"a key set": self._saved(path, JSON, lambda tree: tree[root].update(UsrX=1)), "only stamped": stamped.text}
        if "Caption" in parts[path.name].value[root]:
            found["a caption set"] = self._saved(path, JSON, lambda tree: tree[root].update(Caption='Orders "x"'))
        return found

    def _whole_metadata(self, path):
        return {"a key set": self._saved(path, self.formats.JSON, lambda tree: tree["MetaData"]["Schema"].update(UsrX="1"))}

    def _properties(self, path):
        return {"a key set": self._saved(path, self.formats.JSON, lambda tree: tree["Properties"].update(UsrX="1"))}

    def _data(self, path):
        return {"a key set": self._saved(path, self.formats.JSON, lambda tree: tree.update(UsrX=1))}

    def _metadata_diff(self, path):
        def items(diff):
            return [line[3] for line in diff.lines if isinstance(line[3], dict)]

        found = {"a line added": self._saved(path, self.formats.DIFF, lambda diff: diff.put("+", "MetaData.Schema.UsrX", 1))}
        if items(self.diff.SchemaDiff(self.text(path))):
            found["an item edited"] = self._saved(path, self.formats.DIFF, lambda diff: items(diff)[0].update(UsrX=1))
        return found

    def _captions(self, path):
        captions, format = self.captions, self.formats.CAPTIONS

        def after(change):
            return self._saved(path, format, lambda culture: change(captions.Captions({culture.name: culture}), next(iter(culture.values), None)))

        found = {"a key added": after(lambda all, first: captions.set_text(all, "UsrX.Caption", 'a "b"\t'))}
        if format.parse(self.text(path)).values:
            found["a value set"] = after(lambda all, first: captions.set_text(all, first, "Orders"))
            found["a key removed"] = after(lambda all, first: captions.remove(all, lambda key: key == first))
        return found

    def _SQL_body(self, path):
        stored = self.reader.read_script(path.parents[2], path.parent.name)
        self.model.set_body(stored.model, stored.model.body + "\nselect 1;")
        return {"a line added": self.store.changes(stored, NOW)[path.relative_to(path.parents[2]).as_posix()].after.text}

    # ---------- whole items ----------

    def saves(self, package):
        stored = self.schema.read_schema(package, "UsrOrder", "Entity")
        shown = self.store.diff(stored, NOW)
        self.store.save(stored, NOW)
        yield "saved without a change", shown
        stored.model.metadata["UsrOrder"] = True
        self.captions.set_text(stored.model.captions, "UsrA.Caption", "A\tB")
        self.captions.rename_prefix(stored.model.captions, "UsrA", "UsrB")
        shown = self.store.diff(stored, NOW)
        self.store.save(stored, NOW)
        yield "saved with a change", shown

    def _described(self, stored):
        return self.script_text.describe(stored.model, self.rules.check(stored.model))

    def scripts(self, package):
        return {stored.model.name: self._described(stored) for stored in self.reader.read_scripts(package)}

    def create_script(self, package, name, *given):
        stored = self.reader.stored_script(package, self.model.new_script(name, new_ids()(), *given))
        self.store.save(stored, NOW)
        self.model.add_dependency(stored.model, "UsrA", str(uuid.UUID(int=5)))
        self.store.save(stored, NOW)
        return self._described(stored)

    def is_untouched(self, package: Path, name: str) -> bool:
        """A schema read whole with the one reader of the base: nothing to write."""
        stored = self.schema.read_schema(package, name, self.schema.resource_folders(package).get(name, "None"))
        return bool(stored.model.uid) and self.store.changes(stored, NOW) == {}


def kind_of(path: Path, text: str) -> str | None:
    """What a file of a package is, or None for one the ground does not read."""
    if path.name == "metadata.json":
        return "whole metadata" if text.startswith("{") else "metadata diff"
    if path.name in ("descriptor.json", "properties.json"):
        return path.stem
    if re.fullmatch(r"data(\.[\w-]+)?\.json", path.name):
        return "data"
    if path.suffix == ".xml":
        return "captions" if path.name.startswith("resource.") else None
    return "SQL body" if path.suffix == ".sql" and path.parent.parent.name == "SqlScripts" else None
