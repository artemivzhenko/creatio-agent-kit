"""Known differences between an incremental index refresh and a full rebuild.

Each entry in `KNOWN` is `(scenario, process, table, fact, card, cause)` where `process` is
`"both"`, `"server"`, or `"cli"`, and `card` stands with `cause` (from `CAUSES`).

`M3` to `M14` are the numbers of the review that found them first; the others were found by the judge. "Repaired" means that no line has the cause any more.
The lines are written by `test_index_oracle.py --dump --write`, not by hand.
"""

from __future__ import annotations

CAUSES: dict[str, tuple[str, str]] = {
    "M8": ("T05B", "The last package of a workspace went: the folder is no workspace any more, so no call reaches the store. Its rows go with the first call for the workspace once it has a package again."),
    "fast-stat": ("T08", "An edit that keeps file size and mtime is skipped by the fast mode."),
}

KNOWN: list[tuple[str, str, str, str, str, str]] = [
    ('s25_package_arrives_and_goes_including_last', 'both', 'hand', 'last_pkg_goes: store still has rows after last package went (9)', 'T05B', 'M8'),
    ('s25_package_arrives_and_goes_including_last', 'both', 'nodes', 'last_pkg_goes: + UsrSolo/UsrSoloObj {"caption": "Solo object", "columns": {}, "deps": [{"kind": "object", "name": "BaseEntity", "ref": "uid", "uid": "1bab9dcf-17d5-49f8-9536-8e0064f1dce0", "via": "parent"}, {"detail": ["CreatedBy", "ModifiedBy"], "kind": "object", "name": "Contact", "ref": "uid", "uid": "16be3651-8fe2-4159-8dd0-a803d4683dd3", "via": "lookup"}], "files": {"Resources/UsrSoloObj.Entity/resource.en-US.xml": [160, "<mtime>"], "Schemas/UsrSoloObj/descriptor.json": [343, "<mtime>"], "Schemas/UsrSoloObj/metadata.json": [309, "<mtime>"], "Schemas/UsrSoloObj/properties.json": [62, "<mtime>"]}, "identity": ["b4626eb9-d56b-55ff-98f3-994e25a85332", "UsrSoloObj"], "kind": "object", "layer": ["b4626eb9-d56b-55ff-98f3-994e25a85332", "EntitySchemaManager", null], "manager": "EntitySchemaManager", "parent": "BaseEntity", "reasons": {}, "refs": [], "resources": {"cultures": ["en-US"], "keys": 1, "missing": {}}, "summary": "6 columns (0 own), parent BaseEntity", "uid": "b4626eb9-d56b-55ff-98f3-994e25a85332"}', 'T05B', 'M8'),
    ('s25_package_arrives_and_goes_including_last', 'both', 'packages', 'last_pkg_goes: + UsrSolo {"culture": "en-US", "cultures": {"en-US": 1}, "depends_on": [], "depends_on_uids": [], "package": "UsrSolo", "platform": "", "registry": "sql|data|csharp|source|object|process|dcm|user-task|rules|page|classic|service", "uid": "2afe6728-9b74-5b53-b80a-ec56cf7e12aa", "version": "8.2.3"}', 'T05B', 'M8'),
    ('s31_edit_keeping_size_and_time', 'both', 'nodes', 'same_size_and_time: + UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode?"], "kind": "object", "name": "UsrGhost", "ref": "name", "via": "query"}', 'T08', 'fast-stat'),
    ('s31_edit_keeping_size_and_time', 'both', 'nodes', 'same_size_and_time: - UsrThird/Files/cs/UsrThirdReader.cs.deps: {"detail": ["UsrCode"], "kind": "object", "name": "UsrOrder", "ref": "name", "uid": "b86e1248-cc25-518d-af59-75139b1afe32", "via": "query"}', 'T08', 'fast-stat'),
    ('s31_edit_keeping_size_and_time', 'both', 'nodes', 'same_size_and_time: - UsrThird/Files/cs/UsrThirdReader.cs.refs: "UsrOrder"', 'T08', 'fast-stat'),
    ('s31_edit_keeping_size_and_time', 'both', 'nodes', "same_size_and_time: ~ UsrThird/Files/cs/UsrThirdReader.cs.reasons.UsrOrder: inc=<missing> ref='metadata'", 'T08', 'fast-stat'),
]

# Generated sequence findings: (shortest_sequence, process, table, fact, card, cause)
GENERATED_KNOWN: list[tuple[tuple[tuple[str, tuple], ...], str, str, str, str, str]] = [
]

# Stop and concurrency findings: (scenario, process, table, fact, card, cause)
STOP_KNOWN: list[tuple[str, str, str, str, str, str]] = [
]
