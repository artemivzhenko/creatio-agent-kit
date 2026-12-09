"""The tool families of the `families` list (S52-T03): family -> {action -> the flat tool it dispatches to}. No server import:
server.py builds the dispatchers from this table, `config/switch_tools.py` rewrites the skills by it."""

FAMILIES: dict[str, dict[str, str]] = {
    "recipe": {"search": "search_recipes", "get": "get_recipe", "api": "find_api", "overview": "kb_overview",
               "facts": "search_facts", "evidence": "fact_evidence"},
    "code_style": {"get": "get_code_style"},
    "describe": {"package": "describe_package", "brief": "describe_brief", "schema": "describe_schema", "item": "describe_item"},
    "find": {"schema": "find_schema", "text": "find_text", "caption": "resolve_caption", "uid": "resolve_uid",
             "lookups": "list_lookups", "shell": "shell_source"},
    "uses": {"deps": "schema_deps", "sets": "who_sets", "reads": "who_reads_message"},
    "diff": {"schema": "schema_diff", "download": "review_download", "snapshot": "schema_snapshot",
             "compare": "snapshot_compare", "env": "env_diff"},
    "merge": {"plan": "merge_plan", "layers": "merge_layers", "package": "merge_package", "run": "merge_run"},
    "records": {"sample": "sample_records", "lookup": "lookup_values", "odata": "env_odata", "fixture": "make_fixture"},
    "record": {"find": "find_record", "context": "record_context", "history": "record_history",
               "transitions": "column_transitions"},
    "process": {"run": "run_process", "runs": "process_runs", "timers": "process_timers", "error": "process_error"},
    "roles": {"members": "role_members", "user": "user_roles", "diff": "role_diff"},
    "ci": {"check": "ci_check", "hierarchy": "ci_hierarchy", "lint": "ci_lint", "build": "ci_build",
           "backup": "ci_backup", "verify": "ci_verify", "push_all": "ci_push_all"},
    "spec": {"validate": "spec_validate", "scaffold": "spec_scaffold", "apply": "spec_apply"},
}

SEARCH_KEYS = {  # the first sentence of each family's description: the noun and its actions
    "recipe": "Recipe and fact: search - find recipes; get - read code; api - find symbols; overview - browse; facts - search claims; evidence - read proof.",
    "code_style": "Code style: get - read a guide or section.",
    "describe": "Package and schema: package - list contents; brief - one read before a plan; schema - show structure; item - query details.",
    "find": "Schema and lookup search: schema - find copies; text - search files; caption - resolve labels; uid - resolve IDs; lookups - list; shell - search source.",
    "uses": "Schema and column uses: deps - trace references; sets - find writers; reads - find message subscribers.",
    "diff": "Schema and package diff: schema - show changes; download - review files; snapshot - capture; compare - compare snapshots; env - compare manifests.",
    "merge": "Merge packages and layers: plan - preview impact; layers - collapse layers; package - fold packages; run - rehearse.",
    "records": "Record and lookup collections: sample - inspect rows; lookup - list values; odata - query rows; fixture - generate a test record.",
    "record": "Record and column changes: find - locate ID; context - read values; history - show edits; transitions - trace changes.",
    "process": "Process and timer: run - start; runs - list executions; timers - list pending timers; error - read failure.",
    "roles": "Role and user membership: members - list users; user - list roles; diff - compare users.",
    "ci": "CI packages: check - validate; hierarchy - order; lint - inspect; build - compress; backup - pull; verify - compare; push_all - install.",
    "spec": "Package specification: validate - check before writing; scaffold - five layers and the application; apply - write the spec rows.",
}

FOLDED: set[str] = {tool for actions in FAMILIES.values() for tool in actions.values()}  # the flat names a family replaces
DELETED = {"run_tests"}  # gone from both lists

