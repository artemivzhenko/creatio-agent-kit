"""Recipe headers, identities and parts."""

import re
from collections import Counter
from dataclasses import dataclass, field

from crt_ep.application.knowledge.words import _split_camel, extract_symbols, tokenize
from crt_ep.application.ports.knowledge import RecipeFile


# // --- How to filter a lookup field --------------------------------------
_JS_TITLE_RE = re.compile(r"^[ \t]*//[ \t]*-{2,}[ \t]*(.+?)[ \t]*-{2,}[ \t]*$", re.M)
_JS_COMMENT_RE = re.compile(r"^[ \t]*//[ \t]?(.*)$")

_CS_SUMMARY_RE = re.compile(r"///\s*<summary>(.*?)///\s*</summary>", re.S)
_SQL_COMMENT_RE = re.compile(r"^[ \t]*--[ \t]?(.*)$")


def _humanize(stem: str) -> str:
    """HowToRunBackgroundTask -> 'How to run background task'."""
    words = _split_camel(stem)
    if not words:
        return stem
    text = " ".join(words)
    return text[0].upper() + text[1:]


def _js_header(src: str) -> tuple[str, str]:
    m = _JS_TITLE_RE.search(src)
    if not m:
        return "", ""
    title = m.group(1).strip()
    lines = src[: m.start()].count("\n") + 1
    body: list[str] = []
    for line in src.split("\n")[lines:]:
        cm = _JS_COMMENT_RE.match(line)
        if cm is None:
            if line.strip() == "":
                # A blank line inside the header block ends it.
                break
            break
        body.append(cm.group(1).rstrip())
    return title, "\n".join(body).strip()


def _cs_header(src: str, stem: str) -> tuple[str, str]:
    m = _CS_SUMMARY_RE.search(src)
    if not m:
        return "", ""
    raw = m.group(1)
    lines = [re.sub(r"^\s*///\s?", "", ln).rstrip() for ln in raw.split("\n")]
    text = "\n".join(ln for ln in lines).strip()
    if not text:
        return "", ""
    # First sentence becomes the title, the rest is the description.
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)
    title = first[0].strip().rstrip(".")
    if len(title) > 110:
        title = _humanize(stem)
    return title, text


_MD_FRONT_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_MD_H1_RE = re.compile(r"(?m)^# (.+?)\s*$")


def _md_header(src: str) -> tuple[str, str]:
    """Title from the first H1; description from frontmatter `description:` or the first paragraph."""
    front = _MD_FRONT_RE.match(src)
    body = src[front.end():] if front else src
    desc = ""
    if front:
        m = re.search(r"(?m)^description:\s*(.+)$", front.group(1))
        if m:
            desc = m.group(1).strip()
    h1 = _MD_H1_RE.search(body)
    if not h1:
        return "", desc
    if not desc:
        for para in re.split(r"\n\s*\n", body[h1.end():]):
            para = " ".join(para.split())
            # The generated command pages repeat the title as their first paragraph.
            if para and para != h1.group(1).strip() and not para.startswith(("#", "```", "|", "<!--")):
                desc = para
                break
    return h1.group(1).strip(), desc


def _sql_header(src: str, stem: str) -> tuple[str, str]:
    body: list[str] = []
    for line in src.split("\n"):
        cm = _SQL_COMMENT_RE.match(line)
        if cm is None:
            if not body:
                continue
            break
        body.append(cm.group(1).rstrip())
    text = "\n".join(body).strip()
    title = text.split("\n")[0].strip() if text else _humanize(stem)
    return title, text


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Recipe:
    id: str
    title: str
    area: str
    topic: str
    path: str        # relative to the kb root, POSIX
    description: str
    source: str = field(repr=False, default="")
    symbols: Counter = field(repr=False, default_factory=Counter)
    tf: Counter = field(repr=False, default_factory=Counter)      # body only
    title_terms: set = field(repr=False, default_factory=set)
    desc_terms: set = field(repr=False, default_factory=set)
    length: int = 0

    def summary(self, width: int = 240) -> str:
        text = " ".join(self.description.split())
        # Plain ASCII: some MCP clients and Windows consoles mangle "…".
        return text[: width - 3] + "..." if len(text) > width else text


PARTS = ("summary", "code", "traps", "all")
_TRAP_WORDS = ("trap", "do not", "don't", "verified", "gap", "never", "must not")


