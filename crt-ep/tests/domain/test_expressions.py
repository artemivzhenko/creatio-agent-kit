"""Checks for the expression module (conditions grammar, meta paths, rendering), without a package."""

import json
from dataclasses import replace
from itertools import count

from crt_ep.domain.schema.columns import ColumnStop, unknown_column
from crt_ep.shared.text import mask
from crt_ep.domain.expressions import filters
from crt_ep.domain.expressions import Column, Condition, Const, Group, Null, Param, Setting, Sys, decode, describe, encode, lookup, parse

def build(*args, **given) -> str:
    ids = count(1)
    return filters.build(*args, **given, new_id=lambda: f"id-{next(ids)}")


SPELLINGS = {
    "eq": ["=", "==", "equal"], "ne": ["!=", "<>", "not-equal"], "lt": ["<", "less"], "le": ["<=", "less-or-equal"],
    "gt": [">", "greater"], "ge": [">=", "greater-or-equal"], "contains": ["contains", "contain"],
    "not-contains": ["not contains", "not-contains", "not-contain"], "starts": ["starts with"], "ends": ["ends with"],
}
UNARY = {"empty": ["is null", "empty"], "filled": ["is not null", "filled"]}


def test_every_spelling_of_every_operator():
    for canonical, spellings in SPELLINGS.items():
        for s in spellings:
            for text in (f"UsrA {s} 5", f"UsrA {s.upper()} 5") if s[-1].isalpha() else (f"UsrA {s} 5", f"UsrA{s}5"):
                assert parse(text) == [Condition("UsrA", canonical, Const("5"))], text
    for canonical, spellings in UNARY.items():
        for s in spellings:
            assert parse(f"UsrA {s}") == [Condition("UsrA", canonical, Null())], s


def test_the_five_operand_forms_and_quotes():
    right = lambda text: parse("UsrA = " + text)[0].right
    assert right("100") == Const("100") and right("'a b'") == Const("a b", quoted=True) and right('"x;y"') == Const("x;y", quoted=True)
    assert right("{Parameter:Counter}") == Param("Counter") and right("{Record:UsrB}") == Column("UsrB") and right("attr:UsrB") == Column("UsrB")
    assert right("sys:CurrentUser") == Sys("CurrentUser") and right("setting:UsrLimit") == Setting("UsrLimit")
    assert right("Not started") == Const("Not started")  # a literal keeps its inner spaces


def test_conditions_are_split_on_semicolons_and_dotted_columns_are_left_sides():
    assert parse("UsrA > 1; ; Order.Status is not null;") == [Condition("UsrA", "gt", Const("1")), Condition("Order.Status", "filled", Null())]
    assert parse("") == []


def test_refusals_name_the_text_and_the_operators():
    for text in ("> 5", "UsrA", "UsrA ~ 5", "UsrAempty", "UsrA between 1"):
        try:
            parse(text)
            assert False, text
        except ValueError as e:
            assert f"cannot read condition {text.strip()!r}" in str(e) and "starts with" in str(e), str(e)


def test_describe_prints_one_way_whatever_the_source():
    c = parse("UsrAmount >= 100; UsrStatus filled; UsrType not-contain x; UsrOwner = sys:CurrentUser; UsrNote = 'a;b'")
    assert describe(c) == 'UsrAmount >= 100 and UsrStatus is not null and UsrType not contains x and UsrOwner = sys:CurrentUser and UsrNote = "a;b"'
    nested = Group((c[0], Group((c[1], Condition("UsrB", "eq", Const("1"), enabled=False)), "or")))
    assert describe(nested) == "UsrAmount >= 100 and (UsrStatus is not null or UsrB = 1 (disabled))"
    assert describe(Condition("UsrB", "between", Const("1, 5"))) == "UsrB between 1, 5"  # a stored comparison with no canonical name
    assert describe(Group(())) == ""


