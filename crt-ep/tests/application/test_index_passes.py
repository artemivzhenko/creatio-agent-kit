"""When the two passes run and what they are given, with a refresh that is made of values."""

from datetime import datetime, timezone
from unittest.mock import patch

from crt_ep.application.index import passes
from crt_ep.application.index.coordinator import Parts, Refreshed, State
from crt_ep.application.index.passes import Failed, FromInstallation, shared_prefixes
from crt_ep.application.ports.site import Beyond, SiteColumn
from crt_ep.domain.schema.identity import Identity, NodeId, Reference

SCHEMAS = [Identity("U1", "UsrOrder", "EntitySchemaManager"), Identity("U2", "UsrStatus", "EntitySchemaManager"), Identity("U3", "CrtAccount", "EntitySchemaManager", Reference("U9", "CrtAccount"), True),
           Identity("U4", "CrtContact", "EntitySchemaManager", Reference("U8", "CrtContact"), True)]


class Around:
    """The files, the kinds, the store, the installation and the site in one."""
    place, log, reset, environment = "/store", "/log", "", "dev"

    def __init__(self):
        self.said, self.captions_there, self.saved, self.wanted, self.fails = {}, 0, [], None, None

    schemas_there = SCHEMAS

    unseen, unread, nobody = {}, frozenset(), frozenset()

    def look(self):
        return self

    def schemas(self, look):
        assert look is self
        return {f"UsrPkg/Schemas/{number}": schema for number, schema in enumerate(self.schemas_there)}, self.unread, self.nobody

    def over(self, schemas):
        assert list(schemas.values()) == self.schemas_there
        return self

    def own_columns(self, name):
        return frozenset({f"{name}Column"})

    def platform(self):
        return self.said, self.captions_there

    def save_platform(self, said, rows):
        self.said, self.captions_there = said, len(list(rows))
        self.saved.append(said["platform_cultures"])
        return self.captions_there, 1

    def platform_caption(self, schema, key, culture):
        return f"{schema} {key} {culture}"

    def save_site(self, *given):
        self.saved.append(given)

    def version(self):
        return "8.3.2"

    def captions(self, cultures):
        return [("CrtBase", "BaseEntity", "Caption", culture, "x") for culture in sorted(cultures)]

    def beyond(self, objects, schemas, prefixes, caption):
        if self.fails:
            raise self.fails
        self.wanted = objects, schemas, prefixes, caption("UsrOrder", "Caption")
        return Beyond([SiteColumn("UsrPkg", "UsrOrder")], [], [])


def index(around, **given):
    entries = {NodeId("UsrPkg", "Schemas", "UsrOrder"): {"kind": "object"}, NodeId("UsrPkg", "Schemas", "UsrPage"): {"kind": "page"}}
    layer = {NodeId("UsrNext", "Schemas", name): {"kind": "object"} for name in ("UsrOrder", "USRORDER")}  # the object is asked about once, whatever its layers are called
    states = [State("UsrPkg", {"culture": "uk-UA"}, entries), State("UsrNext", {"culture": "uk-UA"}, layer)]
    with patch.object(passes, "refresh", return_value=Refreshed(states, around)):
        return passes.index(Parts(around, around, around, lambda: datetime(2026, 1, 1, 2, tzinfo=timezone.utc)), around, **given)


def test_the_captions_are_read_once_for_a_path_a_version_and_the_cultures():
    around = Around()
    assert index(around, installation=around).installation == FromInstallation("8.3.2", 2, 1, ("en-US", "uk-UA"), 0.0)  # en-US always, and that of each package
    assert index(around, installation=around).installation == FromInstallation("8.3.2", 2) and around.saved == ["en-US,uk-UA"]
    around.said = around.said | {"platform_version": "8.2.3"}
    assert index(around, installation=around).installation.seconds == 0.0 and len(around.saved) == 2
    around.captions_there = 0
    assert index(around, installation=around).installation.seconds == 0.0 and len(around.saved) == 3


def test_what_the_site_is_asked_with():
    around = Around()
    done = index(around, site=around)
    assert around.wanted == ({"UsrOrder": ("UsrPkg", frozenset({"UsrOrderColumn"}))}, {"UsrOrder": "u1", "UsrStatus": "u2", "CrtAccount": "u9", "CrtContact": "u8"}, {"Usr"}, "UsrOrder Caption uk-UA")
    assert around.saved == [("dev", "2026-01-01T02:00:00Z", [SiteColumn("UsrPkg", "UsrOrder")], [])] and done.site.prefixes == {"Usr"} and done.installation is None
    assert index(around, site=around, prefixes={"Abc"}).site.prefixes == {"Abc"}  # those the project names


def test_the_site_is_asked_in_the_spelling_of_the_one_that_brings_the_object():
    """The package of a layer comes first by its name. Where every layer replaces, the first one says it."""
    around, base, far = Around(), Reference("U1", "UsrOrder"), Reference("U9", "CrtAccount")
    schemas = [Identity("U5", "usrorder", "EntitySchemaManager", base, True), Identity("U6", "CRTACCOUNT", "EntitySchemaManager", far, True), Identity("U7", "UsrORDER", "ClientUnitSchemaManager"),
               Identity("U1", "UsrOrder", "EntitySchemaManager"), Identity("U4", "USRORDER", "EntitySchemaManager"), Identity("U8", "CrtAccount", "EntitySchemaManager", far, True)]
    states = [State(package, {}, {NodeId(package, "Schemas", name): {"kind": "object"} for name in names}) for package, names in (("UsrA", ("usrorder", "CRTACCOUNT")), ("UsrB", ("UsrOrder", "CrtAccount")))]
    with patch.object(around, "schemas_there", schemas), patch.object(passes, "refresh", return_value=Refreshed(states, around)):
        passes.index(Parts(around, around, around, lambda: datetime(2026, 1, 1, tzinfo=timezone.utc)), around, site=around)
    assert around.wanted[0] == {"UsrOrder": ("UsrA", frozenset({"UsrOrderColumn"})), "CRTACCOUNT": ("UsrA", frozenset({"CRTACCOUNTColumn"}))}


def test_a_pass_that_fails_leaves_the_index_and_the_other_one():
    around = Around()
    around.fails = RuntimeError("no such site")
    done = index(around, site=around, installation=around)
    assert done.site == Failed("site dev", "no such site") and done.installation.captions == 2 and len(done.done.states) == 2


def test_a_workspace_that_was_not_seen_whole_is_not_compared():
    """By the look of the pass itself, whatever the refresh saw before it."""
    path = "packages/UsrPkg/Schemas/UsrA/descriptor.json"
    for unseen, unread, nobody, what in (({"UsrNext": OSError("closed")}, (), (), "UsrNext"), ({}, (path,), (), path), ({}, (), (path,), path)):
        around = Around()
        around.unseen, around.unread, around.nobody = unseen, frozenset(unread), frozenset(nobody)
        done = index(around, site=around)
        assert done.site == Failed("site dev", f"not compared, for {what} could not be read: what the workspace has is not known") and not around.saved and around.wanted is None


def test_shared_prefixes():
    assert shared_prefixes(["usrOne", "usrTwo", "UsrX", "Contact"]) == {"usr"}  # two names make a prefix, one does not
    assert shared_prefixes(["AbcOne", "AbcTwo", "UsrA", "UsrB", "lower"]) == {"Abc", "Usr"}


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