def _split_header(src: str, suffix: str) -> tuple[str, str]:
    """(header text, the source without it): the comment block that explains a recipe, and the rest. A header is the `/// <summary>` block of
    a .cs file, the comment lines that follow the `// --- title ---` line of a .js / .ts file, the leading `--` comments of a .sql file;
    a source that has none is all code."""
    if suffix == ".cs":
        m = _CS_SUMMARY_RE.search(src)
        if not m:
            return "", src
        start = src.rfind("\n", 0, m.start()) + 1
        end = src.find("\n", m.end()) + 1 or len(src)
        block = src[start:end]
        text = "\n".join(re.sub(r"^\s*///\s?", "", ln).rstrip() for ln in block.split("\n"))
        return re.sub(r"</?summary>\s*", "", text).strip(), src[:start] + src[end:]
    if suffix in (".js", ".ts"):
        m = _JS_TITLE_RE.search(src)
        if not m:
            return "", src
        lines = src.split("\n")
        first = src[: m.start()].count("\n")
        last = first
        while last + 1 < len(lines) and _JS_COMMENT_RE.match(lines[last + 1]):
            last += 1
        head = [_JS_COMMENT_RE.match(ln).group(1).rstrip() for ln in lines[first:last + 1]]
        return "\n".join(head).strip(), "\n".join(lines[:first] + lines[last + 1:])
    if suffix == ".sql":
        lines = src.split("\n")
        n = 0
        while n < len(lines) and (_SQL_COMMENT_RE.match(lines[n]) or not lines[n].strip()):
            n += 1
        return "\n".join(_SQL_COMMENT_RE.match(ln).group(1).rstrip() for ln in lines[:n] if _SQL_COMMENT_RE.match(ln)).strip(), "\n".join(lines[n:])
    return "", src


def _trap_lines(header: str) -> str:
    """The bullets (and plain lines) of a header that open with Trap / Do not / Verified / Gap ..., each with its continuation lines."""
    out: list[str] = []
    keep = False
    for line in header.split("\n"):
        bullet = re.match(r"^\s*(?:[-*]\s+)?(.*)$", line).group(1)
        starts_item = bool(re.match(r"^\s*[-*]\s+", line)) or not line.startswith((" ", "\t"))
        if starts_item:
            keep = bullet.lower().startswith(_TRAP_WORDS)
        if keep and line.strip():
            out.append(line.rstrip())
    return "\n".join(out)


def _md_parts(src: str) -> tuple[str, str, str]:
    """(summary, code, traps) of a markdown recipe: the text before the first `##`; the fenced blocks; the `## ... Traps / Verified ...` sections."""
    front = _MD_FRONT_RE.match(src)
    body = src[front.end():] if front else src
    first = re.search(r"(?m)^## ", body)
    summary = (body[: first.start()] if first else body).strip()
    code = "\n\n".join(m.group(0) for m in re.finditer(r"(?ms)^```.*?^```[ \t]*$", body))
    sections = re.split(r"(?m)^(?=## )", body)
    traps = "\n".join(sec.strip() + "\n" for sec in sections if re.match(r"## .*(trap|verified)", sec, re.I)).strip()
    return summary, code, traps


def recipe_part(recipe: "Recipe", part: str = "all") -> str:
    """One part of a recipe: `summary` (the header block, or the text before the first `##`), `code` (without the header, or the fenced
    blocks), `traps` (the header lines that start with Trap / Do not / Verified ..., or the Traps / Verified sections), `all` (the file)."""
    if part not in PARTS:
        raise ValueError(f"part must be one of {', '.join(PARTS)}")
    if part == "all":
        return recipe.source
    suffix = "." + recipe.path.rsplit(".", 1)[-1]
    if suffix == ".md":
        summary, code, traps = _md_parts(recipe.source)
    else:
        header, code = _split_header(recipe.source, suffix)
        summary, traps = header, _trap_lines(header)
    return {"summary": summary, "code": code, "traps": traps}[part]


def parse(file: RecipeFile) -> tuple[Recipe, bool]:
    """Build a recipe and flag a missing header."""
    area, path, src = file.area, file.path, file.text
    parent, _, name = path.rpartition("/")
    stem, extension = name.rsplit(".", 1)
    suffix = "." + extension
    if suffix in (".js", ".ts"):
        title, desc = _js_header(src)
    elif suffix == ".cs":
        title, desc = _cs_header(src, stem)
    elif suffix == ".md":
        title, desc = _md_header(src)
    else:
        title, desc = _sql_header(src, stem)

    missing = not title
    if missing:
        title = _humanize(stem)

    rel = path.removeprefix("code/")  # ids stay Frontend/... and Backend/...
    topic = parent.removeprefix(file.folder).strip("/")
    if stem == "SKILL" or (stem == "README" and parent != file.folder):
        # A skill or a tool README is its folder: id "no-code/clio-sql-and-data" /
        # "no-code/tools/objects", found by the bare folder name or "tools/objects".
        stem = parent.rsplit("/", 1)[-1]
        rel = parent + ".md"
        topic = ""
        if stem != "SKILL" and rel.startswith("no-code/tools/"):
            area = "Tools"  # a toolkit is not a clio command: no damping, own filter

    # The file name carries real intent here - every recipe is named
    # HowToDoTheThing - and the words in it are not always repeated in the
    # header sentence, so fold them into the title terms.
    title_terms = set(tokenize(title)) | set(tokenize(_humanize(stem)))
    desc_terms = set(tokenize(desc))
    tf = Counter(tokenize(src))

    recipe = Recipe(
        id=rel.rsplit(".", 1)[0],
        title=title,
        area=area,
        topic=topic,
        path=rel,
        description=desc,
        source=src,
        symbols=extract_symbols(src),
        tf=tf,
        title_terms=title_terms,
        desc_terms=desc_terms,
        length=sum(tf.values()),
    )
    return recipe, missing
