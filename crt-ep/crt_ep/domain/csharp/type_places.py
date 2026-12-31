"""C# type names and whether an identifier in masked source stands in the place of a type."""

from __future__ import annotations

import re

_TYPE_DECL = re.compile(
    r"^[ \t]*(?:\[[^\]\n]*\]\s*)*(?:(?:public|internal|private|protected|static|sealed|abstract|partial|unsafe|readonly|ref|file|new)\s+)*"
    r"(?:class|interface|struct|enum|record(?:\s+(?:class|struct))?)[ \t]+(\w+)", re.M)
# Comments and literals, for what they say is no declaration. One that does not close ends with its line or with the text, so no start is tried twice.
# shortcut: a string in a hole of `$"..."` ends the outer one, so one that holds `/*` hides what follows; and an opener without an end
# between `#if false` and `#endif` hides the rest of the file; a reader of C# knows both (block 3).
_NO_CODE = re.compile(
    r"""^[^\S\n]*#[^\n]*"""  # a directive: the label of a region can say anything
    r"""|//[^\n]*|/\*.*?(?:\*/|\Z)"""
    r"""|(?:@\$?|\$@)"[^"]*+(?:""[^"]*+)*+(?:"|\Z)"""  # verbatim
    r"""|("{3,}+)(?:[^"]++|(?!\1)"++)*+"*+"""  # raw: closed by as many quotes as open it; each run of quotes is asked once
    r"""|"[^"\\\n]*+(?:\\[^\n][^"\\\n]*+)*+"?"""
    r"""|'(?:\\[^\n]{1,9}?|[^'\\\n])'""", re.S | re.M)
_ALIAS = re.compile(r"(?:^[^\S\n]*|[;{]\s*)(?:global\s+)?using\s+@?(\w+)\s*=", re.M)
_KEYWORDS = frozenset(
    "abstract add and as ascending async await base bool break by byte case catch char checked class const continue "
    "decimal default delegate descending do double dynamic else enum equals event explicit extern false finally fixed "
    "float for foreach from get goto group if implicit in init int interface internal into is join let lock long nameof "
    "namespace new not null object on operator or orderby out override params partial private protected public readonly "
    "record ref remove return sbyte sealed select set short sizeof stackalloc static string struct switch this throw "
    "true try typeof uint ulong unchecked unsafe ushort using var virtual void volatile when where while with yield".split()
)
_FOLLOWING_STOP = r"(?:as|is|in|and|or|not|when|where|select|else|catch|finally|with|by|on|equals|into|join|orderby|descending|ascending|from|let)\b"
_TYPE_SUFFIX = r"(?:\s*<[\w\s.,:?\[\]<>()]*>)?(?:\s*\?)?(?:\s*\[[\s,]*\])*"
_QUALIFIER = r"(?:\w+\s*(?:\.|::)\s*)*"

_KEYWORD_OR_BASE = re.compile(
    rf"(?:\b(?:new|as|operator)\s+|\b(?:typeof|default|sizeof|catch)\s*\(\s*|"
    rf"\b(?:class|struct|interface|record)\s+\w+[^{{}};=]*[:,]\s*|\bwhere\s+\w+\s*:[^{{}};=]*?|"
    rf"\w\s*<(?:[\w\s.,:?\[\]]*[\s,.<])?){_QUALIFIER}$")
_UNQUALIFIED_OP = re.compile(r"\bis(?:\s+not)?\s+$")
_GENERIC_TAIL = re.compile(r"[\w\s.,:?\[\]<]*>")
_OPEN_GENERIC = re.compile(r"\w\s*<[^>]*$")
_DOTTED = re.compile(r"(?:\.|::)\s*$")
_STATIC_DOT = re.compile(r"(?:<[\w\s.,<>]*>)?\s*\.(?!\.)")
_IMPORT_HEAD = re.compile(r"\b(?:using|namespace)\s+$")
_BEFORE_DECL = re.compile(
    rf"(?:^|[{{}};(,\]:]|=>|\b(?:public|private|protected|internal|static|readonly|const|virtual|override|"
    rf"abstract|sealed|async|new|ref|out|in|params|this|using|event|delegate|case))\s*{_QUALIFIER}$")
_DECL_NAME = re.compile(rf"{_TYPE_SUFFIX}\s+(?!{_FOLLOWING_STOP})@?[A-Za-z_]\w*")
_BEFORE_CAST = re.compile(r"(?:[=(,\[:?&|!+\-*/{;<>]|\breturn|\bawait|\bthrow)\s*\(\s*(?:\w+\s*\.\s*)*$")
_CAST_TAIL = re.compile(rf"{_TYPE_SUFFIX}\s*\)\s*(?!{_FOLLOWING_STOP})[\w(\"'!~]")
_BEFORE_ATTR = re.compile(r"(?:^|[{};\](,])\s*\[(?:\s*\w+\s*:)?(?:(?:[^\[\](]|\([^()]*\))*,)?\s*(?:\w+\s*\.\s*)*$")
_ATTR_TAIL = re.compile(r"\s*(?:\(|\]|,)")
_PAIRED = ((_BEFORE_DECL, _DECL_NAME), (_BEFORE_CAST, _CAST_TAIL), (_BEFORE_ATTR, _ATTR_TAIL))


def declared_type_names(text: str) -> list[str]:
    """The C# types declared in `text`, sorted, in their exact spelling."""
    return sorted(set(_TYPE_DECL.findall(_NO_CODE.sub(" ", text))) - _KEYWORDS)


def strings_in(text: str) -> str:
    """The string literals of a C# text, one a line: what its comments and directives say is not there."""
    return "\n".join(found[0] for found in _NO_CODE.finditer(text) if found[0][0] in "@$\"'")


def aliases_in(masked: str) -> frozenset[str]:
    """The names that `using X = ...;` gives in the file: there they are not the types of these names."""
    return frozenset(_ALIAS.findall(masked))


def is_type_place(masked: str, start: int, end: int) -> bool:
    """Whether `masked[start:end]` (outside comments and strings) stands in a C# type position."""
    head, tail = masked[max(0, start - 200):start], masked[end:end + 200]
    if masked[start:end] in _KEYWORDS or ((start <= 200 or "\n" in head) and re.match(r"[ \t]*#", head.rsplit("\n", 1)[-1])):
        return False
    if _UNQUALIFIED_OP.search(head):
        return True
    hit = _KEYWORD_OR_BASE.search(head)
    if hit and (not _OPEN_GENERIC.search(hit[0]) or _GENERIC_TAIL.match(tail)):
        return True
    if not _DOTTED.search(head) and masked[start].isupper() and _STATIC_DOT.match(tail):
        return not _IMPORT_HEAD.search(head)
    return any(after.match(tail) and before.search(head) for before, after in _PAIRED)
