"""What is read outside the workspace: a local installation and a site."""

import gzip
import json
import struct
import tempfile
from pathlib import Path
from unittest.mock import patch

from crt_ep.application.ports.site import SiteColumn, SiteSchema
from crt_ep.infrastructure.site import installation, site_pass
from crt_ep.infrastructure.site.installation import Installation, platform_version
from crt_ep.infrastructure.site.site_pass import SiteBeyond


def read(path):
    return path.read_text(encoding="utf-8-sig")


def strings(culture, values):
    return f'<Resources Culture="{culture}">' + "".join(f'<Item Name="{key}" Value="{value}" />' for key, value in values.items()) + "</Resources>"


def archive(path, files):
    """A package archive of the platform: gzip of (int32 UTF-16 length, name, int32 byte length, bytes)."""
    with gzip.open(path, "wb") as stream:
        for name, text in files.items():
            data = text.encode("utf-8-sig")
            stream.write(struct.pack("<i", len(name)) + name.encode("utf-16-le") + struct.pack("<i", len(data)) + data)


# ---------- the installation ----------

def test_an_installation_of_archives():
    with tempfile.TemporaryDirectory() as temp:
        packages = Path(temp) / "install/Packages"
        packages.mkdir(parents=True)
        archive(packages / "CrtCore.gz", {"descriptor.json": json.dumps({"Descriptor": {"Name": "CrtCore", "PackageVersion": "8.3.2.0"}}),
                                          "Resources\\BaseEntity.Entity\\resource.en-US.xml": strings("en-US", {"Columns.CreatedOn.Caption": "Created on"}),
                                          "Resources\\BaseEntity.Entity\\resource.de-DE.xml": strings("de-DE", {"Columns.CreatedOn.Caption": "Erstellt"}),
                                          "Schemas\\BaseEntity\\metadata.json": "{}"})
        archive(packages / "CrtBase.gz", {"Resources\\UsrBase.Entity\\resource.en-US.xml": strings("en-US", {"Caption": "A &amp; B&#xA;C", "Columns.UsrCode.Caption": "Code", "Indexes.X.Caption": "no"}),
                                          "Resources\\UsrBasePage.ClientUnit\\resource.en-US.xml": strings("en-US", {"LocalizableStrings.UsrTab.Value": "Tab"})})
        found = Installation(Path(temp) / "install", read)
        assert found.version() == "8.3.2.0" and found.place == str((Path(temp) / "install").resolve())
        assert list(found.captions({"en-US"})) == [("CrtBase", "UsrBase", "Caption", "en-US", "A & B\nC"), ("CrtBase", "UsrBase", "Columns.UsrCode.Caption", "en-US", "Code"),
                                                   ("CrtBase", "UsrBasePage", "LocalizableStrings.UsrTab.Value", "en-US", "Tab"), ("CrtCore", "BaseEntity", "Columns.CreatedOn.Caption", "en-US", "Created on")]
        assert len(list(found.captions({"de-DE", "en-US"}))) == 5


def test_an_installation_of_folders_and_none():
    with tempfile.TemporaryDirectory() as temp:
        folder, found = Path(temp) / "CrtCore/Resources/UsrBase.Entity", Installation(Path(temp), read)
        folder.mkdir(parents=True)
        (folder / "resource.en-US.xml").write_text(strings("en-US", {"Columns.UsrCode.Caption": "Code"}), encoding="utf-8-sig")
        (Path(temp) / "CrtCore/descriptor.json").write_text(json.dumps({"Descriptor": {"PackageVersion": "8.1"}}), encoding="utf-8-sig")
        assert list(found.captions({"en-US"})) == [("CrtCore", "UsrBase", "Columns.UsrCode.Caption", "en-US", "Code")] and found.version() == "8.1"
        library = Path(temp) / "Terrasoft.WebApp/bin/Terrasoft.Core.dll"  # a whole installation: the version of its library is the better one
        library.parent.mkdir(parents=True)
        library.write_bytes(b"\x07" + "FileVersion\0\0".encode("utf-16-le") + "8.3.2.4199\0".encode("utf-16-le"))
        assert found.version() == "8.3.2.4199"
        library.unlink()
        try:
            Installation(Path(temp) / "nowhere", read).version()
            raise AssertionError("no installation there")
        except FileNotFoundError as error:
            assert "paths.platform in project.json" in str(error)


