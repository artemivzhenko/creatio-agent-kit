"""The semantic oracle of the index: compare a freshly built store against hand-written expected dependencies.

    python crt-ep/tests/index/test_index_semantic.py            run the semantic oracle
    python crt-ep/tests/index/test_index_semantic.py --stats    print row and finding tables for checkpoint D

A row is a pair of items; which columns the index names is not judged.
Only `reach.py` imports the index; expected dependencies live in `expected/small.json` and `expected/training.json`,
and known findings and outcome counts live in `known_semantic.py`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARITY = HERE.parents[1] / "parity"
for folder in (HERE, PARITY):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import known_semantic as KS  # noqa: E402
import reach  # noqa: E402
import workspace as W  # noqa: E402
from run import TREES  # noqa: E402

EXPECTED_DIR = HERE / "expected"
TRAINING = TREES["current"].parents[4] / "training-ground"

CONFIRMED_REASONS = frozenset({"uid", "metadata", "type"})
UNCONFIRMED_EDGE_VIAS = frozenset({"string", "uncovered"})
STOCK_PARENT_LOOKUPS: dict[str, dict[str, frozenset[str]]] = {
    "BaseEntity": {"Contact": frozenset({"CreatedBy", "ModifiedBy"})},
    "BaseLookup": {"Contact": frozenset({"CreatedBy", "ModifiedBy"})},
}

VALID_VIAS = frozenset({
    "parent", "layer", "lookup", "column", "object", "page", "process", "script", "code", "binding", "text",
})
VALID_SURE = frozenset({"yes", "maybe"})

# Confirmed edge `via` values emitted by the extractors that satisfy each expected semantic `via`.
VIA_COMPAT: dict[str, frozenset[str]] = {
    "parent": frozenset({"parent"}),
    "layer": frozenset({"parent"}),
    "lookup": frozenset({"lookup"}),
    "column": frozenset({"column", "signal", "query", "esq", "data-source", "rule"}),
    "object": frozenset({
        "entity", "data-source", "detail", "signal", "query", "esq", "listener",
        "table", "rule", "read-data", "add-data", "modify-data", "delete-data", "param",
    }),
    "page": frozenset({"target", "detail", "module", "mixin"}),
    "process": frozenset({"sub-process", "step", "user-task"}),
    "binding": frozenset({"binds"}),
}


def load_expected(name: str) -> list[list[str]]:
    """Read and validate one hand-written expected-dependencies JSON file."""
    path = EXPECTED_DIR / f"{name}.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(rows, list) and rows, f"{path}: expected non-empty JSON list"
    for idx, row in enumerate(rows):
        assert isinstance(row, list) and len(row) == 5, f"{path}[{idx}]: expected 5-element list, got {row!r}"
        frm, _to, via, sure, _where = row
        assert all(isinstance(x, str) and x for x in row), f"{path}[{idx}]: empty or non-string field: {row!r}"
        assert via in VALID_VIAS, f"{path}[{idx}]: invalid via {via!r}"
        assert sure in VALID_SURE, f"{path}[{idx}]: invalid sure {sure!r}"
        assert "/" in frm, f"{path}[{idx}]: from must be Package/Item, got {frm!r}"
    assert rows == sorted(rows), f"{path}: rows must be sorted"
    return rows


def _node_label(pkg: str, name: str) -> str:
    """Normalize a store `(package, node)` into `Package/Item`."""
    if name.startswith("Data/"):
        return f"{pkg}/{name[5:]}"
    if name.startswith("Files/"):
        stem = name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return f"{pkg}/{stem}"
    return f"{pkg}/{name}"


def _build_maps(snap: dict) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    """Build UId, base-name, any-name, and file-path lookup maps from store `nodes`."""
    by_uid: dict[str, str] = {}
    base_by_name: dict[str, str] = {}
    any_by_name: dict[str, str] = {}
    by_file_path: dict[str, str] = {}
    for pkg, _kind, name, uid, _caption, summary, _parent, _raw_entry in snap["nodes"]:
        lbl = _node_label(pkg, name)
        if uid:
            by_uid[uid.lower()] = lbl
        if name.startswith("Files/"):
            by_file_path[name.lower()] = lbl
            stem = name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            any_by_name.setdefault(stem.lower(), lbl)
            base_by_name.setdefault(stem.lower(), lbl)
            continue
        bare = name[5:] if name.startswith("Data/") else name
        any_by_name.setdefault(bare.lower(), lbl)
        is_replacing = isinstance(summary, str) and "replacing " in summary
        if not is_replacing:
            base_by_name.setdefault(bare.lower(), lbl)
    return by_uid, base_by_name, any_by_name, by_file_path


def _resolve_edge_target(to_name: str, to_uid: str | None, by_uid: dict[str, str],
                         base_by_name: dict[str, str], any_by_name: dict[str, str]) -> str:
    if to_uid:
        return by_uid.get(to_uid.lower(), to_name)
    key = to_name.lower()
    return base_by_name.get(key) or any_by_name.get(key) or to_name


def _resolve_ref_target(to_name: str, base_by_name: dict[str, str],
                        any_by_name: dict[str, str], by_file_path: dict[str, str]) -> str:
    key = to_name.lower()
    if key in by_file_path:
        return by_file_path[key]
    return base_by_name.get(key) or any_by_name.get(key) or to_name


def _parse_detail(detail: str | list[str] | None) -> list[str]:
    if not detail:
        return []
    if isinstance(detail, str):
        parsed = json.loads(detail)
        return list(parsed) if isinstance(parsed, list) else []
    return list(detail)


def _is_inherited_lookup(frm: str, tgt: str, detail: str | list[str] | None,
                         parents_of: dict[str, list[str]],
                         lookup_cols: dict[tuple[str, str], set[str]]) -> bool:
    """Whether every column of a `lookup` edge on `frm` -> `tgt` comes from an ancestor along `parent` edges."""
    cols = _parse_detail(detail)
    if not cols:
        return False
    inherited: set[str] = set()
    stack = list(parents_of.get(frm, ()))
    seen: set[str] = {frm}
    while stack:
        anc = stack.pop()
        if anc in seen:
            continue
        seen.add(anc)
        inherited |= lookup_cols.get((anc, tgt), set())
        inherited |= STOCK_PARENT_LOOKUPS.get(anc, {}).get(tgt, frozenset())
        stack.extend(parents_of.get(anc, ()))
    return set(cols) <= inherited


def evaluate(ws_name: str, rows: list[list[str]], snap: dict) -> tuple[list[tuple[str, str, str, str]], dict]:
    """Compare expected rows against `snap` (a freshly built store).

    Returns `(findings, stats)` where each finding is `(kind, from_node, to_node, detail)`.
    """
    by_uid, base_by_name, any_by_name, by_file_path = _build_maps(snap)

    edges_by_pair: dict[tuple[str, str], list[tuple]] = {}
    all_edges: list[tuple] = []
    parents_of: dict[str, list[str]] = {}
    lookup_cols: dict[tuple[str, str], set[str]] = {}
    for pkg, node, to_kind, to_name, to_uid, via, ref, detail in snap["edges"]:
        frm = _node_label(pkg, node)
        tgt = _resolve_edge_target(to_name, to_uid, by_uid, base_by_name, any_by_name)
        item = (frm, tgt, to_kind, to_name, to_uid, via, ref, detail)
        all_edges.append(item)
        edges_by_pair.setdefault((frm, tgt), []).append(item)
        if via == "parent":
            parents_of.setdefault(frm, []).append(tgt)
        elif via == "lookup":
            lookup_cols.setdefault((frm, tgt), set()).update(_parse_detail(detail))

    refs_by_pair: dict[tuple[str, str], list[tuple]] = {}
    all_refs: list[tuple] = []
    for pkg, node, to_name, reason in snap["refs"]:
        frm = _node_label(pkg, node)
        tgt = _resolve_ref_target(to_name, base_by_name, any_by_name, by_file_path)
        item = (frm, tgt, to_name, reason)
        all_refs.append(item)
        refs_by_pair.setdefault((frm, tgt), []).append(item)

    exp_pairs_via: dict[tuple[str, str], set[str]] = {}
    by_via_sure: Counter[tuple[str, str]] = Counter()
    for frm, to, via, sure, _where in rows:
        exp_pairs_via.setdefault((frm, to), set()).add(via)
        by_via_sure[(via, sure)] += 1

    yes_outcomes: Counter[str] = Counter()
    findings: list[tuple[str, str, str, str]] = []

    for frm, to, via, sure, _where in rows:
        compat = VIA_COMPAT.get(via, frozenset())
        pair_edges = [e for e in edges_by_pair.get((frm, to), []) if e[5] in compat and e[5] not in UNCONFIRMED_EDGE_VIAS]
        pair_refs = refs_by_pair.get((frm, to), [])
        conf_refs = [r for r in pair_refs if r[3] in CONFIRMED_REASONS]
        unc_refs = [r for r in pair_refs if r[3] not in CONFIRMED_REASONS]
        if pair_edges:
            outcome = "edge"
        elif conf_refs:
            outcome = "confirmed"
        elif unc_refs:
            outcome = "weak"
        else:
            outcome = "missed"

        if sure == "yes":
            yes_outcomes[outcome] += 1
            if outcome == "missed":
                findings.append(("missed", frm, to, via))
            elif outcome == "weak":
                findings.append(("weak", frm, to, f"{via} ({unc_refs[0][3]})"))
        elif outcome in ("edge", "confirmed"):
            findings.append(("overstated", frm, to, f"{via} ({outcome})"))

    # Reverse check: every confirmed edge and every confirmed ref must be explained by at least one expected row.
    for frm, tgt, _to_kind, _to_name, _to_uid, via, _ref, detail in all_edges:
        if via in UNCONFIRMED_EDGE_VIAS:
            continue
        expected_vias = exp_pairs_via.get((frm, tgt), set())
        if not any(via in VIA_COMPAT.get(ev, frozenset()) for ev in expected_vias):
            kind = "inherited" if via == "lookup" and _is_inherited_lookup(frm, tgt, detail, parents_of, lookup_cols) else "invented"
            findings.append((kind, frm, tgt, f"edge:{via}"))

    for frm, tgt, _to_name, reason in all_refs:
        if reason not in CONFIRMED_REASONS:
            continue
        if (frm, tgt) not in exp_pairs_via:
            findings.append(("invented", frm, tgt, f"ref:{reason}"))

    findings = sorted(findings)
    outcomes = {key: yes_outcomes[key] for key in ("edge", "confirmed", "weak", "missed")}
    stats = {
        "workspace": ws_name,
        "total_rows": len(rows),
        "by_via_sure": by_via_sure,
        "outcomes": outcomes,
        "findings": findings,
    }
    return findings, stats


def _build_small_snapshot() -> tuple[dict, Path]:
    """Build `small` in a temporary directory and return `(snapshot, tmp_dir)`."""
    tmp = Path(tempfile.mkdtemp(prefix="crt-ep-sem-small-"))
    ws = W.build_small_workspace(tmp / "ws")
    reach.refresh_workspace(ws, rebuild=True)
    return reach.read_store(reach.store_path(ws), ws), tmp


def _build_training_snapshot() -> tuple[dict, Path] | None:
    """Copy `training-ground/packages` into a temp dir, rebuild, and return `(snapshot, tmp_dir)` or `None`."""
    if not (TRAINING / "packages").is_dir():
        return None
    tmp = Path(tempfile.mkdtemp(prefix="crt-ep-sem-train-"))
    ws = tmp / "ws"
    shutil.copytree(TRAINING / "packages", ws / "packages", ignore=shutil.ignore_patterns(".creatio-index"))
    reach.refresh_workspace(ws, rebuild=True)
    return reach.read_store(reach.store_path(ws), ws), tmp


def _check_against_known(ws_name: str, findings: list[tuple[str, str, str, str]], outcomes: dict[str, int]) -> None:
    known_rows = [row for row in KS.KNOWN if row[0] == ws_name]
    for row in known_rows:
        assert row[6] in KS.CAUSES, f"unknown cause in known_semantic.py: {row}"
        assert row[5] == KS.CAUSES[row[6]][0], f"owner mismatch for cause {row[6]}: {row}"
    assert not [row for row in known_rows if row[1] == "invented"], f"{ws_name}: known_semantic.py must hold 0 invented rows"
    expected_set = Counter((k, frm, to, detail) for _ws, k, frm, to, detail, _owner, _cause in known_rows)
    actual_set = Counter(findings)
    unexpected = list((actual_set - expected_set).elements())
    stale = list((expected_set - actual_set).elements())
    if unexpected or stale:
        lines = [f"semantic oracle mismatch for {ws_name}:"]
        for item in unexpected:
            lines.append(f"  UNEXPECTED {item}")
        for item in stale:
            lines.append(f"  STALE (no longer happens) {item}")
        raise AssertionError("\n".join(lines))
    assert not [f for f in findings if f[0] == "invented"], f"{ws_name}: unexpected invented findings"
    assert outcomes == KS.OUTCOMES[ws_name], f"{ws_name}: outcomes {outcomes} != expected {KS.OUTCOMES[ws_name]}"


def test_expected_lists_format() -> None:
    load_expected("small")
    load_expected("training")


def test_small_semantic() -> dict:
    rows = load_expected("small")
    snap, tmp = _build_small_snapshot()
    try:
        findings, stats = evaluate("small", rows, snap)
        _check_against_known("small", findings, stats["outcomes"])
        return stats
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_training_semantic() -> dict | None:
    rows = load_expected("training")
    built = _build_training_snapshot()
    if built is None:
        print("skipped training semantic oracle: needs training-ground")
        return None
    snap, tmp = built
    try:
        findings, stats = evaluate("training", rows, snap)
        _check_against_known("training", findings, stats["outcomes"])
        return stats
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_missing_target_in_find() -> None:
    """Point 6: an edge whose target is gone — holds today's behaviour until T12B marks missing targets."""
    with tempfile.TemporaryDirectory(prefix="crt-ep-sem-gone-", ignore_cleanup_errors=True) as td:
        ws = W.build_small_workspace(Path(td) / "ws")
        reach.refresh_workspace(ws, rebuild=True)
        reader_ans = reach.find_schema(ws, "UsrThirdReader")
        assert "object UsrGhost  query: UsrCode?  [name]" in reader_ans, reader_ans
        assert "not in workspace" not in reader_ans.lower() and "missing" not in reader_ans.lower(), reader_ans
        ghost_ans = reach.find_schema(ws, "UsrGhost")
        assert ghost_ans.startswith("no schema named UsrGhost"), ghost_ans

        W.delete_schema(ws / "packages" / "UsrBase", "UsrStatus")
        reach.refresh_workspace(ws, rebuild=True)
        order_ans = reach.find_schema(ws, "UsrOrder")
        status_uid = W.uid("schema:UsrBase:UsrStatus")
        assert f"object {status_uid}  lookup: UsrStatus" in order_ans, order_ans
        assert "gone" not in order_ans.lower() and "not in workspace" not in order_ans.lower(), order_ans
        gone_ans = reach.find_schema(ws, "UsrStatus")
        assert gone_ans.startswith("no schema named UsrStatus"), gone_ans


