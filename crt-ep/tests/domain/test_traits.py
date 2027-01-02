"""What an object and a process say of themselves, from the text of their metadata."""

import json

from crt_ep.domain.object.traits import traits_of
from crt_ep.domain.process import traits as process

UID = "5d2a1c3e-0000-4000-8000-00000000000A"
OTHER = "5d2a1c3e-0000-4000-8000-00000000000b"
SCRIPT = "Terrasoft.Core.Process.ProcessSchemaScriptTask"


def line(operation, path, value=None):
    return f"{operation} MetaData.Schema.{path}" + ("" if value is None else f" {json.dumps(value)}")


def test_an_object_that_says_only_what_the_database_holds():
    column = {"UId": UID, "A2": "UsrCode", "A3": "x", "A4": "x", "A5": "x", "S2": "x", "S4": "x", "E17": "UsrCodeId", "E18": "Name"}
    made = [line("=", "UId", "x"), line("=", "D8", "x"), line("-", "D1"), line("+", "B7", False), line("=", "D36.BS1", True), line("+", "D20.FA1", False), line("=", "EG1.JC1", []), line("~", "D2", []),
            line("+", "D29", "null"), line("+", f'D2.["{UID}"].E16', False), line("-", f'D2.["{UID}"].E16'), line("-", "EG1.BK29"), line("-", "D20"), line("-", "D20.FA5"), line("=", "EG1.BK4", [])]
    assert traits_of("\n".join(made)) == ([], [], []) and traits_of("\n".join([*made, line("+", "D2", column)])) == (["columns"], [], [])
    full = {**column, "E6": True, "E8": True, "E9": True, "E21": True}
    words = ["columns", "display", "index", "link", "localizable", "primary", "tables", "view", "virtual"]
    assert traits_of("\n".join([line("+", "D2", full), line("+", "D1", True), line("+", "D10", True), line("=", "D4", "x"), line("+", "D3", "x"), line("+", "D6", [1]), line("+", "D30", "UsrRight")])) == (words, [], [])


def test_what_belongs_to_the_application():
    for key, value, word in (("E2", 1, "required"), ("E12", {"FB1": 3, "FB2": UID}, "default"), ("E22", True, "mask"), ("E25", True, "mask"), ("E5", False, "copy"), ("E20", True, "list"), ("E16", True, "change-log"),
                             ("E15", 2, "usage"), ("E19", True, "multiline"), ("E23", True, "sensitive"), ("E99", 1, "key E99")):
        assert traits_of(line("+", "D2", {"UId": UID, key: value}))[0] == sorted(["columns", word]), key
        assert traits_of(line("+", f'D2.["{UID}"].{key}', value))[0] == [word] and traits_of(json.dumps({"MetaData": {"Schema": {"D2": [{key: value}]}}}))[0] == sorted(["columns", word]), key
    for key, word in (("E2", "required"), ("E12", "default"), ("E20", "list"), ("E5", "copy")):  # taken from the parent, or turned off: that is a saying too
        assert traits_of(line("-", f'D2.["{UID}"].{key}'))[0] == traits_of(line("=", f'D2.["{UID}"].{key}') + " null")[0] == [word]
    for key, word in (("D15", "rights"), ("D16", "rights"), ("D17", "rights"), ("D26", "rights"), ("D24", "change-log"), ("D32", "deactivation"), ("D33", "portal"), ("D38", "live-editing"), ("D37", "colour"), ("D21", "owner"), ("D99", "key D99")):
        assert traits_of(line("+", key, True))[0] == [word] and traits_of(line("+", key, False))[0] == [], key
        assert traits_of(line("-", key))[0] == traits_of(line("=", key, False))[0] == [word] if key != "D1" else True, key
    assert traits_of(line("+", "D20.FA4", True))[0] == ["raised"]