def test_the_version_a_project_names():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        assert platform_version({"environment": {"platformVersion": "8.3.2.4199"}, "paths": {"platformBin": "bin"}}, root, read) == "8.3.2.4199"
        assert platform_version({"environment": {"platformVersion": "8.3.2"}}, root, read) == "8.3.2" and platform_version({}, root, read) == ""
        for said, binaries, version in (("", "8.2.3.1351", "8.2.3.1351"), ("", None, ""), ("8.3.2", "8.3.2.4199", "8.3.2.4199"), ("8.3.2", "8.2.3.1351", "8.3.2"), ("8.3.2", "8.3.21.1", "8.3.2")):
            with patch.object(installation, "version_of", return_value=binaries) as seen:
                assert platform_version({"environment": {"platformVersion": said}, "paths": {"platformBin": "bin"}}, root, read) == version, (said, binaries)
                assert seen.call_args.args == (root / "bin", read)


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
                    {"object": "UsrOrder", "key": "Columns.UsrRegion.Caption", "package": "UsrLayer", "replacing": "true", "depth": "1", "caption": ""},
                    {"object": "UsrStatus", "key": "Columns.Name.Caption", "package": "UsrNext", "replacing": "true", "depth": "0", "caption": "Title"},
                    {"object": "UsrStatus", "key": "Columns.Name.Caption", "package": "CrtBase", "replacing": "false", "depth": "1", "caption": "Name"}]
        return [{"name": "UsrRegion", "uid": "AAAA", "manager": "EntitySchemaManager", "package": "UsrFar", "caption": ""},
                {"name": "UsrOrder", "uid": "BBBB", "manager": "EntitySchemaManager", "package": "UsrPkg", "caption": "Order"},
                {"name": "UsrStatus", "uid": "CCCC", "manager": "EntitySchemaManager", "package": "UsrPkg", "caption": "Status"}]


def test_the_site_beyond_the_workspace():
    asked, wanted = MadeUpSite(), []

    def caption(name, key):
        wanted.append((name, key))
        return "from the installation"

    objects = {"UsrOrder": ("UsrPkg", frozenset({"Id", "UsrName", "UsrStatus"})), "UsrStatus": ("UsrPkg", frozenset({"Id"})), "UsrLost": ("UsrPkg", frozenset())}
    found = SiteBeyond("dev", lambda environment: asked if environment == "dev" else None).beyond(objects, {"UsrOrder": "aaaa", "UsrStatus": "cccc", "UsrLost": "dddd"}, {"Usr"}, caption)
    assert found.columns == [SiteColumn("UsrPkg", "UsrLost"), SiteColumn("UsrPkg", "UsrOrder", "UsrRegion", "Lookup", "UsrFar", "Region"),
                             SiteColumn("UsrPkg", "UsrOrder", "UsrLegacyCode", "character varying(50)", None, "from the installation"),
                             SiteColumn("UsrPkg", "UsrStatus", "Name", "character varying(250)", "CrtBase", "Title")]  # the package that defines it, the caption a user sees
    assert found.schemas == [SiteSchema("UsrRegion", "aaaa", "object", "UsrFar", None)] and found.clashes == [("UsrOrder", "bbbb", "aaaa")]
    assert wanted == [("UsrOrder", "Columns.UsrLegacyCode.Caption")] and len(asked.asked) == 3  # asked only for what the site does not caption


def test_nothing_to_ask_asks_nothing():
    asked = MadeUpSite()
    assert SiteBeyond("dev", lambda environment: asked).beyond({}, {}, set(), None) == ([], [], []) and not asked.asked


def test_a_name_with_an_apostrophe_stays_a_text():
    assert site_pass.quote("O'Brien") == "'O''Brien'" and "in ('A''B', 'C')" in site_pass.columns_sql({"C", "A'B"}) and "in ('')" in site_pass.owners_sql([])
    assert "like 'Usr%'" in site_pass.schemas_sql({"Usr"}) and "(false)" in site_pass.schemas_sql(set())


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
