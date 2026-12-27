"""The two passes that fill the store from outside the workspace: a local installation and a site."""

import gzip
import json
import sqlite3
import struct
import tempfile
from pathlib import Path
from unittest.mock import patch

from crt_ep.infrastructure.index import platform, site, store


def strings(culture, values):
    return f'<Resources Culture="{culture}">' + "".join(f'<Item Name="{key}" Value="{value}" />' for key, value in values.items()) + "</Resources>"


def archive(path, files):
    """A package archive of the platform: gzip of (int32 UTF-16 length, name, int32 byte length, bytes)."""
    with gzip.open(path, "wb") as stream:
        for name, text in files.items():
            data = text.encode("utf-8-sig")
            stream.write(struct.pack("<i", len(name)) + name.encode("utf-16-le") + struct.pack("<i", len(data)) + data)


def query(db, sql):
    connection = sqlite3.connect(db)
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


# ---------- the installation ----------

def test_the_captions_of_an_installation_are_read_once():
    with tempfile.TemporaryDirectory() as temp:
        packages, db = Path(temp) / "install/Packages", Path(temp) / "x/store.sqlite"
        packages.mkdir(parents=True)
        archive(packages / "CrtCore.gz", {"descriptor.json": json.dumps({"Descriptor": {"Name": "CrtCore", "PackageVersion": "8.3.2.0"}}),
                                          "Resources\\BaseEntity.Entity\\resource.en-US.xml": strings("en-US", {"Columns.CreatedOn.Caption": "Created on"}),
                                          "Resources\\BaseEntity.Entity\\resource.de-DE.xml": strings("de-DE", {"Columns.CreatedOn.Caption": "Erstellt"}),
                                          "Schemas\\BaseEntity\\metadata.json": "{}"})
        archive(packages / "CrtBase.gz", {"Resources\\UsrBase.Entity\\resource.en-US.xml": strings("en-US", {"Caption": "A &amp; B&#xA;C", "Columns.UsrCode.Caption": "Code", "Indexes.X.Caption": "no"}),
                                          "Resources\\UsrBasePage.ClientUnit\\resource.en-US.xml": strings("en-US", {"LocalizableStrings.UsrTab.Value": "Tab"})})
        assert platform.caption(db, "UsrBase", "Caption", "en-US") is None  # no store yet
        line = platform.build(db, Path(temp) / "install", {"en-US"})
        assert line.startswith("platform 8.3.2.0: 4 captions of 2 packages (en-US) in "), line  # de-DE is no culture of the workspace
        assert platform.build(db, Path(temp) / "install", {"en-US"}) == "platform 8.3.2.0: 4 captions, up to date"
        assert platform.caption(db, "usrbase", "Columns.UsrCode.Caption", "uk-UA") == ("Code", "CrtBase")  # en-US when the culture has none
        assert platform.caption(db, "UsrBase", "Caption", "en-US") == ("A & B\nC", "CrtBase") and platform.caption(db, "UsrBase", "Indexes.X.Caption", "en-US") is None
        assert platform.caption(db, "UsrBasePage", "LocalizableStrings.UsrTab.Value", "en-US") == ("Tab", "CrtBase")
        assert platform.build(db, Path(temp) / "install", {"de-DE", "en-US"}).startswith("platform 8.3.2.0: 5 captions")
        assert "platform 8.3.2.0" in store.stats(db)[0]


def test_an_installation_of_folders_and_none():
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / "CrtCore/Resources/UsrBase.Entity"
        folder.mkdir(parents=True)
        (folder / "resource.en-US.xml").write_text(strings("en-US", {"Columns.UsrCode.Caption": "Code"}), encoding="utf-8-sig")
        (Path(temp) / "CrtCore/descriptor.json").write_text(json.dumps({"Descriptor": {"PackageVersion": "8.1"}}), encoding="utf-8-sig")
        assert list(platform.rows(Path(temp), {"en-US"})) == [("CrtCore", "UsrBase", "Columns.UsrCode.Caption", "en-US", "Code")] and platform.version_of(Path(temp)) == "8.1"
        library = Path(temp) / "Terrasoft.WebApp/bin/Terrasoft.Core.dll"  # a whole installation: the version of its library is the better one
        library.parent.mkdir(parents=True)
        library.write_bytes(b"\x07" + "FileVersion\0\0".encode("utf-16-le") + "8.3.2.4199\0".encode("utf-16-le"))
        assert platform.version_of(Path(temp)) == "8.3.2.4199"
        library.unlink()
        try:
            platform.version_of(Path(temp) / "nowhere")
            raise AssertionError("no installation there")
        except FileNotFoundError as error:
            assert "paths.platform in project.json" in str(error)


def test_what_the_project_says():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()

        def project(**settings):
            (root / "project.json").write_text(json.dumps(settings), encoding="utf-8-sig")
            return root / "project.json"

        package = root / "packages/UsrPkg"
        assert platform.project_platform(package) is None
        project(paths={"platform": "install"})
        assert platform.project_platform(package) == root / "install" and platform.project_platform(root / "UsrPkg") == root / "install"
        assert platform.platform_version(project(environment={"platformVersion": "8.3.2.4199"})) == "8.3.2.4199"
        assert platform.platform_version(project(environment={"platformVersion": "8.3.2"})) == "8.3.2" and platform.platform_version(project()) == ""
        for said, binaries, version in (("", "8.2.3.1351", "8.2.3.1351"), ("", None, ""), ("8.3.2", "8.3.2.4199", "8.3.2.4199"), ("8.3.2", "8.2.3.1351", "8.3.2"), ("8.3.2", "8.3.21.1", "8.3.2")):
            with patch.object(platform, "version_of", return_value=binaries) as seen:
                assert platform.platform_version(project(environment={"platformVersion": said}, paths={"platformBin": "bin"})) == version, (said, binaries)
                assert seen.call_args.args == (root / "bin",)


