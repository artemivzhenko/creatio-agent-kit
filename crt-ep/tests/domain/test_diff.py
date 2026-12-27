import json

from crt_ep.domain.schema.diff import SchemaDiff, parse_diff, path_of


def test_diff_picks_the_operation_from_the_parent():
    parent = {"D1": True, "D2": [{"UId": "c1", "A2": "Id", "E6": True}]}
    d = SchemaDiff("= MetaData.Schema.A2 \"X\"")
    d.set(parent, path_of("D10"), True)                    # parent lacks it
    d.set(parent, path_of("D2", ("c1",), "E6"), False)     # parent has another value
    d.delete(parent, path_of("D1"))                        # parent has it
    d.set(parent, path_of("D2", ("c1",), "A2"), "Id")      # equal to the parent: no line
    assert [ln[0] + " " + ln[1] for ln in d.lines[1:]] == ["+ MetaData.Schema.D10", '= MetaData.Schema.D2.["c1"].E6', "- MetaData.Schema.D1"]
    eff = d.apply(parent).schema
    assert eff["D10"] is True and "D1" not in eff and eff["D2"][0]["E6"] is False and eff["A2"] == "X"


def test_diff_forms_of_the_platform_files():
    column = '{\n  "UId": "u1",\n  "A2": "UsrCode"\n}'
    # an operation line written before the value's last `}`, and a blank last line: both read as the platform means them
    text = '+ MetaData.Schema.D2 {\r\n  "UId": "u1",\r\n~ MetaData.Schema.D2 [order]\r\n  "A2": "UsrCode"\r\n}\r\n= MetaData.Schema.A2 "UsrX"\r\n\r\n'
    assert parse_diff(text) == [("+", "MetaData.Schema.D2", column), ("~", "MetaData.Schema.D2", "[order]"), ("=", "MetaData.Schema.A2", '"UsrX"')]
    assert parse_diff(text.replace("\r\n", "\n")) == parse_diff(text)  # an LF file reads the same
    assert json.loads(parse_diff(text)[0][2]) == {"UId": "u1", "A2": "UsrCode"}
    assert parse_diff('+ MetaData.Schema.D2 {"A2": "a{b"}\r\n- MetaData.Schema.D2 x') == [("+", "MetaData.Schema.D2", '{"A2": "a{b"}'), ("-", "MetaData.Schema.D2", "x")]  # braces in strings


def test_unresolved_order_and_missing_parent():
    diff = SchemaDiff('= MetaData.Schema.D2.["5d2a1c3e-0000-4000-8000-000000000001"].E16 true\r\n'
                      '+ MetaData.Schema.D2 {"UId": "5d2a1c3e-0000-4000-8000-000000000002", "A2": "UsrNote"}\r\n'
                      '~ MetaData.Schema.D2 ["5d2a1c3e-0000-4000-8000-000000000002"]\r\n'
                      '= MetaData.Schema.EG1 {"UId": "5d2a1c3e-0000-4000-8000-000000000003"}\r\n'
                      '~ MetaData.Schema.EG1 ["x"]\r\n')  # an order line over an object: unresolved, not an AttributeError
    schema, unresolved = diff.apply({})
    assert schema["D2"] == [{"UId": "5d2a1c3e-0000-4000-8000-000000000002", "A2": "UsrNote"}], schema
    assert unresolved == ['MetaData.Schema.D2.["5d2a1c3e-0000-4000-8000-000000000001"].E16', "MetaData.Schema.EG1"], unresolved


def test_a_new_object_with_a_uid_is_the_first_item_of_a_list_except_under_four_keys():
    item = {"UId": "u1"}
    for key, expected in {"D2": [item], "D36": item, "D35": item, "D20": item, "EG1": item}.items():
        assert SchemaDiff(f"+ MetaData.Schema.{key} {json.dumps(item)}").apply({}) == ({key: expected}, []), key