# Role profiles (S41-T02): CREATIO_KB_ROLE=dev|tester registers only that role's tools, `all` (the default) every tool.
# The sets are the tools the creatio-kb, creatio-loop and role skills name (S41-T01 census, 2026-11-23), report_gap and
# tool_stats in both; the role contract takes out what the role never does: the tester never pushes (push_package), the
# author never fires a timer (fire_timer). A tool a session needs and its profile lacks is a gap to record, not a reason
# to switch to `all`.
PROFILES: dict[str, set[str]] = {
    "dev": {
    "describe_brief", "describe_item", "describe_package", "describe_schema", "describe_table", "env_call", "env_odata", "env_sql",
    "find_api", "find_schema", "find_text", "get_code_style", "get_recipe", "index_workspace", "kb_overview",
    "list_lookups", "lookup_values", "page_audit", "precommit_check", "process_error", "process_runs", "push_package",
    "report_gap", "resolve_caption", "resolve_uid", "run_process", "sample_records", "schema_deps",
    "schema_diff", "schema_impact", "schema_layers", "search_recipes", "shell_source", "sys_setting", "tool_stats",
    "verify_pushed", "who_reads_message", "who_sets", "search_facts", "fact_evidence", "spec_validate", "spec_scaffold", "spec_apply",
    },
    "tester": {
    "cases_from_package", "column_transitions", "describe_brief", "describe_item", "describe_package", "describe_schema",
    "describe_table", "env_call", "env_odata", "env_sql", "find_api", "find_record", "find_schema", "find_text",
    "fire_timer", "get_code_style", "get_recipe", "kb_overview", "list_lookups", "lookup_values", "make_fixture",
    "process_error", "process_runs", "process_timers", "record_context", "record_history", "report_gap",
    "resolve_uid", "role_diff", "role_members", "run_process", "sample_records", "schema_deps",
    "schema_diff", "schema_layers", "search_recipes", "tool_stats", "user_roles", "verify_pushed", "who_sets",
    "search_facts", "fact_evidence",
    },
}


def _capability(risk: str, scope: str, *requires: str, evidence: bool = False, tests: bool = False,
                write_risk: str = "", clio: bool = False) -> dict:
    return {"risk": risk, "scope": scope, "requires": requires, "produces_evidence": evidence,
            "may_read_secrets": scope == "site", "may_modify_tests": tests, "write_risk": write_risk, "clio": clio}


CAPABILITIES: dict[str, dict] = {
    **dict.fromkeys((
        "kb_overview", "search_recipes", "get_recipe", "find_api", "get_code_style", "search_facts", "fact_evidence",
        "describe_package", "describe_brief", "describe_item", "list_lookups", "resolve_caption", "find_schema",
        "find_text", "schema_deps", "schema_impact", "schema_diff", "review_download",
        "precommit_check", "ci_check", "ci_hierarchy", "ci_lint", "who_sets", "who_reads_message",
        "page_audit", "snapshot_compare", "resolve_uid", "tool_stats",
    ), _capability("read", "local")),
    **dict.fromkeys((
        "describe_schema", "merge_plan", "merge_layers", "merge_package", "describe_table",
        "env_odata", "process_runs", "process_timers", "process_error", "find_record",
        "record_context", "record_history", "lookup_values", "sample_records", "make_fixture",
        "shell_source", "role_members", "user_roles", "role_diff", "sys_setting", "schema_layers",
        "ci_verify",
    ), _capability("read", "site")),
    **dict.fromkeys(("column_transitions", "env_diff", "verify_pushed", "schema_snapshot", "ci_backup"),
                    _capability("read", "site", evidence=True)),
    "index_workspace": _capability("write", "local"),
    "spec_validate": _capability("read", "local"),
    "spec_scaffold": _capability("write", "site", clio=True),
    "spec_apply": _capability("write", "local"),
    "ci_build": _capability("write", "local"),
    "cases_from_package": _capability("write", "local", evidence=True, tests=True),
    "report_gap": _capability("write", "local", evidence=True),
    "merge_run": _capability("write", "site", "kind:dev|test", evidence=True, tests=True, clio=True),
    "push_package": _capability("write", "site", "kind:dev|test", evidence=True, clio=True),
    "env_sql": _capability("read", "site", "kind:dev|test", evidence=True, write_risk="write"),
    "env_call": _capability("write", "site", "kind:dev|test"),
    "run_process": _capability("write", "site", "kind:dev|test", evidence=True),
    "fire_timer": _capability("write", "site", "kind:dev", evidence=True, clio=True),
    "set_feature": _capability("write", "site", "kind:dev", clio=True),
    "ci_deploy": _capability("destructive", "site", "kind:dev|test", "mayBreak", clio=True),
    "ci_push_all": _capability("write", "site", "kind:dev|test", evidence=True, clio=True),
}



def kept(defined) -> set[str]:
    """The flat tools that stay under their own name in the `families` list."""
    return set(defined) - FOLDED - DELETED
