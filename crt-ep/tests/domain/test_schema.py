"""The model every kind shares, from memory: no file is needed for any of it."""

import copy
import json
from pathlib import Path

from crt_ep.domain.schema import constants
from crt_ep.domain.schema.captions import Captions, Culture, captions_in, caption_of, missing, remove, remove_prefix, rename_prefix, set_text
from crt_ep.domain.schema.diff import SchemaDiff
from crt_ep.domain.schema.identity import Identity, NodeId, Reference, by_key, is_uid, key_of, logical_uid, matches, resolve, with_descendants
from crt_ep.domain.schema.model import Schema, effective, identity_of, set_caption, set_value
from crt_ep.domain.schema.names import check_name, folded, is_name
from crt_ep.domain.schema.rules import Problem, check_identity, check_uid_unchanged, errors, is_at_least, is_known_type, repeated, without_caption

ASSETS = Path(__file__).resolve().parents[3] / "creatio-knowledge-base" / "no-code" / "tools" / "creatio_schemas" / "assets"
BASE, LAYER, OTHER = (f"5d2a1c3e-0000-4000-8000-00000000000{n}" for n in (1, 2, 3))


def order(metadata, **more) -> Schema:
    return Schema("UsrOrder", {"UId": LAYER, "Name": "UsrOrder", "ManagerName": "EntitySchemaManager", "Caption": "Order"} | more, metadata,
                  captions_in(["en-US", "de-DE"]))


def test_the_rule_of_names():
    rule = {"UsrOrder": "usrorder", "USR_Order2": "usr_order2", "\u0423\u0441\u0440\u0417\u0430\u043a\u0430\u0437": "\u0443\u0441\u0440\u0437\u0430\u043a\u0430\u0437",
            "UsrStra\u00dfe": "usrstra\u00dfe", "\u0406\u0457\u0401": "\u0456\u0457\u0451"}  # `casefold` would make the fourth `usrstrasse`
    assert {name: folded(name) for name in rule} == rule, "the store keeps names in this form (`to_key`): another rule raises STORE_FORMAT in infrastructure/index/tables.py"


def test_a_schema_answers_in_the_words_of_the_model():
    schema = order({}, Parent={"UId": BASE, "Name": "Order"}, ExtendParent=True)
    assert (schema.uid, schema.manager, schema.parent, schema.replacing, schema.caption) == (LAYER, "EntitySchemaManager", Reference(BASE, "Order"), True, "Order")
    own = order({})
    assert own.parent is None and not own.replacing


def test_a_caption_goes_to_the_cultures_and_the_descriptor():
    schema = order({})
    set_caption(schema, "Orders")
    assert schema.caption == "Orders" and [caption_of(schema.captions, "Caption", culture) for culture in ("en-US", "de-DE")] == ["Orders", "Orders"]
    set_caption(schema, "Auftrag", ["de-DE"])  # the descriptor carries the en-US one only
    assert schema.caption == "Orders" and caption_of(schema.captions, "Caption", "de-DE") == "Auftrag"
    del schema.descriptor["Caption"]
    set_caption(schema, "X")
    assert "Caption" not in schema.descriptor


def test_a_caption_without_a_culture_is_refused_and_nothing_changes():
    for schema, cultures in ((Schema("UsrOrder", {"Caption": "Order"}, {}), None), (Schema("UsrOrder", {"Caption": "Order"}, {}), []), (order({}), [])):
        before = copy.deepcopy(schema)
        try:
            set_caption(schema, "Orders", cultures)
        except ValueError as error:
            assert "Caption: no culture" in str(error)
        else:
            raise AssertionError("a caption lost without a word")
        assert schema == before
    first = Schema("UsrOrder", {"Caption": "Order"}, {})
    set_caption(first, "Orders", ["en-US"])  # named, the first culture is made
    assert first.caption == "Orders" and caption_of(first.captions, "Caption") == "Orders"


def test_a_value_is_set_in_the_tree_or_as_a_line_against_the_parent():
    whole = order({"MetaData": {"Schema": {"D1": False}}})
    set_value(whole, None, "MetaData.Schema.D1", True)
    assert whole.metadata == {"MetaData": {"Schema": {"D1": True}}} and effective(whole) == ({"D1": True}, [])
    effective(whole).schema["D1"] = "changed"
    assert whole.metadata["MetaData"]["Schema"]["D1"] is True  # what a view gives away is a copy
    layer, parent = order(SchemaDiff("")), {"D1": False, "A2": "Order"}
    set_value(layer, parent, "MetaData.Schema.D1", True)
    set_value(layer, parent, "MetaData.Schema.A2", "Order")
    assert layer.metadata.render() == "= MetaData.Schema.D1 true" and effective(layer, parent) == ({"D1": True, "A2": "Order"}, [])