# ---------- the site ----------

class MadeUpSite:
    """The three statements, answered by their text; every statement is kept."""

    def __init__(self):
        self.asked = []

    def __call__(self, sql):
        self.asked.append(sql)
        if "information_schema.columns" in sql:
            return [{"object": "UsrOrder", "column": column, "type": kind, "length": length} for column, kind, length in (
                ("Id", "uuid", ""), ("UsrName", "character varying", "250"), ("UsrStatusId", "uuid", ""), ("UsrRegionId", "uuid", ""),
                ("UsrLegacyCode", "character varying", "50"))] + [{"object": "UsrStatus", "column": "Name", "type": "character varying", "length": "250"}]
        if "SysLocalizableValue" in sql:
            return [{"object": "UsrOrder", "key": "Columns.UsrRegion.Caption", "package": "UsrFar", "replacing": "false", "depth": "0", "caption": "Region"},
                    {"object": "UsrStatus", "key": "Columns.Name.Caption", "package": "UsrNext", "replacing": "true", "depth": "0", "caption": "Title"},
                    {"object": "UsrStatus", "key": "Columns.Name.Caption", "package": "CrtBase", "replacing": "false", "depth": "1", "caption": "Name"}]
        return [{"name": "UsrRegion", "uid": "AAAA", "manager": "EntitySchemaManager", "package": "UsrFar", "caption": "Region"},
                {"name": "UsrOrder", "uid": "BBBB", "manager": "EntitySchemaManager", "package": "UsrPkg", "caption": "Order"},
                {"name": "UsrStatus", "uid": "CCCC", "manager": "EntitySchemaManager", "package": "UsrPkg", "caption": "Status"}]


def test_the_site_beyond_the_workspace():
    with tempfile.TemporaryDirectory() as temp:
        db, asked = Path(temp) / "x/store.sqlite", MadeUpSite()
        objects = {"UsrOrder": ("UsrPkg", frozenset({"Id", "UsrName", "UsrStatus"})), "UsrStatus": ("UsrPkg", frozenset({"Id"})), "UsrLost": ("UsrPkg", frozenset())}
        given = (asked, "dev", objects, {"UsrOrder": "aaaa", "UsrStatus": "cccc", "UsrLost": "dddd"}, {"Usr"})
        lines = site.site_pass(db, *given)
        day = lines[0][len("site dev ("):][:10]
        assert lines == [f"site dev ({day}): 3 columns beyond the workspace in 2 objects, 1 package not found; no table on the site: UsrLost",
                         f"site dev ({day}): 1 schemas beyond the workspace in 1 packages (prefixes Usr)", "  UsrOrder on the site has UId bbbb, the workspace aaaa"]
        assert query(db, "select object, name, type, package, caption, missing from site_columns") == [
            ("UsrLost", None, None, None, None, 1), ("UsrOrder", "UsrRegion", "Lookup", "UsrFar", "Region", 0), ("UsrOrder", "UsrLegacyCode", "character varying(50)", None, None, 0),
            ("UsrStatus", "Name", "character varying(250)", "CrtBase", "Title", 0)]  # the package that defines it, the caption a user sees
        assert query(db, "select name, uid, kind, package from site_schemas") == [("UsrRegion", "aaaa", "object", "UsrFar")]
        site.site_pass(db, *given)
        site.site_pass(db, asked, "test", *given[2:])
        assert query(db, "select env, count(*) from site_columns group by env") == [("dev", 4), ("test", 4)]  # a pass replaces the rows of its own site
        hits = site.schema_hits(lambda sql, **given: [("dev", "2026-12-27T00:00:00Z", "UsrRegion", "object", "UsrFar", None)], "usrregion")
        assert hits == ["UsrRegion  object  site: UsrFar (not in workspace)  (dev, 2026-12-27)"]


def test_a_pass_that_finds_nothing_is_a_pass_and_asks_nothing():
    with tempfile.TemporaryDirectory() as temp:
        db = Path(temp) / "x/store.sqlite"
        site.site_pass(db, None, "dev", {}, {}, set())
        assert query(db, "select env, object, missing from site_columns") == [("dev", None, 0)]


def test_a_name_with_an_apostrophe_stays_a_text():
    assert site.quote("O'Brien") == "'O''Brien'" and "in ('A''B', 'C')" in site.columns_sql({"C", "A'B"}) and "in ('')" in site.owners_sql([])
    assert "like 'Usr%'" in site.schemas_sql({"Usr"}) and "(false)" in site.schemas_sql(set())


def test_prefixes():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "packages/UsrPkg").mkdir(parents=True)
        assert site.prefixes_of(root, ["usrOne", "usrTwo", "UsrX", "Contact"]) == {"usr"}  # two names make a prefix, one does not
        (root / "project.json").write_text(json.dumps({"prefixes": ["Usr"]}), encoding="utf-8")
        assert all(site.prefixes_of(path, ["abcOne", "abcTwo"]) == {"Usr"} for path in (root, root / "packages", root / "packages/UsrPkg"))


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
