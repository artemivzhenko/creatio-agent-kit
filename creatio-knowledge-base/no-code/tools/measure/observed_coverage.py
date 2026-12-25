"""How much of a module the kit's generators regenerate byte for byte from what its readers read today (S71-T03).

    python observed_coverage.py <packages folder> --module <Object> [<Object> ...]

The module: the named objects (every copy in the folder) and, transitively, every item whose typed edges point at a member
(the describe index's `deps` graph, read backwards: pages, processes, rules, DCM, bindings, SQL, source code); an object
reached that way belongs to another module and is neither taken nor followed - name a lookup to take it in. Each member of a
kind with a generator (certify.py's table less page-classic) is read with its toolkit's class, its files are removed from a
scratch copy of the folder, the generator writes it again from what was read, and the files are compared byte for byte with
the originals. Identity is carried, content is not: a UId, a ModifiedOnUtc date or an events-process hash the generator drew
at random takes the value at the same position of the original file; authored text (a SQL body, C# source) is carried
whole. Prints one line per member, the table per kind, the ten files that differ most, and the share of the module's files
matched byte for byte.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from creatio_schemas.compare import _how, files_of  # noqa: E402
from creatio_schemas.describe.core import open_item  # noqa: E402
from creatio_schemas.describe.index import Indexed  # noqa: E402
from creatio_schemas.files import ALL_DATA_VALUE_TYPES, DATA_VALUE_TYPES, read_text, write_text  # noqa: E402
from creatio_schemas.workspace import Workspace  # noqa: E402

# the describe index's kind -> certify.py's generator kind (page-classic has a generator there, not in this measurement)
GENERATOR = {"object": "object", "page": "page-freedom", "process": "process", "rules": "rule", "user-task": "usertask",
             "dcm": "dcm", "data": "data", "sql": "sql", "source": "source"}
LABEL = {"classic": "page-classic", "user-task": "usertask"}  # certify.py's name where it has one
IDENTITY = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|Date\(\d+\)|(?<=Entity_)[0-9a-f]{7}(?=EventsProcess)")


def module(ws: Indexed, objects: list[str]) -> list[tuple[str, str, str]]:
    """(package folder, index kind, name) of the named objects and everything that depends on them, objects excepted."""
    wanted = {o.lower() for o in objects}
    found = [(p, k, n) for p, k, n in ws.rows("select package, kind, name from nodes where {pkgs}") if k == "object" and n.lower() in wanted]
    missing = [o for o in objects if o.lower() not in {n.lower() for _, _, n in found}]
    if missing:
        raise KeyError(f"no object named {', '.join(missing)} in {', '.join(p.name for p in ws.pkgs)}")
    members, queue = list(found), sorted({n for _, _, n in found})
    seen = set(members)
    while queue:
        name = queue.pop(0)
        for p, kind, node, _ in ws.dependents(name.removeprefix("Data/")):
            if kind == "object" or (p, kind, node) in seen:
                continue
            seen.add((p, kind, node))
            members.append((p, kind, node))
            queue.append(node)
    return members


def item_path(kind: str, name: str) -> str:
    """The item as compare.files_of names it."""
    return f"SqlScripts/{name}" if kind == "sql" else name  # a data node is already `Data/<Name>`


def guessed_kind(pkg: Path, name: str, kind: str) -> str:
    if kind not in ("?", ""):
        return kind
    if name.startswith("Data/"):
        return "data"
    return "sql" if (pkg / "SqlScripts" / name).is_dir() else "schema"


# -- read (the toolkit's class) and write again (the generator) ---------------------------------------------------- #

def read(pkg: Path, kind: str, name: str):
    """The toolkit's object for a member; a binding and a script by their own class (a schema may share the name)."""
    if kind == "data":
        from creatio_schemas.data.binding import DataBinding
        return DataBinding(pkg, name.removeprefix("Data/"))
    if kind == "sql":
        from creatio_schemas.sqlscript import SqlScript
        return SqlScript(pkg, name)
    return open_item(pkg, name)


def _cultures(item) -> list[str]:
    return sorted(item.resources.cultures) or ["en-US"]