def test_checker_catches_all_five_kinds_stale_and_lost_edge() -> None:
    """Self-test: `evaluate` reports missed, weak, invented, overstated, and inherited, ignores unlisted uncertain mentions; `_check_against_known` fails on unexpected, stale, and shifted outcomes."""
    snap = {
        "nodes": [
            ["UsrP", "object", "UsrA", "5d2a1c3e-0000-4000-8000-000000000001", "", "1 columns (1 own)", "BaseEntity", "{}"],
            ["UsrP", "object", "UsrB", "5d2a1c3e-0000-4000-8000-000000000002", "", "1 columns (1 own)", "BaseEntity", "{}"],
            ["UsrP", "object", "UsrC", "5d2a1c3e-0000-4000-8000-000000000003", "", "1 columns (1 own)", "BaseEntity", "{}"],
            ["UsrP", "object", "UsrD", "5d2a1c3e-0000-4000-8000-000000000004", "", "1 columns (1 own)", "BaseEntity", "{}"],
        ],
        "edges": [
            ["UsrP", "UsrA", "object", "BaseEntity", "1bab9dcf-17d5-49f8-9536-8e0064f1dce0", "parent", "uid", None],
            ["UsrP", "UsrA", "object", "Contact", "16be3651-8fe2-4159-8dd0-a803d4683dd3", "lookup", "uid", '["CreatedBy", "ModifiedBy"]'],
            ["UsrP", "UsrA", "object", "UsrC", "5d2a1c3e-0000-4000-8000-000000000003", "lookup", "uid", '["UsrOwnCol"]'],
        ],
        "refs": [
            ["UsrP", "UsrA", "UsrB", "literal"],   # weak for yes row
            ["UsrP", "UsrA", "UsrD", "uid"],       # overstated for maybe row
            ["UsrP", "UsrB", "UsrC", "text"],      # uncertain mention in no row -> no finding
        ],
    }
    rows = [
        ["UsrP/UsrA", "BaseEntity", "parent", "yes", "present parent"],   # edge
        ["UsrP/UsrA", "UsrP/UsrB", "object", "yes", "only literal"],      # weak
        ["UsrP/UsrA", "UsrP/UsrD", "text", "maybe", "confirmed uid"],     # overstated
        ["UsrP/UsrB", "BaseEntity", "parent", "yes", "missing parent"],   # missed
    ]
    findings, stats = evaluate("synthetic", rows, snap)
    assert findings == [
        ("inherited", "UsrP/UsrA", "Contact", "edge:lookup"),
        ("invented", "UsrP/UsrA", "UsrP/UsrC", "edge:lookup"),
        ("missed", "UsrP/UsrB", "BaseEntity", "parent"),
        ("overstated", "UsrP/UsrA", "UsrP/UsrD", "text (confirmed)"),
        ("weak", "UsrP/UsrA", "UsrP/UsrB", "object (literal)"),
    ], findings
    assert stats["outcomes"] == {"edge": 1, "confirmed": 0, "weak": 1, "missed": 1}, stats["outcomes"]

    # Unexpected finding, stale known entry, and shifted outcome (edge -> confirmed) must all fail.
    small_known = [(k, frm, to, d) for ws, k, frm, to, d, _o, _c in KS.KNOWN if ws == "small"]
    shifted = {**KS.OUTCOMES["small"], "edge": KS.OUTCOMES["small"]["edge"] - 1, "confirmed": KS.OUTCOMES["small"]["confirmed"] + 1}
    for bad_findings, bad_outcomes in ((findings, KS.OUTCOMES["small"]), ([], KS.OUTCOMES["small"]), (small_known, shifted)):
        try:
            _check_against_known("small", bad_findings, bad_outcomes)
        except AssertionError:
            pass
        else:
            raise AssertionError(f"_check_against_known should have failed for {(bad_findings, bad_outcomes)!r}")