def test_one_rule_for_every_way_to_write_it():
    """A tree, a new column, a single value and a value inside one. A key nobody knows is a word, also inside a part that is else of no interest."""
    column = {"UId": UID, "A2": "UsrX", "S4": OTHER, "E2": 1, "E12": {"FB1": 1, "FB2": UID}}
    for text in (json.dumps({"MetaData": {"Schema": {"D2": [column]}}}), line("+", "D2", column), line("+", "D2", [column]), line("+", f'D2.["{UID}"]', column)):
        assert traits_of(text) == (["columns", "default", "required"], [("UsrX", OTHER)], [(OTHER, UID.lower())]), text
    for text in (line("=", f'D2.["{UID}"].E12.FB2', UID), line("=", f'D2.["{UID}"].E12', {"FB1": 1, "FB2": UID})):
        assert traits_of(text) == (["default"], [], [("", UID.lower())]), text  # of an inherited column: which object it looks up is not said here
    assert traits_of(line("=", f'D2.["{UID}"].E12.FB1', 4)).words == ["default"] and traits_of(line("-", f'D2.["{UID}"]')).words == ["columns"]
    for path in ("D36.X", "D20.X", "EG1.X"):
        head, inside = path.split(".")
        assert traits_of(line("+", path, True))[0] == traits_of(line("+", head, {inside: True}))[0] == traits_of(json.dumps({"MetaData": {"Schema": {head: {inside: True}}}}))[0] == [f"key {path}"]
        assert traits_of(line("+", path, False))[0] == []


def test_what_an_inherited_column_looks_up_now():
    """A change of structure, and a lookup; the column has no name here but its UId. So with its type and its name."""
    for operation in "+=":
        assert traits_of(line(operation, f'D2.["{UID}"].S4', OTHER.upper())) == (["link"], [(UID.lower(), OTHER)], [])
    assert traits_of(line("-", f'D2.["{UID}"].S4')) == (["link"], [], []) and traits_of(line("=", f'D2.["{UID}"].E18', "UsrName")).words == ["link"] and traits_of(line("=", f'D2.["{UID}"].S2', "x")).words == ["columns"]
    both = "\n".join([line("=", f'D2.["{UID}"].S4', OTHER), line("+", f'D2.["{UID}"].E12', {"FB1": 1, "FB2": UID})])
    assert traits_of(both).defaults == [(OTHER, UID.lower())]


def test_what_takes_the_place_of_columns_is_not_read():
    for text in (line("=", f'D2.["{UID}"]', {"E2": 0}), line("=", "D2", []), line("=", "D2", [{"UId": UID}]), line("-", "D2"), line("+", "D2", [7]), line("+", "D2", "x"), line("=", "D2.E2", 1), line("=", "D36", 7)):
        assert "unclear" in traits_of(text).words, text


def test_a_new_column_is_what_the_last_line_leaves():
    """Later lines name it by its UId, in any case. What is set and taken away again was never there."""
    new, default = line("+", "D2", {"UId": UID.lower(), "A2": "UsrX", "S4": OTHER}), {"FB1": 1, "FB2": UID}
    at = f'D2.["{UID.upper()}"]'
    whole = traits_of(line("+", "D2", {"UId": UID, "A2": "UsrX", "S4": OTHER, "E12": default}))
    assert whole == (["columns", "default"], [("UsrX", OTHER)], [(OTHER, UID.lower())])
    for lines in ([line("=", f"{at}.E12", default)], [line("+", f"{at}.E12", {"FB1": 1}), line("+", f"{at}.E12.FB2", UID)], [line("+", f"{at}.E12.FB2", UID), line("+", f"{at}.E12.FB1", 1)]):
        assert traits_of("\n".join([new, *lines])) == whole, lines
    bare = (["columns"], [("UsrX", OTHER)], [])
    assert traits_of("\n".join([new, line("+", f"{at}.E12", default), line("-", f"{at}.E12")])) == bare == traits_of("\n".join([new, line("+", f"{at}.E2", 1), line("-", f"{at}.E2")]))
    assert traits_of("\n".join([new, line("-", f"{at}.S4")])) == (["columns"], [], []) and traits_of("\n".join([new, line("-", at)])) == ([], [], [])
    assert traits_of("\n".join([line("+", "D2", {}), line("+", f'D2.["{UID}"].E2', 1)])).words == ["columns", "required"]  # of another one


