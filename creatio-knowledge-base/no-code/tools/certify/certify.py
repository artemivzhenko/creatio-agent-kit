"""Track generator certification against the current toolkit source and platform build."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from creatio_schemas.compare import byte_compare, tool  # noqa: E402

TOOLS = Path(__file__).resolve().parents[1]
KIT = TOOLS.parents[2]
RECORDS = KIT / "dev/certification"
BASELINE = "8.3.2"
START = "<!-- certification:start -->"
END = "<!-- certification:end -->"
SOURCES = {
    "object": ("scaffold", "objects", "creatio_schemas/entity"),
    "page-freedom": ("scaffold", "pages", "creatio_schemas/page", "creatio_schemas/entity"),
    "page-classic": ("classicui", "creatio_schemas/classicui"),
    "process": ("process", "creatio_schemas/process"),
    "rule": ("rules", "creatio_schemas/rules"),
    "usertask": ("usertask", "creatio_schemas/usertask"),
    "dcm": ("dcm", "creatio_schemas/dcm"),
    "data": ("scaffold", "data", "creatio_schemas/data", "creatio_schemas/entity"),
    "sql": ("sqlscripts", "creatio_schemas/sqlscript.py"),
    "source": ("scaffold", "creatio_schemas/csharp"),
}
COMPLEX = {
    "rule": "replacing-rule-patch",
    "page-freedom": "shared-cell",
    "process": "script-task",
}
RUN_BY = "roundtrip.py"
SCENARIOS = ("create", "modify", "replace", "localise", "complex")


def source_hash(kind: str, tools: Path = TOOLS) -> str:
    """Hash generator source, templates and shared writer code."""
    library = tools / "creatio_schemas"
    files = set(library.glob("*.py"))
    for name in (*SOURCES[kind], "creatio_schemas/assets", "creatio_schemas/expressions"):
        path = tools / name
        if path.is_file():
            files.add(path)
        else:
            files.update(file for file in path.rglob("*") if file.is_file()
                         and not {"tests", "__pycache__"}.intersection(file.relative_to(path).parts)
                         and file.suffix not in {".md", ".pyc"})
    digest = hashlib.sha256()
    for file in sorted(files, key=lambda path: path.relative_to(tools).as_posix()):
        contents = file.read_bytes()
        digest.update(file.relative_to(tools).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(contents).digest())
    return digest.hexdigest()


def project_build(project: Path | None) -> str:
    """Read the declared build without connecting to the site."""
    if project is None:
        return BASELINE
    config = json.loads(project.read_text(encoding="utf-8-sig"))
    build = config.get("environment", {}).get("platformVersion", "")
    if build and not re.fullmatch(r"\d+(?:\.\d+){2,3}", build):
        raise ValueError("Invalid environment.platformVersion")
    return build


def cells(build: str, records: Path = RECORDS, tools: Path = TOOLS) -> dict:
    """Read each cell for the requested build and determine its freshness."""
    result = {}
    for kind in SOURCES:
        for scenario in SCENARIOS:
            path = record_path(records, kind, build, scenario)
            required = scenario == "create" or (scenario == "complex" and kind in COMPLEX)
            if not required and not path.is_file():
                continue
            result[kind, scenario] = read_cell(path, kind, build, scenario, tools)
    return result


def read_cell(path: Path, kind: str, build: str, scenario: str, tools: Path) -> tuple[str, dict]:
    if path.is_file():
        record = json.loads(path.read_text(encoding="utf-8"))
        if (record["build"], record["kind"], record["scenario"]) != (build, kind, scenario):
            raise ValueError(f"Wrong build, kind or scenario in {kind}/{path.name}")
        evidence = record.get("evidence") or {}
        if evidence.get("runBy") != RUN_BY or evidence.get("sourceHashAt") != "run":
            status = "imported (not certified)"
        elif record["source_hash"] != source_hash(kind, tools):
            status = "stale (generator changed)"
        elif (record["semantic"] != "same" or record["installed"] is not True
              or (scenario == "complex" and kind in COMPLEX and record.get("shape") != COMPLEX[kind])):
            status = "not certified"
        else:
            status = "certified"
    else:
        record = {}
        status = "never"
        if not build and any(path.parent.glob("*.json")):
            status = "stale (build unknown)"
    return status, record


def require_fresh(build: str, records: Path = RECORDS, tools: Path = TOOLS) -> None:
    """Require fresh evidence and a certified complex row for each complex kind."""
    stale = [f"{kind}/{build or 'unknown'}/{scenario}: {status}"
             for (kind, scenario), (status, _) in cells(build, records, tools).items()
             if status.startswith(("stale", "imported"))
             or (kind in COMPLEX and scenario == "complex" and status != "certified")]
    if stale:
        raise AssertionError("\n".join(stale))


def render(build: str, matrix: dict) -> str:
    """Render evidence and current status for each cell."""
    rows = [
        "| Build | Kind | Status | Scenario | Byte | Semantic | Install | Readback | Runtime | Date |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (kind, scenario), (status, record) in matrix.items():
        runtime = record.get("runtime", "none")
        if record.get("shape"):
            scenario += f" ({record['shape']})"
        values = (build or "unknown", kind, status, scenario,
                  record.get("byte", "-"), record.get("semantic", "-"),
                  {True: "passed", False: "failed"}.get(record.get("installed"), "-"),
                  record.get("readback", "-"),
                  "not proved" if kind == "page-classic" and runtime == "none" else runtime,
                  record.get("date", "-"))
        rows.append("| " + " | ".join(str(value).replace("|", "&#124;").replace("\n", " ") for value in values) + " |")
    return "\n".join(rows)


def regenerate(path: Path, build: str, matrix: dict) -> None:
    """Replace the marked certification table in the compatibility document."""
    text = path.read_text(encoding="utf-8")
    head, tail = text.split(START)
    _, tail = tail.split(END)
    path.write_text(f"{head}{START}\n{render(build, matrix)}\n{END}{tail}", encoding="utf-8", newline="\n")


def record_path(records: Path, kind: str, build: str, scenario: str) -> Path:
    return records / kind / (f"{build}.json" if scenario == "create" else f"{build}-{scenario}.json")


def write_record(records: Path, record: dict) -> None:
    """Write one record per generator, build and scenario."""
    path = record_path(records, record["kind"], record["build"], record["scenario"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")


def record_run(build: str, evidence: dict, sent: Path, back: Path, records: Path = RECORDS) -> int:
    """Record a round trip: compare the sent and read-back packages; the source hash is taken here, at the run."""
    if evidence.get("runBy") != RUN_BY:
        raise ValueError(f"evidence.runBy must be {RUN_BY}")
    fingerprint = evidence["site_fingerprint"]
    if not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
        raise ValueError("site_fingerprint must be a SHA-256 digest")
    observed = []
    for kind, proof in evidence["cells"].items():
        if kind not in SOURCES:
            raise ValueError(f"Unknown generator: {kind}")
        scenario = proof["scenario"]
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario for {kind}: {scenario}")
        if kind in COMPLEX and scenario == "complex" and proof.get("shape") != COMPLEX[kind]:
            raise ValueError(f"{kind} requires the {COMPLEX[kind]} scenario")
        items = proof["items"]
        if not items or any(not re.fullmatch(r"(?:(?:Data|SqlScripts)/)?[A-Za-z0-9_]+", item) for item in items):
            raise ValueError(f"Invalid artifact list for {kind}")
        byte = byte_compare(sent, back, items)
        if "not built" in byte or "not read back" in byte:
            semantic = "differs (missing artifact)"
        else:
            names = [item.removeprefix("SqlScripts/") for item in items]
            diff = tool("describe/describe.py", "diff", sent, *names, "--against", back).strip()
            same = "\n" not in diff and diff.startswith(f"{sent.name}: no differences against ")
            semantic = "same" if same else f"differs ({' '.join(diff.splitlines()[:-1])})"
        observed.append({
            "kind": kind, "build": build, "source_hash": source_hash(kind),
            "scenario": scenario, "shape": proof.get("shape"),
            "byte": byte, "semantic": semantic, "installed": proof["installed"],
            "readback": proof["readback"], "runtime": proof.get("runtime", "none"),
            "date": date.today().isoformat(), "site_fingerprint": fingerprint,
            "evidence": {"runBy": evidence["runBy"], "sourceHashAt": "run"},
        })
    for record in observed:
        write_record(records, record)
    return 0 if all(status == "certified" for status, _ in cells(build, records).values()) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "check", "render", "hashes", "record"))
    parser.add_argument("--project", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("SENT", "BACK"))
    args = parser.parse_args()
    build = project_build(args.project)
    if args.command == "hashes":
        print(json.dumps({kind: source_hash(kind) for kind in SOURCES}, indent=2))
    elif args.command == "record":
        if not (args.project and build and args.evidence and args.compare):
            parser.error("record requires --project with a build, --evidence and --compare")
        return record_run(build, json.loads(args.evidence.read_text(encoding="utf-8-sig")), *args.compare)
    elif args.command == "check":
        require_fresh(build)
    elif args.command == "render":
        regenerate(KIT / "COMPATIBILITY.md", build, cells(build))
    else:
        for (kind, scenario), (status, _) in cells(build).items():
            print(f"{build or 'unknown'} {kind} {scenario}: {status}")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # S33-T09: a Cyrillic caption must not need PYTHONIOENCODING
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
