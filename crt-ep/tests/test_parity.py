"""Checks for the parity runner, on planted case files:  python tests/test_parity.py"""

import subprocess
import sys
import tempfile
from pathlib import Path

RUN = Path(__file__).resolve().parents[1] / "parity" / "run.py"


def run(text):
    """(exit code, output) of a case file with this text."""
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "case_x.py"
        path.write_text("from run import Case\n" + text, encoding="utf-8")
        done = subprocess.run([sys.executable, str(RUN), str(path)], capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout + done.stderr


def test_equal_bytes_pass_and_prints_do_not_mix_in():
    code, out = run("def new():\n    print('noise')\n    return b'a\\r\\n'\nCASES = [Case('same', lambda: b'a\\r\\n', new)]\n")
    assert code == 0 and "ok    same" in out and "parity: ok 1, fail 0" in out, out


def test_a_planted_difference_fails_and_is_shown():
    code, out = run("CASES = [Case('one', lambda: b'x', lambda: b'x'), Case('two', lambda: b'a\\nbc', lambda: b'a\\nbd')]\n")
    assert code == 1 and "FAIL  two: first difference at byte 3, line 2" in out and "b'a\\nbc'" in out and "b'a\\nbd'" in out, out
    code, out = run("CASES = [Case('line end', lambda: b'a\\r\\n', lambda: b'a\\n')]\n")
    assert code == 1 and "byte 1," in out, out
    code, out = run("CASES = [Case('shorter', lambda: b'ab', lambda: b'a')]\n")
    assert code == 1 and "byte 1," in out and "current 2 bytes, new 1" in out, out


def test_facts_compare_in_place_of_the_bytes():
    facts = "def facts(a, b):\n    return '' if sorted(a) == sorted(b) else 'other letters'\n"
    code, out = run(facts + "CASES = [Case('order', lambda: b'ab', lambda: b'ba', facts)]\n")
    assert code == 0, out
    code, out = run(facts + "CASES = [Case('order', lambda: b'ab', lambda: b'bc', facts)]\n")
    assert code == 1 and "FAIL  order: other letters" in out, out


def test_only_a_named_rule_removes_a_time():
    sides = "lambda: b'\"built\": \"2026-01-01T00:00:00\"', lambda: b'\"built\": \"2026-01-02T00:00:00\"'"
    assert run(f"CASES = [Case('t', {sides})]\n")[0] == 1
    assert run(f"CASES = [Case('t', {sides}, remove=('index built',))]\n")[0] == 0
    assert run(f"CASES = [Case('t', {sides.replace('built', 'changed')}, remove=('index built',))]\n")[0] == 1
    assert run(f"CASES = [Case('t', {sides}, remove=('no such rule',))]\n")[0] == 1


def test_each_side_has_a_process_and_only_its_own_tree():
    tree = "import importlib.util, os\ndef tree(name):\n    return lambda: str(importlib.util.find_spec(name) is not None).encode()\n"
    assert run(tree + "CASES = [Case('a', tree('creatio_schemas'), lambda: b'True'), Case('b', lambda: b'True', tree('crt_ep')),\n"
                      "         Case('c', lambda: b'False', tree('creatio_schemas'))]\n")[0] == 0
    assert run(tree + "CASES = [Case('a bridged case has both', lambda: b'True', tree('creatio_schemas'), bridged=True),\n"
                      "         Case('its own first', lambda: b'True', lambda: str('crt-ep' in __import__('sys').path[1]).encode(), bridged=True),\n"
                      "         Case('its current side does not', lambda: tree('crt_ep')(), lambda: b'False', bridged=True)]\n")[0] == 0
    code, out = run("import os\nCASES = [Case('process', lambda: b'%d' % os.getpid(), lambda: b'%d' % os.getpid())]\n")
    assert code == 1, out


def test_a_side_that_fails_and_two_cases_of_one_name():
    code, out = run("def new():\n    raise KeyError('lost')\nCASES = [Case('x', lambda: b'', new), Case('y', lambda: b'', lambda: 'text')]\n")
    assert code == 1 and "the new side failed" in out and "KeyError: 'lost'" in out and "fail 2" in out, out
    code, out = run("CASES = [Case('x', lambda: b'', lambda: b''), Case('x', lambda: b'', lambda: b'')]\n")
    assert code == 1 and "two cases have one name" in out, out


def test_a_broken_case_does_not_stop_the_next():
    one = "lambda: b'', lambda: b''"
    code, out = run(f"def facts(a, b):\n    raise ValueError('lost')\nCASES = [Case('a', {one}, remove=('unknown',)), Case('b', {one}, facts), Case('c', {one})]\n")
    assert code == 1 and "FAIL  a: KeyError: 'unknown'" in out and "FAIL  b: ValueError: lost" in out and "ok    c" in out and "ok 1, fail 2" in out, out


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