def test_the_operations_of_identity():
    base = Identity(BASE, "UsrOrder", "EntitySchemaManager")
    layer = Identity(LAYER, "UsrOrder", "EntitySchemaManager", Reference(BASE.upper(), "UsrOrder"), replacing=True)
    child = Identity(OTHER, "UsrChild", "EntitySchemaManager", Reference(BASE, "UsrOrder"))
    page = Identity(OTHER, "UsrOrder", "ClientUnitSchemaManager")
    assert (logical_uid(base), logical_uid(layer), logical_uid(child)) == (BASE, BASE, OTHER)
    assert resolve("usrorder", [base, layer, child], "EntitySchemaManager") == [BASE]  # two copies, one schema
    assert resolve(LAYER, [base, layer]) == [BASE] and resolve("UsrGone", [base]) == []
    assert resolve("UsrOrder", [base, page]) == [BASE, OTHER]  # ambiguous without a manager
    assert resolve("UsrOrder", [base, page], "EntitySchemaManager") == [BASE] and resolve("UsrOrder", [page], "EntitySchemaManager") == []
    assert [matches(schema, "USRORDER") for schema in (base, layer, child)] == [True, True, False]
    assert is_uid(BASE) and not is_uid(BASE + "0") and not is_uid(None)


def test_a_parent_that_says_half_of_itself():
    says = {"UId": LAYER, "Name": "UsrOrder", "ManagerName": "EntitySchemaManager", "ExtendParent": True}
    for parent, expected, logical in (({"Name": "UsrOrder"}, Reference("", "UsrOrder"), LAYER), ({"UId": "", "Name": None}, None, LAYER), (None, None, LAYER),
                                      ({"UId": BASE}, Reference(BASE, ""), BASE)):
        found = identity_of(says | {"Parent": parent})
        assert (found.parent, logical_uid(found)) == (expected, logical), parent


def test_a_descriptor_that_says_nobody():
    says = {"UId": BASE, "Name": "UsrOrder"}
    for key in says:
        for bad in ({k: v for k, v in says.items() if k != key}, says | {key: None}, says | {key: ""}, says | {key: 7}):
            try:
                identity_of(bad)
                raise AssertionError(bad)
            except (KeyError, ValueError):
                pass


def test_the_table_of_what_finds_a_schema_is_the_rule_turned_round():
    schemas = {"UsrA/Schemas/UsrOrder": Identity(BASE.upper(), "UsrOrder"), "UsrB/Schemas/x": Identity(LAYER, "USRORDER", None, Reference(BASE, "UsrOrder"), True),
               "UsrB/Schemas/UsrOther": Identity(OTHER, "UsrOther", None, Reference(BASE, "UsrOrder"))}
    found = by_key(schemas)
    for typed in ("usrorder", "usrother", "usrnone", BASE, LAYER, OTHER):
        assert found.get(typed, []) == [place for place, schema in schemas.items() if matches(schema, typed)], typed
    assert found["usrorder"] == ["UsrA/Schemas/UsrOrder", "UsrB/Schemas/x"] == found[BASE]


def test_the_key_of_an_item():
    for collection, name, key in (("Schemas", "UsrOrder", "UsrOrder"), ("SqlScripts", "UsrOrder", "UsrOrder"), ("Data", "UsrOrder", "Data/UsrOrder"), ("Files", "Files/cs/UsrOrder.cs", "Files/cs/UsrOrder.cs")):
        assert key_of(NodeId("UsrA", collection, name)) == key


def test_descendants_by_uid_and_by_name():
    def schema(name, uid, parent=None, replacing=False, manager="EntitySchemaManager"):
        return Identity(uid.upper(), name, manager, Reference(*parent) if parent else None, replacing)

    schemas = [schema("UsrBase", "1"), schema("UsrChild", "2", ("1", "UsrOldName")), schema("UsrGrandchild", "3", ("2", "UsrChild")),  # the first parent was renamed
               schema("UsrOrphan", "4", ("9", "UsrGone")), schema("UsrPage", "5", ("1", "UsrBase"), manager="ClientUnitSchemaManager"),
               schema("UsrBase", "6", ("1", "UsrBase"), replacing=True), schema("UsrOfLayer", "7", ("6", "")), schema("UsrAlone", "8")]
    for given in (schemas, schemas[::-1]):
        assert with_descendants(frozenset({"usrbase"}), given) == {"usrbase", "usrchild", "usrgrandchild", "usroflayer"}
        assert with_descendants(frozenset({"usrgone"}), given) == {"usrgone", "usrorphan"} and with_descendants(frozenset(), given) == frozenset()
    layer = schema("CrtOrder", "6", ("1", "CrtOrder"), replacing=True)  # its base is not in the workspace, and a child names the base
    assert with_descendants(frozenset({"crtorder"}), [layer, schema("UsrChild", "7", ("1", "UsrOldName"))]) == {"crtorder", "usrchild"}
    one, other = schema("UsrOne", "1", ("2", "")), schema("UsrOther", "2", ("1", ""))
    assert with_descendants(frozenset({"usrone"}), [one, other]) == {"usrone", "usrother"}  # a circle ends
    nameless = schema("UsrBase", "1", ("", "UsrFar"), replacing=True)  # a layer that does not say the UId of its base takes nobody else with it
    assert with_descendants(frozenset({"usrbase"}), [nameless, schema("UsrAlone", "8"), schema("UsrByName", "9", ("", "UsrFar"))]) == {"usrbase"}