class FakeNames:
    """A process with a parameter `Counter`, a step `Step1` whose parameter `Result` reads the object UsrOrder."""

    UIDS = {("Parameter", "Region", None): "p-2", ("Parameter", "From", None): "p-3",
            ("Parameter", "Counter", None): "p-1", ("Element", "Step1", None): "e-1", ("Parameter", "Result", "Step1"): "ep-1"}

    def uid_of(self, kind, name, parent=None):
        if kind == "EntityColumn":
            return f"col:{name}:{parent}"
        try:
            return self.UIDS[(kind, name, parent)]
        except KeyError:
            raise KeyError(f"no {kind} {name!r}") from None

    def name_of(self, uid):
        return {"p-1": "Counter", "e-1": "Step1", "ep-1": "Result"}.get(uid)


def test_meta_paths_round_trip_through_names():
    names = FakeNames()
    prefix = "[#[IsOwnerSchema:false].[IsSchema:false]"
    assert encode("{Parameter:Counter} > 10", names) == f"{prefix}.[Parameter:{{p-1}}]#] > 10"
    path = encode("{Element:Step1.Parameter:Result}", names)
    assert path == f"{prefix}.[Element:{{e-1}}].[Parameter:{{ep-1}}]#]" and decode(path, names) == "{Element:Step1.Parameter:Result}"
    assert encode("{Element:Step1.Parameter:Result.EntityColumn:UsrName}", names).endswith(".[EntityColumn:{col:UsrName:Step1.Result}]#]")
    assert decode("[#[IsOwnerSchema:false].[IsSchema:false].[Parameter:{zzz}]#]", names) == "{Parameter:zzz}"  # an unknown id is kept
    assert decode(5, names) == 5 and encode("plain text", names) == "plain text"
    assert lookup("ref-uid", "rec") == "[#Lookup.ref-uid.rec#]" and lookup("ref-uid", "rec", "Status") == "[#Lookup.Status.rec.rec#]"


def test_encode_refuses_what_it_cannot_resolve():
    for text, message in (("{Parameter:Missing}", "no Parameter 'Missing'"), ("{Record:UsrB}", "cannot encode {Record:UsrB}")):
        try:
            encode(text, FakeNames())
            assert False, text
        except (KeyError, ValueError) as e:
            assert message in str(e), str(e)


def test_filters_read_the_shared_grammar():
    assert filters.parse_conditions("UsrAmount > 100; UsrStatus is not null; UsrType == 'Parcel x'; UsrA <> 2; UsrB not contains z") == [
        ("UsrAmount", ">", "100"), ("UsrStatus", "is not null", ""), ("UsrType", "=", "Parcel x"), ("UsrA", "!=", "2"), ("UsrB", "not contains", "z")]
    assert filters.parse_conditions("UsrA filled; UsrB empty") == [("UsrA", "is not null", ""), ("UsrB", "is null", "")]
    built = build("UsrOrder", filters.parse_conditions("UsrA not contains z"), {"UsrA": ("ShortText", None)})
    summary = filters.summarize(filters.load(built), "UsrOrder")
    assert summary == "UsrOrder where UsrA not contains z"




def test_an_apostrophe_inside_a_word_does_not_open_a_quote():
    from crt_ep.domain.expressions.filters import parse_conditions
    assert parse_conditions("Name = O'Brien; UsrAmount > 1") == [("Name", "=", "O'Brien"), ("UsrAmount", ">", "1")]
    assert parse_conditions("Name = 'a; b'; UsrAmount > 1") == [("Name", "=", "a; b"), ("UsrAmount", ">", "1")]
    # a quoted literal round-trips through the text form, quotes inside it included
    from crt_ep.domain.expressions.conditions import Const, operand
    from crt_ep.domain.expressions.render import operand_text
    for text in ('say "hi"', "a; b", "plain"):
        assert operand(operand_text(Const(text, quoted=True))) == Const(text, quoted=True), text



def test_missing_columns_stop():
    for text in ("UsrMissing = 1", "exists UsrOrder where (UsrOrder.UsrMissing = Id and UsrOrder.UsrDone = false)"):
        try:
            build("Contact", text, {})
        except ColumnStop as error:
            assert str(error).endswith("has no column UsrMissing; columns: ")
        else:
            raise AssertionError(text)


