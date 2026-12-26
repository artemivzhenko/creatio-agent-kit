"""A C# file by signatures: namespaces, usings, regions, types with bases and attributes, members as one-line
signatures, one member's body on request, the Creatio role of each type and the platform operations the code
performs. Regex and brace matching over a comment/string-masked copy - not a compiler; roslyn-codelens is the
tool for depth.

Text in, facts out: the text may be a file, or the C# a process keeps inside its metadata.
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field

from crt_ep.shared.text import mask

TYPE_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<mods>(?:(?:public|internal|private|protected|static|sealed|abstract|partial|unsafe|readonly|ref)\s+)*)"
    r"(?P<kind>class|interface|struct|enum|record)\s+(?P<name>\w+)(?P<generic>\s*<[^>{]*>)?\s*(?::\s*(?P<bases>[^{]+?))?\s*(?:where\s[^{]*)?\{",
    re.M)
ATTR_RE = re.compile(r"\[\s*(\w+)")
MODIFIERS = {"public", "internal", "private", "protected", "static", "sealed", "abstract", "partial", "virtual", "override",
             "readonly", "const", "async", "extern", "unsafe", "new", "event", "volatile", "ref"}

# Terrasoft roles by base type / attribute - what the class is for, in one phrase.
ROLE_BY_BASE = {
    "BaseService": "web service", "BaseEntityEventListener": "entity event listener", "ProcessUserTask": "user task",
    "AppEventListenerBase": "app event listener", "IAppEventListener": "app event listener", "IJobExecutor": "scheduler job",
    "IBackgroundTask": "background task", "Exception": "exception", "BaseProcessSchemaListener": "process listener",
    "IEntityEventListener": "entity event listener", "BaseWebServiceHandler": "web service handler",
}
ROLE_BY_ATTR = {"ServiceContract": "web service", "DataContract": "DTO", "DefaultBinding": "DI binding",
                "EntityEventListener": "entity event listener"}
GENERATED_BASES = {"SourceCodeSchema", "ProcessModel", "ProcessSchema", "ProcessUserTaskSchema", "BaseEntity", "EntitySchema"}

# What the code does against the platform: (regex, label).
OPERATIONS = [
    (r"\bnew\s+EntitySchemaQuery\b", "ESQ read"), (r"\bnew\s+Select\s*\(", "Select (raw SQL)"), (r"\bnew\s+Insert\s*\(", "Insert (raw SQL)"),
    (r"\bnew\s+Update\s*\(", "Update (raw SQL)"), (r"\bnew\s+Delete\s*\(", "Delete (raw SQL)"), (r"\bCustomQuery\b|\bExecuteScalar\b|\bExecuteReader\b", "raw SQL"),
    (r"\bCreateEntity\s*\(|\.Save\s*\(", "Entity save"), (r"\bSysSettings\.GetValue|\bGetSysSettingValue\b", "SysSettings read"),
    (r"\bSysSettings\.SetValue|\bSetSysSettingValue\b", "SysSettings write"), (r"\bClassFactory\.Get", "ClassFactory"),
    (r"\bMsgChannelUtilities\.PostMessage", "websocket message"), (r"\bProcessEngine\b|\bIProcessExecutor\b|\bFlowEngine\b|\bProcessSchemaManager\.GetInstanceByName", "process start"),
    (r"\bAppScheduler\.", "scheduler"), (r"\bHttpClient\b|\bHttpWebRequest\b|\bWebRequest\.Create", "HTTP call"),
    (r"\bGetIsFeatureEnabled\b|\bFeatureUtilities\b", "feature toggle"), (r"\bLogManager\.GetLogger|\b_log\.|\bLog\.(Error|Warn|Info|Debug)", "logging"),
    (r"\bGetLocalizableString\b|\bLocalizableString\b", "localizable strings"), (r"\bthrow\s+new\s+\w+", "throws"),
]


@dataclass(frozen=True)
class Member:
    kind: str
    name: str
    signature: str
    modifiers: list[str]
    attributes: list[str]
    line: int
    end: int
    start: int  # offsets in the text
    stop: int
    type: str


@dataclass
class Type:
    name: str
    kind: str
    modifiers: list[str]
    bases: list[str]
    attributes: list[str]
    line: int
    end: int
    start: int  # offsets of its braces
    stop: int
    generated: bool
    role: str
    depth: int = 0
    members: list[Member] = field(default_factory=list)


@dataclass
class Outline:
    text: str
    masked: str  # comments and strings blank, the offsets of `text`
    types: list[Type]
    generated: bool = False

    @property
    def usings(self) -> list[str]:
        return re.findall(r"^\s*using\s+(?:static\s+)?([\w.]+)\s*;", self.masked, re.M)

    @property
    def namespaces(self) -> list[str]:
        return re.findall(r"^\s*namespace\s+([\w.]+)", self.masked, re.M)

    @property
    def regions(self) -> list[tuple[int, str]]:
        return [(_line_of(self.text, m.start()), m.group(1).strip()) for m in re.finditer(r"^[ \t]*#region[ \t]*(.*)$", self.text, re.M)]


def outline(text: str, generated: bool = False) -> Outline:
    """`generated` for a file the platform wrote itself: its types get no role of their own."""
    masked = mask(text)
    return Outline(text, masked, _types(text, masked, generated), generated)


# ---------- asking ----------

def type_named(source: Outline, name: str) -> Type:
    for t in source.types:
        if t.name.lower() == name.lower():
            return t
    raise KeyError(f"no type {name}; types: {', '.join(t.name for t in source.types)}")


def members(source: Outline, type_name: str | None = None) -> list[Member]:
    return [member for t in ([type_named(source, type_name)] if type_name else source.types) for member in t.members]


def member(source: Outline, name: str) -> str:
    """Source of one member: `Name` or `Type.Name`; several of the same name come back together."""
    type_name, _, member_name = name.rpartition(".")
    hits = [m for m in members(source, type_name or None) if m.name.lower() == member_name.lower()]
    if not hits:
        names = sorted({f"{m.type}.{m.name}" for m in members(source)})
        raise KeyError(f"no member {name}; members: {', '.join(names)}")
    return "\n\n".join(textwrap.dedent(source.text[m.start:m.stop + 1].strip("\r\n")).strip() for m in hits)


def operations(source: Outline) -> list[tuple[int, str, str]]:
    """(line, label, the line's text) for every platform operation the code performs."""
    lines = source.text.splitlines()
    found = {(_line_of(source.text, m.start()), label) for pattern, label in OPERATIONS for m in re.finditer(pattern, source.masked)}
    return sorted((line, label, lines[line - 1].strip()) for line, label in found)


def find(source: Outline, needle: str) -> list[tuple[int, str]]:
    return [(i + 1, line.strip()) for i, line in enumerate(source.text.splitlines()) if needle.lower() in line.lower()]


# ---------- reading ----------

def _line_of(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def _close(masked: str, open_at: int) -> int:
    """Index of the brace closing the one at open_at (or len when unbalanced)."""
    depth = 0
    for i in range(open_at, len(masked)):
        if masked[i] == "{":
            depth += 1
        elif masked[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(masked)


def _attrs_before(text: str, pos: int) -> list[str]:
    """Attribute names on the lines right above a declaration at pos."""
    names = []
    head = text[:pos]
    while True:
        m = re.search(r"\[\s*(\w+)[^\[\]]*(?:\([^)]*\))?[^\[\]]*\]\s*$", head, re.S)
        if not m or "\n\n" in head[m.start():].strip("\n") and head[m.start():].count("\n") > 3:
            break
        names.insert(0, m.group(1))
        head = head[:m.start()]
    return names


def _types(text: str, masked: str, generated: bool) -> list[Type]:
    out = []
    for m in TYPE_RE.finditer(masked):
        start = m.end() - 1
        stop = _close(masked, start)
        modifiers, bases = m.group("mods").split(), [b.strip() for b in (m.group("bases") or "").split(",") if b.strip()]
        attributes = _attrs_before(masked, m.start())
        is_generated = generated or any(b.split(".")[-1].split("<")[0] in GENERATED_BASES for b in bases)
        role = "generated" if is_generated else _role(m.group("kind"), modifiers, bases, attributes, text[max(0, m.start() - 600):m.start()])
        out.append(Type(m.group("name"), m.group("kind"), modifiers, bases, attributes, _line_of(text, m.start()), _line_of(text, stop), start, stop,
                        is_generated, role))
    for t in out:  # nesting: a type whose span lies inside another's
        t.depth = sum(1 for o in out if o is not t and o.start < t.start and o.stop > t.stop)
    for t in out:
        t.members = _members(masked, t, out)
    return out


def _role(kind: str, modifiers: list[str], bases: list[str], attributes: list[str], attr_text: str) -> str:
    """What the class is for, in one phrase."""
    if "EntityEventListener" in attributes:  # the attribute names the schema, the base type does not
        m = re.search(r'EntityEventListener\s*\(\s*SchemaName\s*=\s*"([^"]+)"', attr_text)
        return f"entity event listener of {m.group(1)}" if m else "entity event listener"
    for b in bases:
        short = b.split(".")[-1].split("<")[0]
        if short in ROLE_BY_BASE:
            return ROLE_BY_BASE[short]
    for a in attributes:
        if a in ROLE_BY_ATTR:
            return ROLE_BY_ATTR[a]
    if kind == "interface":
        return "interface"
    if kind == "enum":
        return "enum"
    if "static" in modifiers:
        return "static helper"
    return "class"


def _members(masked: str, t: Type, all_types: list[Type]) -> list[Member]:
    body_start, body_stop = t.start + 1, t.stop
    nested = [(o.start, o.stop) for o in all_types if o is not t and body_start <= o.start < body_stop and o.depth == t.depth + 1]
    if t.kind == "enum":
        out, at = [], body_start
        for part in masked[body_start:body_stop].split(","):
            v = part.split("=")[0].strip()
            if re.fullmatch(r"\w+", v):
                pos = masked.find(v, at)
                line = _line_of(masked, pos)
                out.append(Member("value", v, v, [], [], line, line, pos, at + len(part) - 1, t.name))
            at += len(part) + 1
        return out
    members, i, head_at = [], body_start, body_start
    while i < body_stop:
        skip = next(((s, e) for s, e in nested if s <= i <= e), None)
        if skip:  # a nested type: its declaration header is not a member, its body is not ours
            i = skip[1] + 1
            head_at = i
            continue
        ch = masked[i]
        if ch == "{" or ch == ";" or masked.startswith("=>", i):
            header = masked[head_at:i]
            # the nested-type header already starts earlier than its brace; drop headers that are nested declarations
            if any(head_at <= s < i for s, _ in nested):
                head_at = i + 1
                i += 1
                continue
            end = i
            if ch == "{":
                end = _close(masked, i)
            elif masked.startswith("=>", i):
                end = masked.find(";", i)
                end = body_stop if end < 0 else end
            m = _member(masked, header, head_at, end, t.name)
            if m:
                members.append(m)
            i = end + 1
            head_at = i
            continue
        i += 1
    return members


def _member(masked: str, header: str, start: int, end: int, type_name: str) -> Member | None:
    # `header` is masked text: comments are blank, string contents are blank, attribute and member names stay.
    raw = header
    lines = [ln for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    joined, attrs = " ".join(ln.strip() for ln in lines), []
    while joined.startswith("["):  # leading attributes by bracket matching: one may span lines ([WebInvoke(..,\n ..)])
        depth, close = 0, -1
        for j, ch in enumerate(joined):
            depth += (ch == "[") - (ch == "]")
            if depth == 0:
                close = j
                break
        if close < 0:
            break
        attrs += ATTR_RE.findall(joined[:close + 1])
        joined = joined[close + 1:].strip()
    text = " ".join(joined.split())
    if not text or text.startswith("=") or text.startswith(":"):  # a property initialiser's tail, a ctor's base call
        return None
    initialised = "=" in text and "(" not in text.split("=")[0]
    if initialised:  # `= new X(...)` would otherwise feed modifiers and parentheses into the signature
        text = text.split("=")[0].strip()
    words = text.split()
    mods = [w for w in words if w in MODIFIERS]
    rest = " ".join(w for w in words if w not in MODIFIERS)
    if initialised:
        kind = "const" if "const" in mods else "field"
        name = rest.split()[-1] if rest.split() else ""
    elif "(" in rest:
        # the name stands before the parameter list - not before the first "(": a tuple return type opens with one
        head = re.sub(r"\)\s*:\s*(?:base|this)\s*\(.*$", ")", rest)  # a constructor's `: base(...)` is not its name
        m = re.search(r"([\w.]+)\s*(?:<[^()]*>)?\s*\((?:[^()]|\([^()]*\))*\)\s*$", head)
        words_before = rest.split("(")[0].split()
        name = m.group(1) if m else (words_before[-1] if words_before else "")
        kind = "constructor" if name == type_name else "method"
        rest = re.sub(r"\s+where\s.*$", "", rest)
    else:
        parts = rest.split()
        if not parts:
            return None
        name = parts[-1]
        kind = "event" if "event" in mods else ("const" if "const" in mods else ("property" if end > start + len(header) and masked[start + len(header)] == "{" or "=>" in masked[start + len(header):start + len(header) + 2] else "field"))
        if kind == "field" and len(parts) < 2:
            return None
    name = name.rstrip("]").split("<")[0]
    if not re.fullmatch(r"[\w.]+", name):
        return None
    return Member(kind, name, (" ".join(mods) + " " + rest).strip(), mods, attrs, _line_of(masked, start + len(raw) - len(raw.lstrip())), _line_of(masked, end),
                  start, end, type_name)
