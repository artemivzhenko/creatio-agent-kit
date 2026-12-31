"""Known semantic differences between hand-written expectations and a rebuilt store.

Each entry in `KNOWN` is `(workspace, kind, from_node, to_node, detail, owner, cause)` where:
- `workspace` is `"small"` or `"training"`
- `kind` is `"missed"`, `"weak"`, `"invented"`, `"overstated"`, or `"inherited"`
- `owner` is `"block 3"` (a frozen extractor or stage 2 graph limit) or `"crt_ep"` (the index itself)
- `cause` is a key in `CAUSES`

`OUTCOMES` holds the four outcome counts of `yes` rows per workspace (`edge`, `confirmed`, `weak`, `missed`)
so a lost edge that falls back to a `uid` reference still fails the test.
"""

from __future__ import annotations

OUTCOMES: dict[str, dict[str, int]] = {
    "small": {"edge": 20, "confirmed": 1, "weak": 1, "missed": 5},
    "training": {"edge": 90, "confirmed": 7, "weak": 9, "missed": 16},
}

CAUSES: dict[str, tuple[str, str]] = {
    "inherited-lookup": (
        "block 3",
        "True through the parent (a child has the lookups of its parent); no row in the list because a row is written from the item's own files.",
    ),
    "inherited-page-ds": (
        "block 3",
        "The frozen Freedom page extractor only inspects data sources declared on the page itself, not PDS inherited from its parent page.",
    ),
    "layer-column-owner": (
        "block 3",
        "Schema-level edges point to the logical base object UId (or queried child schema) and list column names in detail without linking each column to the replacing layer or ancestor schema that defines it.",
    ),
    "unknown-csharp-type": (
        "block 3",
        "A C# type defined nowhere in the workspace has no entry in the symbol table and no edge from the frozen C# extractor.",
    ),
    "script-task-json": (
        "block 3",
        "Process script task C# code lives in metadata.json; the frozen process extractor emits no C# type edges and symbols.py marks all .json matches as literal.",
    ),
    "csharp-sql-string": (
        "block 3",
        "The frozen C# SQL extractor misses UPDATE with a table alias before SET and comma-separated FROM tables inside verbatim strings; only text search sees the names as literal.",
    ),
    "csharp-sql-raw-table": (
        "block 3",
        "A raw database table created in a C# SQL string has no EntitySchema in any package or stock catalogue, so neither the frozen SQL extractor nor symbols.py records it.",
    ),
    "data-row-uids": (
        "block 3",
        "A stock object named only by its UId in a data.json row value (SysEntitySchemaUId) is not emitted as an edge by the frozen data-binding extractor.",
    ),
    "source-schema-types": (
        "crt_ep",
        "symbols.py extracts declared C# type names only from Files/cs/*.cs and not from SourceCodeSchemaManager schemas (Schemas/<Name>/<Name>.cs), so classes declared inside a source schema under another name are unseen.",
    ),
    "stock-amd-module": (
        "block 3",
        "The frozen Classic UI extractor filters define([...]) modules to workspace ClientUnit schemas and drops stock modules such as ServiceHelper.",
    ),
    "classic-service-call": (
        "block 3",
        "The frozen Classic UI extractor does not parse ServiceHelper.callService(...); only text search sees the service name in .js as literal.",
    ),
    "sql-data-values": (
        "block 3",
        "The frozen SQL extractor only reads table clauses (FROM/JOIN/UPDATE/INTO/USING/ALTER TABLE), not schema names passed as VALUES string literals to SysSchema lookups; symbols.py marks .sql mentions as text.",
    ),
    "sql-dynamic-name": (
        "block 3",
        "Schema names built at runtime by SQL string concatenation (entry.code || 'Page'/'Section'/'Detail') are not statically extracted (nor flagged as uncovered).",
    ),
}