def test_process_filter_inputs():
    columns = {
        "UsrOrder": {"Id": ("Guid", None), "UsrClient": ("Lookup", "UsrClient"), "UsrState": ("Lookup", "UsrOrderState"),
                     "UsrNumber": ("ShortText", None), "UsrTotal": ("Integer", None), "UsrDue": ("DateTime", None),
                     "UsrActivity": ("Lookup", "Activity")},
        "UsrOrderItem": {"UsrOrder": ("Lookup", "UsrOrder"), "UsrDone": ("Boolean", None)},
        "UsrClient": {"UsrRegion": ("ShortText", None)},
        "Activity": {"Title": ("ShortText", None), "Owner": ("Lookup", "Contact")},
    }
    rows = {name.lower(): (f"5d2a1c3e-0000-4000-8000-00000000000{i}", name) for i, name in enumerate(("Open", "Paid", "Closed"), 1)}

    def items(text, root="UsrOrder"):
        built = build(root, text, columns.get, lambda value: encode(value, FakeNames()),
                              lambda schema, value: rows[value.lower()])
        return list(filters.load(built)["items"].values())

    listed, negated = items("UsrState in (Open, paid) and UsrState not in (Closed)")
    assert (listed["filterType"], listed["comparisonType"], negated["comparisonType"]) == (4, 3, 4)
    assert [r["parameter"]["value"]["Id"] for r in listed["rightExpressions"]] == [rows[k][0] for k in ("open", "paid")]
    exists, = items("exists UsrOrderItem where UsrOrderItem.UsrOrder = Id and UsrOrderItem.UsrDone = false")
    assert (exists["filterType"], exists["comparisonType"]) == (5, 15)
    assert items("not exists UsrOrderItem where (UsrOrderItem.UsrOrder = Id) and UsrNumber = A")[0]["comparisonType"] == 16
    title, owner = items("UsrActivity.Title = Call and UsrActivity.Owner is not null")
    assert title["leftExpression"]["columnPath"] == "UsrActivity.Title" and owner["referenceSchemaName"] == "Contact"
    region, = items("UsrOrder.UsrClient.UsrRegion = {Parameter:Region}", "UsrOrderItem")
    assert region["rightExpression"]["parameter"]["dataValueType"] == 26
    param, date = items("UsrDue >= {Parameter:From} and UsrDue < 2026-01-31 (date only)")
    assert date["trimDateTimeParameterToDate"] and not param["trimDateTimeParameterToDate"]
    operators = items('UsrTotal > 5 and UsrNumber contains x and UsrNumber starts with y and UsrNumber ends with "a, b" and '
                      "UsrDue between 2026-01-01T00:00:00.000 and 2026-02-01T10:30:00.000")
    assert [(i["filterType"], i["comparisonType"]) for i in operators] == [(1, 7), (1, 11), (1, 9), (1, 13), (3, 0)]


def test_column_suggestions():
    assert str(unknown_column("UsrOrder", "UsrClinet", ["UsrClient"])) == "UsrOrder has no column UsrClinet: did you mean UsrClient"
    assert str(unknown_column("UsrOrder", "X", [], hint=" (missing)")) == "UsrOrder has no column X (missing)"


def test_mask_regex_division_and_template():
    assert mask('a = /[{"]/g; b = c / 2;') == 'a = /    /g; b = c / 2;'
    assert mask("x = `a{${b}`;\n// }") == "x = `      `;\n    "


def test_mask_template_over_two_lines():
    assert mask("x = `a{\nb}`;\n}") == "x = `  \n  `;\n}"


def test_a_disabled_condition_is_built_disabled():
    text = "UsrA = x (disabled) and UsrB = y"
    built = build("UsrOrder", text, {"UsrA": ("ShortText", None), "UsrB": ("ShortText", None)})
    for form in ("serializedFilterEditData", "dataSourceFilters"):  # the designer reads the first, the server the second
        assert [item["isEnabled"] for item in json.loads(json.loads(built)[form])["items"].values()] == [False, True], form
    assert filters.summarize(filters.load(built)) == "UsrOrder where " + text


def test_a_disabled_exists_is_written_but_not_read_back():
    # a defect of today's grammar, pinned: the text form of a stored filter that parse_filter refuses
    tree = filters.parse_filter("exists UsrOrderItem where (UsrOrderItem.UsrOrder = Id)")
    text = filters.filter_text(filters.Group((replace(tree.items[0], enabled=False),)))
    assert text == "exists UsrOrderItem where (UsrOrderItem.UsrOrder = Id) (disabled)"
    try:
        filters.parse_filter(text)
    except ValueError as error:
        assert "expected and, or, ; or )" in str(error)
    else:
        raise AssertionError("a disabled exists is read now: turn this test into a round trip")