def test_a_text_that_is_no_metadata():
    rights = line("+", "D17", True)
    for text in ("garbage", "garbage\n" + rights, "[]", "null", "MetaData.Schema.D17 true", '{"MetaData": null}', "{}"):
        assert "unclear" in traits_of(text).words, text
    for text in ("", " \r\n", "\ufeff" + rights, "\n\n" + rights, rights + "\r\n\r\n" + rights):
        assert "unclear" not in traits_of(text).words, text


def test_a_script_that_does_nothing_is_no_event():
    for body, says in (("", False), ("// moved\r\n//a.B();\n return true;", False), ("/* a();\n b(); */", False), ("return true;", False), ("DoIt();", True), ("// x\nvar a = 1;", True), ("return false;", True)):
        nested = {"BK4": [{"BL1": "x", "CK2": [{"BL1": SCRIPT, "CH1": body}]}]}
        for text in (line("+", "EG1.BK4", nested["BK4"][0]), line("=", f'EG1.BK4.["{UID}"].CH1', body), line("=", "EG1", nested), json.dumps({"MetaData": {"Schema": {"EG1": nested}}})):
            assert traits_of(text)[0] == ["events"] * says, (body, text)
    method, body = line("+", "EG1.B1", {"UId": UID, "A3": OTHER}), line("=", f'EG1.B1.["{UID}"].C4', "DoIt();")
    for lines in ([body], [method, body], [method, line("+", f'EG1.B1.["{UID}"].C2', True), body.replace(UID, UID.upper())], [body, line("-", f'EG1.B1.["{UID}"].C4')]):  # whether the platform runs it hangs on what other copies say
        assert traits_of("\n".join(lines))[0] == ["events"], lines


def test_the_records_of_defaults():
    def said(default):
        return traits_of(line("+", "D2", {"UId": UID, "E12": default})).defaults

    assert said({"FB1": 1, "FB2": UID}) == [("", UID.lower())] and said({"FB1": 3, "FB2": UID}) == said({"FB1": 1, "FB2": "x"}) == said({"FB1": 1, "FB2": 7}) == said("x") == []
    for odd in ("", "null", "{", "[]", '{"MetaData": null}', '{"MetaData": {"Schema": {"D2": null}}}', '{"MetaData": {"Schema": {"D2": [null, 7]}}}'):
        try:
            assert traits_of(odd)[1:] == ([], [])
        except ValueError:
            assert odd == "{"


def test_a_process():
    task = json.dumps({"BL1": SCRIPT})
    for written in (json.dumps({"BL1": SCRIPT}, indent=2), f'{{"BL1":"{SCRIPT}, Terrasoft.Core"}}', line("=", f'BK4.["{UID}"].BL1', SCRIPT), line("+", "BK4", {"BL1": "ProcessSchemaScriptTask"})):
        assert process.traits_of(written) == ["script"], written
    for none in ({"A2": "UsrProcessSchemaScriptTask", "BK4": []}, {"BL1": "UsrProcessSchemaScriptTask2"}, {"CH1": '"BL1": "ProcessSchemaScriptTask"'}, {"A2": "b0d3ad9f-7a27-46a3-9483-ed70c26872ae"}):
        assert process.traits_of(json.dumps(none)) == [], none
    assert process.traits_of("") == [] and process.traits_of(task) == ["script"]
    for opens in ("B0D3AD9F-7a27-46a3-9483-ed70c26872ae", "ac2ef13c-30dd-4023-9c04-58f580743b48", "b5936328-09b2-45fd-b763-48d37c265644"):
        assert process.traits_of(task + json.dumps({"J6": opens})) == ["script", "opens-page"]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