def _print_stats(all_stats: list[dict]) -> None:
    known_by_ws = {ws: [r for r in KS.KNOWN if r[0] == ws] for ws in ("small", "training")}
    for st in all_stats:
        ws = st["workspace"]
        print(f"\n=== {ws} ({st['total_rows']} rows) ===")
        print("  by via and sure:")
        for via in sorted(VALID_VIAS):
            y = st["by_via_sure"][(via, "yes")]
            m = st["by_via_sure"][(via, "maybe")]
            if y or m:
                print(f"    {via:<10} yes={y:<3} maybe={m}")
        o = st["outcomes"]
        print(f"  yes ({sum(o.values())}): edge={o['edge']}, confirmed={o['confirmed']}, weak={o['weak']}, missed={o['missed']}")
        by_kind = Counter(f[0] for f in st["findings"])
        print(f"  findings ({len(st['findings'])}): {dict(sorted(by_kind.items()))}")
        by_cause = Counter((r[6], r[5], r[1]) for r in known_by_ws[ws])
        print("  findings by cause:")
        for (cause, owner, kind), count in sorted(by_cause.items()):
            print(f"    {cause:<22} ({owner:<7}, {kind:<9}): {count}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Semantic oracle for the crt-ep index.")
    parser.add_argument("--stats", action="store_true", help="Print row and finding tables.")
    args = parser.parse_args(argv)

    if args.stats:
        all_stats = []
        for name, builder in (("small", _build_small_snapshot), ("training", _build_training_snapshot)):
            rows = load_expected(name)
            built = builder()
            if built is None:
                continue
            snap, tmp = built
            try:
                _, st = evaluate(name, rows, snap)
                all_stats.append(st)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        _print_stats(all_stats)
        return 0

    for fn in (
        test_expected_lists_format,
        test_small_semantic,
        test_training_semantic,
        test_missing_target_in_find,
        test_checker_catches_all_five_kinds_stale_and_lost_edge,
    ):
        fn()
        print("ok", fn.__name__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
