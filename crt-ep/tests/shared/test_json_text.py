import json

from crt_ep.shared.json_text import open_brackets, render_json, repeated_keys


def changed(source: str, change) -> str:
    value = json.loads(source)
    change(value)
    return render_json(value, source)


def test_the_usual_form_without_a_source():
    value = {"A": [1, 2.5, None, True], "B": {}, "C": [], "D": "\u0416 / \"x\"", "E": "/Date(5)/"}
    assert render_json(value) == json.dumps(value, indent=2, ensure_ascii=False).replace("/Date(5)/", "\\/Date(5)\\/")
    assert render_json(["a", {"b": 1}], compact=True) == '["a",{"b":1}]'


def test_spelling_stays_at_its_place():
    source = '{\n  "\\u0041": "A\\/B",\n  "B": "A/B",\n  "Rate": 0.00,\n  "Zero": 0.0,\n  "Hundred": 1e2,\n  "No": false,\n  "None": 0,\n  "D": "\\/Date(5+0200)\\/",\n  "P": "/Date(5)/"\n}'
    assert render_json(json.loads(source), source) == source  # one value in two spellings, each where it was
    assert changed(source, lambda v: v.update(B="new", Zero=1.5)) == source.replace('"B": "A/B"', '"B": "new"').replace('"Zero": 0.0', '"Zero": 1.5')
    assert '"Zero": 0.0,' in changed(source.replace('"Zero": 0.0', '"Zero": 7'), lambda v: v.update(Zero=0.0))  # nothing bleeds from Rate
    assert '"No": 0,' in changed(source, lambda v: v.update(No=0))  # 0 is not false


def test_spelling_follows_the_members_of_a_list():
    row = '    {{\n      "Id": {0},\n      "Rate": {1}\n    }}'
    rows = [row.format(1, "0.00"), row.format(2, "1.50"), row.format(3, "2.50")]
    text = lambda *kept: '{\n  "Rows": [\n' + ",\n".join(kept) + "\n  ]\n}"
    source = text(*rows)
    assert changed(source, lambda v: v["Rows"].pop(0)) == text(*rows[1:])
    assert changed(source, lambda v: v["Rows"].reverse()) == text(*rows[::-1])
    assert changed(source, lambda v: v["Rows"].insert(0, {"Id": 9, "Rate": 3.0})) == text(row.format(9, "3.0"), *rows)

    def edit_and_remove(value):
        value["Rows"][2]["Id"] = 7
        del value["Rows"][0]
    assert changed(source, edit_and_remove) == text(rows[1], row.format(7, "2.50"))


def test_layout_of_the_source():
    assert changed('{\n\t"A": {\n\t\t"C": 1\n\t}\n}\n', lambda v: v.update(B=2)) == '{\n\t"A": {\n\t\t"C": 1\n\t},\n\t"B": 2\n}\n'
    assert changed('{ "A": [1,2],\n    "C": {} }', lambda v: v.update(B=1)) == '{\n    "A": [\n        1,\n        2\n    ],\n    "C": {},\n    "B": 1\n}'


def test_line_ends_inside_a_string_are_data():
    source = '{\n  "CH1": "a;\\r\\nb;\\nc;"\n}'
    assert changed(source, lambda v: v.update(B=1)) == '{\n  "CH1": "a;\\r\\nb;\\nc;",\n  "B": 1\n}'


def test_open_brackets_outside_the_strings():
    cases = {"": 0, '{"A": [1, {': 3, '{"A": [1]}': 0, "}]": -2, '{"A": "{[\\"{"': 1}
    assert {text: open_brackets(text) for text in cases} == cases


def test_repeated_keys():
    assert repeated_keys('{"A": 1, "B": {"C": 1, "C": 2}, "D": [{"A": 1}]}') == ["C"] and repeated_keys('{"A": {"A": 1}}') == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