def test_a_line_over_the_wrong_container_is_unresolved():
    parent = {"D2": [{"UId": "c1", "A2": "Id"}], "A": {"B": 1}, "S": "text", "L": ["b", "a"]}
    for line in ("= MetaData.Schema.D2.E16 1", "- MetaData.Schema.D2.E16", "~ MetaData.Schema.D2.E16 []", "= MetaData.Schema.D2.E16.F 1", "= MetaData.Schema.S.T.F 1",
                 '+ MetaData.Schema.A.["u"] {"UId": "u"}', '= MetaData.Schema.D2.["c1"] 5', "~ MetaData.Schema.D2", '~ MetaData.Schema.D2 "c1"', '~ MetaData.Schema.A ["c1"]', "= MetaData.Schema {}",
                 '~ MetaData.Schema.D2.["c1"] ["a"]', '~ MetaData.Schema.NEW.["c1"] ["a"]'):
        assert SchemaDiff(line).apply(parent) == (parent, [line.split(" ")[1]]), line
    assert SchemaDiff('~ MetaData.Schema.L ["a"]').apply(parent) == (parent, [])  # items without a UId keep their order


def test_apply_leaves_the_parent_as_it_was():
    parent = {"D1": True, "D2": [{"UId": "c1", "A2": "Id"}, {"UId": "c2", "A2": "UsrNote"}]}
    before = json.dumps(parent)
    effective = SchemaDiff('= MetaData.Schema.D1 false\n= MetaData.Schema.D2.["c1"].A2 "UsrCode"\n- MetaData.Schema.D2.["c2"]').apply(parent).schema
    assert effective == {"D1": False, "D2": [{"UId": "c1", "A2": "UsrCode"}]}
    assert json.dumps(parent) == before  # the next layer is compared with this same parent


def test_items_added_edited_in_place_and_removed():
    columns = "MetaData.Schema.D2"
    diff = SchemaDiff(f'+ {columns} {{"UId": "c1", "A2": "UsrCode"}}\n~ {columns} ["c0","c1"]')
    diff.add_item(columns, {"UId": "c2", "A2": "UsrNote"})  # before the order line, and last in the order
    assert [(ln[0], ln[3]) for ln in diff.lines[1:]] == [("+", {"UId": "c2", "A2": "UsrNote"}), ("~", ["c0", "c1", "c2"])]
    diff.added_items(columns)[0]["A2"] = "UsrNumber"  # a live dict: the edit reaches the text
    written = SchemaDiff(diff.render())
    assert [item["A2"] for item in written.added_items(columns)] == ["UsrNumber", "UsrNote"]
    diff.put("=", path_of("D2", ("c1",), "E6"), True)
    diff.remove_item(columns, "c1")  # the item, the line about it and its place in the order
    assert [(ln[0], ln[1], ln[3]) for ln in SchemaDiff(diff.render()).lines] == [("+", columns, {"UId": "c2", "A2": "UsrNote"}), ("~", columns, ["c0", "c2"])]


def test_apply_changes_the_diff_no_more_than_the_parent():
    diff = SchemaDiff('+ MetaData.Schema.D2 {"UId": "c1", "A2": "UsrCode"}')
    diff.apply({"D2": []}).schema["D2"][0]["A2"] = "UsrNote"
    assert diff.render() == '+ MetaData.Schema.D2 {"UId": "c1", "A2": "UsrCode"}' and vars(diff).keys() == {"lines"}


def test_an_edited_item_keeps_the_spelling_of_its_other_keys():
    text = '+ MetaData.Schema.D2 {\n  "UId": "c1",\n  "S9": "\\/Date(1)\\/",\n  "Rate": 0.00\n}\n= MetaData.Schema.A2 "X\\/Y"'
    diff = SchemaDiff(text)
    diff.added_items("MetaData.Schema.D2")[0]["UId"] = "c2"
    assert diff.render() == text.replace("c1", "c2")


def test_the_order_of_keys_alone_is_a_change():
    diff = SchemaDiff('+ MetaData.Schema.D2 {\n  "UId": "c1",\n  "A2": "UsrCode"\n}')
    item = diff.added_items("MetaData.Schema.D2")[0]
    item["UId"] = item.pop("UId")
    assert diff.render() == '+ MetaData.Schema.D2 {\n  "A2": "UsrCode",\n  "UId": "c1"\n}'


def test_a_repeated_key_stays_until_its_item_changes():
    text = '+ MetaData.Schema.D2 {"UId": "c1", "A": 1, "A": 2}'
    diff = SchemaDiff(text)
    diff.put("+", path_of("D10"), True)
    assert diff.render() == text + "\n+ MetaData.Schema.D10 true"
    diff.lines[0][3]["B"] = 1
    try:
        diff.render()
    except ValueError as error:
        assert "'A' stands twice" in str(error)
    else:
        raise AssertionError("one of two values lost")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