def _caption(item) -> str:
    return item.descriptor.data.get("Caption") or item.name


def regen_object(src, pkg: Path) -> None:
    from creatio_schemas.entity import COLUMN_FLAGS, EntitySchema
    if src.replacing:
        EntitySchema.create_replacing(pkg, src.name, version=src.version).save()
        ent = EntitySchema(pkg, src.name)
    else:
        ent = EntitySchema.create(pkg, src.name, _caption(src), src.parent_name or "BaseEntity", src.version, _cultures(src))
    for col in src.own_columns():
        flags = {f.replace("-", "_"): (col.get(key) == on) if on is not None else col.get(key) is not False
                 for f, (key, on, _) in COLUMN_FLAGS.items()}
        ref = src.ref_name(col.get("S4")) if col.get("S4") else None
        ent.add_column(col["A2"], ALL_DATA_VALUE_TYPES[col["S2"]], src.resources.get(f"Columns.{col['A2']}.Caption", "en-US") or "",
                       ref, **flags)
    display = src.delta.value("MetaData.Schema.D4") if src.delta else None
    if display:
        ent.set_display_column(next(c["A2"] for c in src.columns() if c["UId"] == display))
    ent.save()


def regen_process(src, pkg: Path) -> None:
    from creatio_schemas.process.catalog import DIRECTION
    from creatio_schemas.process.schema import ProcessSchema
    proc = ProcessSchema.create(pkg, src.name, _caption(src), _cultures(src), version=src.schema.get("B8"))
    for p in src.params:
        proc.add_param(p["A2"], DATA_VALUE_TYPES[p["L1"]], DIRECTION.get(p.get("L12", 0), "In"),
                       src.resources.get(f"Parameters.{p['A2']}.Caption", "en-US") or "", None, p.get("L16"))
    proc.save()


def regen_usertask(src, pkg: Path) -> None:
    from creatio_schemas.process.catalog import DIRECTION
    from creatio_schemas.usertask.schema import UserTaskSchema
    params = [(p["A2"], DATA_VALUE_TYPES[p["L1"]], DIRECTION.get(p.get("L12", 0), "In"),
               src.resources.get(f"Parameters.{p['A2']}.Caption", "en-US") or "", bool(p.get("L5")), p.get("L16") or p.get("L9"))
              for p in src.params]
    task = UserTaskSchema.create(pkg, src.name, _caption(src), params, _cultures(src), src.interactive, src.schema.get("B8"))
    task.set_source(src.source)  # authored text
    task.save()


def regen_sql(src, pkg: Path) -> None:
    from creatio_schemas.sqlscript import SqlScript
    script = SqlScript.create(pkg, src.name, src.body, src.engine, src.install_type,
                              bool(src.descriptor.data.get("BackwardCompatibilityConfirmed")))
    for d in src.depends_on:
        script.add_dependency(d.get("Name"), d.get("UId"))
    script.save()