KNOWN: list[tuple[str, str, str, str, str, str, str]] = [
    # small workspace (13 findings: 7 inherited, 5 missed, 1 weak, 0 invented, 0 overstated)
    ("small", "inherited", "UsrBase/UsrOrder", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("small", "inherited", "UsrBase/UsrStatus", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("small", "inherited", "UsrNext/UsrOrderChild", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("small", "inherited", "UsrNext/UsrOrderChild", "UsrBase/UsrStatus", "edge:lookup", "block 3", "inherited-lookup"),
    ("small", "inherited", "UsrThird/UsrOrderLeaf", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("small", "inherited", "UsrThird/UsrOrderLeaf", "UsrBase/UsrOrder", "edge:lookup", "block 3", "inherited-lookup"),
    ("small", "inherited", "UsrThird/UsrOrderLeaf", "UsrBase/UsrStatus", "edge:lookup", "block 3", "inherited-lookup"),
    ("small", "missed", "UsrBase/UsrOrder_FormPage", "UsrBase/UsrOrder", "column", "block 3", "inherited-page-ds"),
    ("small", "missed", "UsrNext/UsrHelperB", "UsrNext/UsrOrder", "column", "block 3", "layer-column-owner"),
    ("small", "missed", "UsrNext/UsrOrder_Process", "UsrNext/UsrOrder", "column", "block 3", "layer-column-owner"),
    ("small", "missed", "UsrThird/UsrThirdReader", "UsrBase/UsrOrder", "column", "block 3", "layer-column-owner"),
    ("small", "missed", "UsrThird/UsrThirdReader", "UsrLateType", "code", "block 3", "unknown-csharp-type"),
    ("small", "weak", "UsrNext/UsrOrder_Process", "UsrBase/UsrHelperA", "code (literal)", "block 3", "script-task-json"),
    # training-ground workspace (33 findings: 8 inherited, 16 missed, 9 weak, 0 invented, 0 overstated)
    ("training", "inherited", "Custom/UsrRentPriceList", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "inherited", "UsrRent/UsrEntity_6275542", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "inherited", "UsrRent/UsrRentAsset", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "inherited", "UsrRent/UsrRentCategory", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "inherited", "UsrRent/UsrRentCondition", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "inherited", "UsrRent/UsrRentLine", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "inherited", "UsrRent/UsrRentStatus", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "inherited", "UsrRentFix/UsrRentWarehouse", "Contact", "edge:lookup", "block 3", "inherited-lookup"),
    ("training", "missed", "Custom/UsrRentPriceSync", "UsrRentJobRun", "object", "block 3", "csharp-sql-raw-table"),
    ("training", "missed", "UsrRent/EntityConnection_84a371beb3084f659b87273c8b15f3d1", "Activity", "object", "block 3", "data-row-uids"),
    ("training", "missed", "UsrRent/UsrRentAvailabilityService", "UsrRent/UsrRentLogic", "code", "crt_ep", "source-schema-types"),
    ("training", "missed", "UsrRent/UsrRentContractEventListener", "UsrRent/UsrRentLogic", "code", "crt_ep", "source-schema-types"),
    ("training", "missed", "UsrRent/UsrRentContractPage", "ServiceHelper", "page", "block 3", "stock-amd-module"),
    ("training", "missed", "UsrRent/UsrRentLineEventListener", "UsrRent/UsrRentLogic", "code", "crt_ep", "source-schema-types"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentAssetPage", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentAssetSection", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentContractPage", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentContractSection", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentInspectionDetail", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentInspectionPage", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentLineDetail", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentLinePage", "page", "block 3", "sql-dynamic-name"),
    ("training", "missed", "UsrRent/UsrRentRecalculateTotals", "UsrRent/UsrRentLogic", "code", "crt_ep", "source-schema-types"),
    ("training", "missed", "UsrRentFix/UsrRentAssetPage", "UsrRentFix/UsrRentAsset", "column", "block 3", "layer-column-owner"),
    ("training", "weak", "Custom/UsrRentPriceSync", "Custom/UsrRentPriceList", "object (literal)", "block 3", "csharp-sql-string"),
    ("training", "weak", "Custom/UsrRentPriceSync", "UsrRent/UsrRentAsset", "object (literal)", "block 3", "csharp-sql-string"),
    ("training", "weak", "Custom/UsrRentPriceSync", "UsrRent/UsrRentContract", "object (literal)", "block 3", "csharp-sql-string"),
    ("training", "weak", "Custom/UsrRentPriceSync", "UsrRent/UsrRentLine", "object (literal)", "block 3", "csharp-sql-string"),
    ("training", "weak", "UsrRent/UsrRentContractPage", "UsrRent/UsrRentAvailabilityService", "code (literal)", "block 3", "classic-service-call"),
    ("training", "weak", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentAsset", "object (text)", "block 3", "sql-data-values"),
    ("training", "weak", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentContract", "object (text)", "block 3", "sql-data-values"),
    ("training", "weak", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentInspection", "object (text)", "block 3", "sql-data-values"),
    ("training", "weak", "UsrRent/UsrRentNavigation", "UsrRent/UsrRentLine", "object (text)", "block 3", "sql-data-values"),
]