def test_the_name_rule():
    assert all(is_name(name) for name in ("UsrOrder", "a1_")) and not any(is_name(name) for name in ("", "1a", "_Usr", "Usr-Order", "Usr Order", "UsrOrder\n"))
    assert check_name("UsrOrder") == "UsrOrder"
    try:
        check_name("1a", "script")
    except ValueError as error:
        assert str(error) == "'1a' is not a valid script name"
    else:
        raise AssertionError("1a passed")


def test_the_rules_of_identity():
    assert check_uid_unchanged(BASE, BASE.upper()) == [] and [problem.advisory for problem in check_uid_unchanged(BASE, OTHER)] == [False]
    assert check_identity("UsrOrder", Identity(BASE, "UsrOrder")) == []
    assert check_identity("UsrB", Identity(BASE, "UsrOrder")) == [Problem("the folder is UsrB and the descriptor says UsrOrder")]
    assert check_identity("1 bad", Identity("x", "1 bad")) == [Problem("'1 bad' is not a valid name"), Problem("'x' is not a UId")]


def test_the_rules_the_kinds_share():
    assert repeated(["b", "a", "b", "A", "a"]) == ["a", "b"] and repeated(["a", "A"]) == []
    captions = Captions({"en-US": Culture("en-US", {"Caption": "Order", "Columns.UsrA.Caption": ""}), "de-DE": Culture("de-DE")})
    assert without_caption(captions, ["Caption", "Columns.UsrA.Caption", "Columns.UsrB.Caption"]) == ["Columns.UsrA.Caption", "Columns.UsrB.Caption"]
    assert without_caption(captions, ["Caption"], "de-DE") == ["Caption"] == without_caption(captions, ["Caption"], "fr-FR")
    assert all(map(is_known_type, [*constants.DATA_VALUE_TYPES, *constants.DATA_VALUE_TYPES_83])) and not is_known_type(BASE) and not is_known_type(None)
    assert is_at_least("8.3.2.4199", 8, 3) and is_at_least("10.0", 8, 3) and not is_at_least("8.2.3.1351", 8, 3)
    stops, advice = Problem("a"), Problem("b", advisory=True)
    assert errors([stops, advice]) == [stops]


def test_the_data_types_are_those_of_the_current_tree():
    for name, table in (("data_value_types.json", constants.DATA_VALUE_TYPES), ("data_value_types_8.3.json", constants.DATA_VALUE_TYPES_83)):
        assert list(json.loads((ASSETS / name).read_text(encoding="utf-8")).items()) == list(table.items()), name


def test_captions_missing_in_a_culture():
    captions = captions_in(["en-US", "de-DE"])
    set_text(captions, "Caption", "Order")
    set_text(captions, "UsrA.Caption", "A", ["en-US", "fr-FR"])
    assert missing(captions) == {"de-DE": ["UsrA.Caption"], "fr-FR": ["Caption"]}


def test_a_removed_image_leaves_no_attributes():
    captions = Captions({"en-US": Culture("en-US", {"UsrLogo": "x"}, {"UsrLogo": {"Type": "Image"}})})
    assert remove(captions, lambda key: key == "UsrLogo") == 1
    set_text(captions, "UsrLogo", "text")  # the same key again, now a plain string
    assert captions.cultures["en-US"] == Culture("en-US", {"UsrLogo": "text"})


def test_remove_prefix_stops_at_the_dot():
    captions = Captions({"en-US": Culture("en-US", dict.fromkeys(("Caption", "Caption.Hint", "CaptionX"), "x"))})
    assert remove_prefix(captions, "Caption") == 2 and list(captions.cultures["en-US"].values) == ["CaptionX"]


def test_rename_prefix_stops_at_the_dot_and_keeps_attributes():
    captions = Captions({"en-US": Culture("en-US", {"UsrA": "1", "UsrA.Logo": "2", "UsrAX": "3"}, {"UsrA.Logo": {"Type": "Image"}})})
    assert rename_prefix(captions, "UsrA", "UsrB") == 2
    assert captions.cultures["en-US"] == Culture("en-US", {"UsrAX": "3", "UsrB": "1", "UsrB.Logo": "2"}, {"UsrB.Logo": {"Type": "Image"}})


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
