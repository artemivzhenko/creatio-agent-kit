"""Write the data bindings of a Freedom UI section in the reference export's layout."""

import json
import re
from pathlib import Path

from ..files import CRLF, dump_json, is_uid, new_uid, wcf_now, write_text
from .binding import NAME_RE, DataBinding


class SectionBindings:
    def __init__(self, package: Path, ids: dict):
        self.package = package
        self.ids = ids
        self.layout = json.loads(Path(__file__).with_name("section_layout.json").read_text(encoding="utf-8"))
        self.files = {}

    def add(self, table: str, suffix: str, rows: list[dict], match: str = "", cultures: dict | None = None) -> str:
        name = f"{table}_{suffix}"
        if not NAME_RE.fullmatch(name):
            raise ValueError(f"invalid binding name {name!r}")
        folder = self.package / "Data" / name
        existing = DataBinding(self.package, name) if folder.exists() else None
        if existing and existing.schema_name != table:
            raise ValueError(f"{name} binds {existing.schema_name}, expected {table}")
        old_rows = {row.get(match): row["Id"] for row in existing.rows()} if existing else {}
        overrides = self.ids.get(name, {})

        def uid(field, old=None):
            value = old or overrides.get(field) or new_uid()
            if not is_uid(value):
                raise ValueError(f"{name}: invalid GUID for {field}")
            return value.lower()

        layout = self.layout[table]
        descriptor_uid = uid("descriptor", existing.descriptor.data["UId"] if existing else None)
        data = []
        for row in rows:
            identity = row[match][0] if match else None
            row["Id"] = uid(identity or "row", old_rows.get(identity))
            cells = []
            for column_uid, column, display in layout["cells"]:
                value = row[column]
                cell = {"SchemaColumnUId": column_uid}
                if table == "SysModule" and column in ("Caption", "Description", "ModuleHeader"):
                    cell["ColumnName"] = column
                cell["Value"] = value[0] if display else value
                if display:
                    cell["DisplayValue"] = value[1]
                cells.append(cell)
            data.append({"Row": cells})

        tabbed = table in ("SysModuleEntity", "SysModule")
        rendered = json.dumps({"PackageData": data}, indent="\t" if tabbed else 2, ensure_ascii=False)
        files = {folder / "data.json": (rendered.replace("\n", CRLF) + (CRLF if tabbed else ""), not layout["compact"])}
        if cultures:
            columns = {c["ColumnName"]: c["ColumnUId"] for c in layout["columns"]}
            for culture, caption in cultures.items():
                if not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", culture):
                    raise ValueError(f"invalid workplace culture {culture!r}")
                cells = [{"SchemaColumnUId": columns[k], "ColumnName": k, "Value": v}
                         for k, v in (("Id", rows[0]["Id"]), ("Name", caption))]
                files[folder / "Localization" / f"data.{culture}.json"] = (dump_json({"PackageData": [{"Row": cells}]}), True)

        stamp = overrides.get("modified")
        if stamp is not None and not re.fullmatch(r"-?[0-9]+", str(stamp)):
            raise ValueError(f"{name}: modified must be milliseconds since the epoch")
        if not existing:
            files[folder / "filter.json"] = ("", False)
        files = {path: (text, bom) for path, (text, bom) in files.items()
                 if not path.is_file() or path.read_bytes() != (("\ufeff" if bom else "") + text).encode("utf-8")}
        if files:
            date = wcf_now() if stamp is None else f"\\/Date({stamp})\\/"
            desc = {"UId": descriptor_uid, "Name": name, "ModifiedOnUtc": "", "InstallType": 0,
                    "Schema": layout["schema"], "Columns": layout["columns"]}
            files[folder / "descriptor.json"] = (dump_json({"Descriptor": desc}).replace('"ModifiedOnUtc": ""', f'"ModifiedOnUtc": "{date}"'), True)
        self.files.update(files)
        shown = [dict(row, Name=cultures) for row in rows] if cultures else rows
        print(name, json.dumps(shown, ensure_ascii=False))
        return rows[0]["Id"]

    def save(self):
        for path, (text, bom) in self.files.items():
            write_text(path, text, bom)