def test_exists_with_a_link_to_another_object_is_refused():
    columns = {"UsrOrder": {}, "Contact": {"City": ("Lookup", "City")}}
    try:
        build("UsrOrder", "exists Contact where (Contact.City = Id)", columns.get)
    except KeyError as error:
        assert "Contact.City leads to City, not to UsrOrder" in str(error)
    else:
        raise AssertionError("a link to City accepted for UsrOrder")


def test_mask_doubled_quote_in_a_verbatim_string():
    assert mask('x = @"a""{b}"; }') == 'x = "       "; }'


def test_the_caller_gives_the_identifiers_in_the_order_of_the_text():
    built = json.loads(json.loads(build("UsrOrder", "UsrA = x and (UsrA = y or UsrA = z)", {"UsrA": ("ShortText", None)}))["dataSourceFilters"])
    assert list(built["items"]) == ["id-1", "id-2"] and list(built["items"]["id-2"]["items"]) == ["id-3", "id-4"]


COLUMNS = {
    "UsrOrder": {"UsrNumber": ("ShortText", None), "UsrState": ("Lookup", "UsrOrderState"), "UsrDue": ("DateTime", None), "UsrPaid": ("Boolean", None)},
    "UsrOrderItem": {"UsrOrder": ("Lookup", "UsrOrder"), "UsrDone": ("Boolean", None)},
}


def refused(error, words, act):
    try:
        found = act()
    except error as stop:
        assert words in str(stop), stop
    else:
        raise AssertionError(found)


def test_a_lookup_value_nobody_knows_is_refused_and_never_written_as_its_caption():
    refused(KeyError, "no row 'Gone' in the data bindings of UsrOrderState", lambda: build("UsrOrder", "UsrState = Gone", COLUMNS.get, lookup=lambda schema, value: None))


def test_a_path_goes_on_through_lookups_only():
    refused(KeyError, "UsrNumber.Name: UsrOrder.UsrNumber is not a lookup, the path cannot go on", lambda: build("UsrOrder", "UsrNumber.Name = A", COLUMNS.get))
    refused(KeyError, "UsrOrderItem.UsrDone is not a lookup", lambda: build("UsrOrder", "exists UsrOrderItem where (UsrOrderItem.UsrDone = Id)", COLUMNS.get))


def test_an_unreadable_filter_is_not_an_empty_one():
    for raw in ('{"items": ', json.dumps({"className": "Terrasoft.FilterGroup", "serializedFilterEditData": '{"items": '})):
        assert filters.load(raw) == {"raw": raw}
        assert filters.summarize(filters.load(raw), "UsrOrder") == f"(unreadable filter: {raw[:60]})"
    assert filters.load("") is None and filters.summarize(None) == "every record"


def test_an_in_list_without_a_value_is_refused():
    for text in ("UsrState in ()", "UsrState not in ( , )"):
        refused(ValueError, "an in list needs a value", lambda: filters.parse_filter(text))


def test_a_wrong_date_is_refused_and_a_right_one_written_in_full():
    refused(ValueError, "'31.01.2026' is neither an ISO date", lambda: build("UsrOrder", "UsrDue > 31.01.2026", COLUMNS.get))
    due, = filters.load(build("UsrOrder", "UsrDue > 2026-01-31", COLUMNS.get))["items"].values()
    assert due["rightExpression"]["parameter"]["value"] == '"2026-01-31T00:00:00.000"'


def test_a_boolean_is_a_boolean_in_both_forms():
    for word, value in {"true": True, "Yes": True, "1": True, "false": False, "no": False, "0": False}.items():
        built = json.loads(build("UsrOrder", f"UsrPaid = {word}", COLUMNS.get))
        for form in ("serializedFilterEditData", "dataSourceFilters"):
            item, = json.loads(built[form])["items"].values()
            assert item["rightExpression"]["parameter"]["value"] is value, (word, form)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