def regen_source(src, pkg: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scaffold"))
    from scaffold import create_source
    from creatio_schemas.resources import Resources
    meta = json.loads(read_text(src.package / "Schemas" / src.name / "metadata.json")[0])["MetaData"]["Schema"]
    cultures = sorted(Resources(src.package / "Resources" / f"{src.name}.SourceCode").cultures) or None
    files = create_source(pkg, src.name, (src.descriptor or {}).get("Caption") or src.name, cultures=cultures, version=meta.get("B8") or "8.2.3.1351")
    body = next(f for f in files if f.name == f"{src.name}.cs")
    write_text(body, *read_text(src.path))  # authored text


def regen_page(src, pkg: Path) -> None:
    from creatio_schemas.page.schema import PageSchema
    template = "list" if src.name.endswith("ListPage") else "mini" if src.name.endswith("MiniPage") else "form"
    page = PageSchema.create(pkg, src.name, src.entity or "", template, _caption(src), _cultures(src))
    for op in src.elements():  # the bound fields of the primary object; every other element is not regenerated
        v, column = op.get("values") or {}, op["name"]
        if op.get("operation") == "insert" and v.get("control") == f"${column}" and src._attr_path(column) == f"{src.primary}.{column}":
            at = v.get("layoutConfig") or {}
            page.add_field(column, op.get("parentName"), at.get("row"), at.get("column", 1), at.get("colSpan", 1))
    page.save()


def regen_rule(src, pkg: Path) -> None:
    from creatio_schemas.rules.schema import RuleSchema
    parent = (src.descriptor.data.get("Parent") or {}).get("UId") if src.replacing else None
    RuleSchema.create(pkg, src.target, parent, version=src.version)


def regen_dcm(src, pkg: Path) -> None:
    from creatio_schemas.dcm.schema import DcmSchema
    stages = [(src.stage_caption(s) or s["A2"], s.get("StageRecordId")) for s in src.stages]
    DcmSchema.create(pkg, src.name, _caption(src), src.entity, src.stage_column, stages, _cultures(src), src.schema.get("B8"))


def regen_data(src, pkg: Path) -> None:
    from creatio_schemas.data.binding import DataBinding
    DataBinding.create(pkg, src.name, src.schema_name, src.key_columns, src.rows(), src.cultures or None, list(src.columns),
                       force_update=any(c["force_update"] for c in src.columns.values()))


WRITERS = {"object": regen_object, "process": regen_process, "usertask": regen_usertask, "sql": regen_sql, "source": regen_source,
           "page-freedom": regen_page, "rule": regen_rule, "dcm": regen_dcm, "data": regen_data}


# -- compare ------------------------------------------------------------------------------------------------------------ #

def carry_identity(orig: dict[str, bytes], new: dict[str, bytes]) -> dict[str, bytes]:
    """The regenerated files with every identity the generator drew (absent from the original) replaced by the original's
    identity at the same place of the same file (absent from the regenerated files). The place: a line equal to the original's
    once the identities are masked, the lines paired by difflib - a line the generator adds or drops shifts nothing."""
    ours = {t for b in new.values() for t in IDENTITY.findall(b.decode("utf-8", "replace"))}
    theirs = {t for b in orig.values() for t in IDENTITY.findall(b.decode("utf-8", "replace"))}
    mapping: dict[str, str] = {}
    for path in sorted(set(orig) & set(new)):
        la, lb = new[path].decode("utf-8", "replace").splitlines(), orig[path].decode("utf-8", "replace").splitlines()
        matcher = difflib.SequenceMatcher(None, [IDENTITY.sub("#", x) for x in la], [IDENTITY.sub("#", x) for x in lb], autojunk=False)
        for i, j, size in matcher.get_matching_blocks():
            for k in range(size):
                for a, b in zip(IDENTITY.findall(la[i + k]), IDENTITY.findall(lb[j + k])):
                    if a not in theirs and b not in ours and a not in mapping:
                        mapping[a] = b
    if not mapping:
        return new
    swap = re.compile("|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)))
    return {p: swap.sub(lambda m: mapping[m.group(0)], b.decode("utf-8")).encode("utf-8") if _utf8(b) else b for p, b in new.items()}


def _utf8(b: bytes) -> bool:
    try:
        b.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _lines_off(a: bytes, b: bytes) -> int:
    la, lb = a.splitlines(), b.splitlines()
    return sum(x != y for x, y in zip(la, lb)) + abs(len(la) - len(lb))


def compare(orig: dict[str, bytes], new: dict[str, bytes]) -> list[tuple[str, str, int]]:
    """(file, how, lines off) of every file that is not the same bytes."""
    out = []
    for path in sorted(set(orig) | set(new), key=str.lower):
        if path not in new:
            out.append((path, "not written by the generator", len(orig[path].splitlines())))
        elif path not in orig:
            out.append((path, "written by the generator only", len(new[path].splitlines())))
        elif orig[path] != new[path]:
            out.append((path, _how(orig[path], new[path]), _lines_off(orig[path], new[path])))
    return out


def measure(folder: Path, objects: list[str]) -> str:
    folder = folder.resolve()
    ws = Indexed(folder)
    members = module(ws, objects)
    rows, diffs, total_files, matched_files = [], [], 0, 0
    with tempfile.TemporaryDirectory(prefix="coverage-", ignore_cleanup_errors=True) as tmp:
        scratch = Path(tmp) / folder.name
        shutil.copytree(folder, scratch, ignore=shutil.ignore_patterns(".creatio-index", "__pycache__"))
        for p, kind, name in members:
            pkg = ws.dir[p]
            copy = scratch / pkg.relative_to(folder)
            kind = guessed_kind(pkg, name, kind)
            item = item_path(kind, name)
            orig = files_of(pkg, item) or ({name: (pkg / name).read_bytes()} if (pkg / name).is_file() else {})  # a Files/cs file
            total_files += len(orig)
            gen = GENERATOR.get(kind)
            src = None
            if gen:
                try:
                    src = read(pkg, kind, name)
                except Exception:  # the reader cannot open it: no generator can be given what it says
                    src = None
            if src is None:
                label = gen or LABEL.get(kind, kind)
                rows.append((label, f"{pkg.name}/{name}", f"no generator for {label}", len(orig), 0))
                continue
            for rel in orig:  # the generator writes into the place the original leaves empty
                (copy / rel).unlink()
            _prune(copy, item)
            Workspace.forget()
            try:
                WRITERS[gen](src, copy)
                new = carry_identity(orig, files_of(copy, item))
                found = compare(orig, new)
            except Exception as exc:  # a generator that refuses what was read: every file of the item differs
                why = (str(exc).splitlines() or [""])[0].replace(str(scratch), "<scratch>")  # the temp path says nothing and names the machine
                found = [(rel, f"not regenerated: {type(exc).__name__}: {why}", len(b.splitlines()))
                         for rel, b in orig.items()]
            finally:
                for rel in files_of(copy, item):
                    (copy / rel).unlink()
                _prune(copy, item)
                for rel, data in orig.items():
                    (copy / rel).parent.mkdir(parents=True, exist_ok=True)
                    (copy / rel).write_bytes(data)
                Workspace.forget()
            same = len(orig) - len({f for f, _, _ in found if f in orig})
            matched_files += same
            diffs += [(f"{pkg.name}/{f}", how, off) for f, how, off in found]
            state = "match" if not found else f"differs ({len(found)} files, first diff at {found[0][0]}: {found[0][1]})"
            rows.append((gen, f"{pkg.name}/{name}", state, len(orig), same))
    return render(rows, diffs, matched_files, total_files)


def _prune(pkg: Path, item: str) -> None:
    """Drop the empty folders of an item (a generator refuses to write into an existing schema folder)."""
    roots = [pkg / item] if item.startswith(("Data/", "SqlScripts/")) else [pkg / "Schemas" / item, *(pkg / "Resources").glob(f"{item}.*")]
    for root in roots:
        if root.is_dir() and not any(f.is_file() for f in root.rglob("*")):
            shutil.rmtree(root)


def render(rows: list[tuple], diffs: list[tuple], matched: int, total: int) -> str:
    out = [f"{kind:<14} {name:<48} {state}" for kind, name, state, _, _ in rows]
    out += ["", f"{'kind':<14} {'schemas':>7} {'matched':>7} {'differing':>9} {'without generator':>17}"]
    for kind in sorted({r[0] for r in rows}):
        mine = [r for r in rows if r[0] == kind]
        out.append(f"{kind:<14} {len(mine):>7} {sum(r[2] == 'match' for r in mine):>7} {sum(r[2].startswith('differs') for r in mine):>9} "
                   f"{sum(r[2].startswith('no generator') for r in mine):>17}")
    out += ["", "top differing files (lines off, first difference):"]
    out += [f"  {off:>5}  {f}: {how}" for f, how, off in sorted(diffs, key=lambda d: (-d[2], d[0]))[:10]] or ["  none"]
    share = 100.0 * matched / total if total else 0.0
    out += ["", f"files matched byte for byte: {matched} of {total} ({share:.1f} %)"]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("folder", type=Path, help="a packages folder (or one package)")
    p.add_argument("--module", nargs="+", required=True, metavar="OBJECT", help="the objects the module starts from")
    a = p.parse_args(argv)
    print(measure(a.folder, a.module))
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # S33-T09: a Cyrillic caption must not need PYTHONIOENCODING
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    sys.exit(main())
