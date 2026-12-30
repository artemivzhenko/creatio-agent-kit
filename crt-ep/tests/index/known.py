"""Known differences between an incremental index refresh and a full rebuild.

Each entry in `KNOWN` is `(scenario, process, table, fact, card, cause)` where `process` is
`"both"`, `"server"`, or `"cli"`, and `card` stands with `cause` (from `CAUSES`).

`M3` to `M14` are the numbers of the review that found them first; the others were found by the judge. "Repaired" means that no line has the cause any more.
The lines are written by `test_index_oracle.py --dump --write`, not by hand.
"""

from __future__ import annotations

CAUSES: dict[str, tuple[str, str]] = {
    "M8": ("T05B", "The last package of a workspace went: the folder is no workspace any more, so no call reaches the store. Its rows go with the first call for all packages there are again."),
    "concurrent-create": ("T05C", "Several writers creating one brand-new store at once fail with `database is locked`."),
    "alone": ("T10", "A package that is refreshed alone and has no change of its own is not held against the others."),
    "fast-stat": ("T08", "An edit that keeps file size and mtime is skipped by the fast mode."),
}

KNOWN: list[tuple[str, str, str, str, str, str]] = [
    ('s25_package_arrives_and_goes_including_last', 'both', 'hand', 'last_pkg_goes: store still has rows after last package went (9)', 'T05B', 'M8'),
    ('s25_package_arrives_and_goes_including_last', 'both', 'nodes', 'last_pkg_goes: + UsrSolo/UsrSoloObj {"caption": "Solo object", "columns": {}, "deps": [{"kind": "object", "name": "BaseEntity", "ref": "uid", "uid": "1bab9dcf-17d5-49f8-9536-8e0064f1dce0", "via": "parent"}, {"detail": ["CreatedBy", "ModifiedBy"], "kind": "object", "name": "Contact", "ref": "uid", "uid": "16be3651-8fe2-4159-8dd0-a803d4683dd3", "via": "lookup"}], "files": {"Resources/UsrSoloObj.Entity/resource.en-US.xml": [160, "<mtime>"], "Schemas/UsrSoloObj/descriptor.json": [343, "<mtime>"], "Schemas/UsrSoloObj/metadata.json": [309, "<mtime>"], "Schemas/UsrSoloObj/properties.json": [62, "<mtime>"]}, "kind": "object", "manager": "EntitySchemaManager", "parent": "BaseEntity", "refs": [], "resources": {"cultures": ["en-US"], "keys": 1, "missing": {}}, "summary": "6 columns (0 own), parent BaseEntity", "uid": "b4626eb9-d56b-55ff-98f3-994e25a85332"}', 'T05B', 'M8'),
    ('s25_package_arrives_and_goes_including_last', 'both', 'packages', 'last_pkg_goes: + UsrSolo {"culture": "en-US", "cultures": {"en-US": 1}, "depends_on": [], "format": 9, "package": "UsrSolo", "platform": "", "registry": "sql|data|csharp|source|object|process|dcm|user-task|rules|page|classic|service", "version": "8.2.3"}', 'T05B', 'M8'),
    ('s31_edit_keeping_size_and_time', 'both', 'nodes', 'same_size_and_time: + UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode?"], "kind": "object", "name": "UsrGhost", "ref": "name", "via": "query"}', 'T08', 'fast-stat'),
    ('s31_edit_keeping_size_and_time', 'both', 'nodes', 'same_size_and_time: - UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode"], "kind": "object", "name": "UsrOrder", "ref": "name", "uid": "b86e1248-cc25-518d-af59-75139b1afe32", "via": "query"}', 'T08', 'fast-stat'),
    ('s31_edit_keeping_size_and_time', 'both', 'nodes', 'same_size_and_time: - UsrThird/Files/cs/UsrThirdReader.cs.refs: "UsrOrder"', 'T08', 'fast-stat'),
    ('s36_one_package_alone_after_its_base_changed', 'both', 'nodes', 'alone: + UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode", "UsrChildCol"], "kind": "object", "name": "UsrOrderChild", "ref": "name", "uid": "ba37b308-1b2f-5b11-b6b7-9ff0169c08c6", "via": "query"}', 'T10', 'alone'),
    ('s36_one_package_alone_after_its_base_changed', 'both', 'nodes', 'alone: + UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode", "UsrLeafCol"], "kind": "object", "name": "UsrOrderLeaf", "ref": "name", "uid": "34befa2c-0f81-56ee-947e-805ecd450ab0", "via": "query"}', 'T10', 'alone'),
    ('s36_one_package_alone_after_its_base_changed', 'both', 'nodes', 'alone: - UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode?", "UsrChildCol"], "kind": "object", "name": "UsrOrderChild", "ref": "name", "uid": "ba37b308-1b2f-5b11-b6b7-9ff0169c08c6", "via": "query"}', 'T10', 'alone'),
    ('s36_one_package_alone_after_its_base_changed', 'both', 'nodes', 'alone: - UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode?", "UsrLeafCol"], "kind": "object", "name": "UsrOrderLeaf", "ref": "name", "uid": "34befa2c-0f81-56ee-947e-805ecd450ab0", "via": "query"}', 'T10', 'alone'),
]

# Generated sequence findings: (shortest_sequence, process, table, fact, card, cause)
GENERATED_KNOWN: list[tuple[tuple[tuple[str, tuple], ...], str, str, str, str, str]] = [
]

# Stop and concurrency findings: (scenario, process, table, fact, card, cause)
STOP_KNOWN: list[tuple[str, str, str, str, str, str]] = [
    ('stop_concurrent_new_store', 'server', 'stop', 'new_store_lock (pragma journal_mode = wal): OperationalError: database is locked', 'T05C', 'concurrent-create'),
]
