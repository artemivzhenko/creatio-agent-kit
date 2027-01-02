"""The plan of a merge as a person reads it: one page that says what stops it, what has to be decided, what would happen and what waits; and behind it a section for each of these.

Every word of a finding has its text in `TEXTS`. What is counted is counted in the plan (`numbers`).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from textwrap import wrap
from typing import NamedTuple

from crt_ep.application.index.coordinator import Refreshed
from crt_ep.application.merge import plan as P
from crt_ep.application.merge.numbers import Numbers, numbers
from crt_ep.application.merge.plan import DECIDE, KNOW, STOPS, WAITS, Drop, Finding, Fold, Gain, Move, Plan, Remove, Split
from crt_ep.application.merge.way_out import way_out
from crt_ep.domain.package.files import APPLICATION, BUILT, TOOL, builds_of, sort_of
from crt_ep.domain.package.levels import GAINS, LOWER, NO_SITE, OUTSIDE, TOGETHER, WORDS, Part
from crt_ep.domain.package.regroup import Need
from crt_ep.domain.schema.identity import NodeId, Reference, path_of
from crt_ep.domain.schema.layers import CHAIN, NO_BASE, NO_ORDER, ONE_UID, OTHER_MANAGER, SEVERAL_OWN
from crt_ep.interfaces.text import Call
from crt_ep.interfaces.text.index import page, stale
from crt_ep.shared.errors import QueryError

SECTIONS = {"upward": "what points the wrong way, and a way out", "order": "copies whose order changes or is not known", "gaps": "what is not known", "files": "files, and where they go",
            "lines": "lines for architecture.json", "packages": "what each package gets, needs and sees", "folds": "copies that become one", "names": "two of one name in one package",
            "objects": "objects that are taken apart"}
LEVELS = {1: "objects", 2: "data", 3: "code", 4: "pages", 5: "once"}
KINDS = {"object": ("object", "objects"), "page": ("Freedom page", "Freedom pages"), "classic": ("Classic page", "Classic pages"), "mobile": ("mobile page", "mobile pages"),
         "rules": ("set of rules", "sets of rules"), "related-page": ("related page", "related pages"), "process": ("process", "processes"), "dcm": ("case", "cases"), "source": ("C# schema", "C# schemas"),
         "service": ("web service", "web services"), "user-task": ("user task", "user tasks")}
WIDTH = 100


@dataclass(frozen=True)
class Known:
    """What the plan does not say and a page shows: the kind of each item, and why one could not be read."""
    kinds: Mapping[NodeId, str] = field(default_factory=dict)
    why: Mapping[NodeId, str] = field(default_factory=dict)


class Text(NamedTuple):
    """`{0}`, `{1}` are what a finding is about, `{all}` all of it, `{rest}` all but the first; `{items}`, `{things}` and so on how many; `{refs}` its references; `{why}` the reason an item could not be read; `{kind}` what the first one is."""
    section: str
    title: str  # in its section
    one: str  # on the page, of one finding
    many: str = ""  # of several: `{n}` of them, and the words of the first one; "": each has a line of its own
    each: str = "{all}"  # in the section


TEXTS: dict[str, Text] = {
    P.WITHHELD: Text("gaps", "Packages that cannot be looked at:", "{0} cannot be looked at: nothing of it is in this plan", "{n} packages cannot be looked at, {0} for one: nothing of them is in this plan"),
    P.NO_GRAPH: Text("gaps", "Packages that cannot be told apart:", "nobody can say which package needs which: {0}"),
    P.LEVEL_1_NEEDS: Text("upward", "The package of the objects needs another one:", "{0} needs {1}, and the package of the objects may need none of yours: {refs}"),
    P.CIRCLE: Text("upward", "Circles:", "a circle: {circle}"),
    P.UPWARD: Text("upward", "From a lower level to a higher one:", "{refs} from {0} {points} upward to {1}"),
    P.GONE_ONE: Text("lines", "dependsOn names a package that goes:", "dependsOn says that {0} needs {1}, and {1} goes", each="{0} needs {1}"),
    P.FROM_OUTSIDE: Text("lines", "New packages with a name that is needed from outside:", "{0} would be a new package, and another one of this name is needed from outside"),
    P.TWO_OF_ONE_NAME: Text("gaps", "Two packages that are not here have one name:", "{0}: two packages that are not here have this name, {rest}"),
    P.ORDER_CHANGES: Text("order", "Their order would change:", "for 1 schema the order of its copies would change: {name}", "for {n} schemas the order of their copies would change: {name} for one", "{0} is before {1} today; then: {2}"),
    SEVERAL_OWN: Text("order", "There twice as an original:", "1 schema is there twice as an original: {all}", "{n} schemas are there twice as an original: {0} for one"),
    NO_BASE: Text("order", "They do not say what they replace:", "1 copy does not say what it replaces: {0}", "{n} copies do not say what they replace: {0} for one"),
    CHAIN: Text("order", "They replace a copy and not the original:", "1 copy replaces another copy and not the original: {0}", "{n} copies replace another copy and not the original: {0} for one",
                "{0} replaces {rest}"),
    OTHER_MANAGER: Text("order", "They replace something of another kind:", "1 copy replaces something of another kind: {0}", "{n} copies replace something of another kind: {0} for one", "{0} replaces {rest}"),
    ONE_UID: Text("order", "One UId on several copies:", "1 UId stands on several copies: {all}", "{n} UIds stand on several copies: {0} for one"),
    P.UNREADABLE: Text("gaps", "They cannot be read:", "1 item cannot be read: {0}{why}", "{n} items cannot be read: {0} for one{why}", "{0}{why}"),
    P.NOBODY: Text("gaps", "They do not say what they are:", "1 schema does not say what it is: {0}", "{n} schemas do not say what they are: {0} for one"),
    P.HALF_READ: Text("gaps", "Not read whole:", "1 item was not read whole, so what it needs is not all known: {0}", "{n} items were not read whole, so what they need is not all known: {0} for one"),
    P.UNCLEAR_OBJECT: Text("gaps", "They say something this tool does not understand:", "1 object says something this tool does not understand: {0}",
                           "{n} objects say something this tool does not understand: {0} for one"),
    P.NO_RULE: Text("gaps", "No rule fits their kind; a line in architecture.json gives them a place:", "1 item has no place, for no rule fits its kind: {0}",
                    "{n} items have no place, for no rule fits their kind: {0} for one"),
    P.NO_PLACE: Text("files", "Files without a place; a line in architecture.json gives them one:", "1 file has no place: {0}", "{n} files have no place: {0} for one"),
    P.NO_PLACE_ABOVE: Text("objects", "They say more than the database holds, and no package of level 4 takes it:", "1 object says more than the database holds, and no package of level 4 takes it: {0}",
                           "{n} objects say more than the database holds, and no package of level 4 takes it: {0} for one"),
    P.AMBIGUOUS: Text("gaps", "They fit several items that go to different packages:", "1 reference fits several items that go to different packages: in {0}",
                      "{n} references fit several items that go to different packages: in {0} for one", "{0} fits {rest}"),
    P.UNKNOWN_DEFAULT: Text("gaps", "A record as a default, and nobody can say of which object:", "1 column has a record as its default, and nobody can say of which object: in {0}",
                            "{n} columns have a record as their default, and nobody can say of which object: in {0} for one", "{0}; such a record is in {rest}"),
    P.ONE_PATH: Text("names", "Twice in one package then:", "1 name is there twice in one package then: {all}", "{n} names are there twice in one package then: {0} for one"),
    P.CANNOT_FOLD: Text("folds", "Several copies of a kind that no tool puts together. Keep one copy, or keep them in different packages:",
                        "{name} is a {kind} with several copies: a {kind} is never put together by a tool; keep one copy, or keep them in different packages",
                        "{n} schemas with several copies are of a kind that is never put together by a tool, {name}, a {kind}, for one; keep one copy of each, or keep them in different packages",
                        "{name}, a {kind}: {all}"),
    P.SEVERAL_PROJECTS: Text("files", "C# and files from several packages:", "{0} would get C# and files from several packages ({rest}): their projects have to become one, and no tool does that yet", each="{0} from {rest}"),
    P.UNREADABLE_PROJECT: Text("files", "Project files that cannot be read:", "1 project file cannot be read, so what it names is not known: {0}", "{n} project files cannot be read, so what they name is not known: {0} for one"),
    TOGETHER: Text("lines", "Always installed together?", "Are the packages always installed together?"),
    P.SEES_LESS: Text("packages", "Not seen any more:", "unless \"always installed together\" gets a yes below, {0} misses {things} it sees today", each="{0}: {rest}"),
    P.SEES_MORE: Text("packages", "Seen then, and not today:", "May {0} see {schemas} it did not see before?", each="{0}: {rest}"),
    OUTSIDE: Text("lines", "Needed, and not here:", "Needed and not here: {packages}. Does none of them need one of yours?"),
    NO_SITE: Text("lines", "Not asked of a site:", "No site was asked, so two things are not known: in which order it applies the copies, and whether rows there point at a copy that goes. Go on without?", each="the order of the copies there, and rows that point at a copy that goes"),
    NO_ORDER: Text("order", "Nothing says which copy comes first:", "for 1 schema nothing says which copy comes first: you will be asked", "for {n} schemas nothing says which copy comes first: you will be asked"),
    P.PROJECT_NAMES: Text("files", "Libraries that are lost with their project:", "1 project names libraries that are lost with it: {rest} in {0}", "{n} projects name libraries that are lost with them: {1} for one",
                          "{0} names {rest}"),
    P.MISSING_TODAY: Text("packages", "Needed, and no dependency covers it, already today. Both stay where they are:", "{refs} without a dependency between packages that stay: missing already today"),
    P.MAYBE_UPWARD: Text("upward", "These may point upward. Not sure: the name is a word in code or a text.", "{refs} may also point upward: a word in code or a text, not sure"),
    P.UNKNOWN_PAGE: Text("gaps", "They open a page that nobody can name here:", "{processes} with a step that opens a page nobody can name here"),
    P.COMPUTED: Text("gaps", "They make a name while they run:", "{items} that make a name while they run, and nobody can say which"),
    P.NOT_HERE: Text("gaps", "Used, and nobody here has them; and who uses them:", "1 name in use that nobody here has: {0}, from outside, or broken before", "{n} names in use that nobody here has: from outside, or broken before"),
    P.NOT_EMPTIED: Text("packages", "Not empty then:", "1 package is not empty then: {0} keeps {rest}", "{n} packages are not empty then: {0} for one", "{0} keeps {rest}"),
    P.APPLICATION_GOES: Text("files", "Descriptions of applications that go:", "1 package has the description of an application, and it goes with it: {0}",
                             "{n} packages have the description of an application, and it goes with them"),
}
# What the owner has answered is no question any more, and what is so today no warning.
_KNOWN = {P.SEES_MORE: "{0} sees {schemas} it did not see before", P.SEES_LESS: "alone, {0} would miss {things} it sees today; no matter when all are installed together",
          P.CIRCLE: "a circle already today: {circle}"}
_VIA = {"lookup": "looks up in the column", "parent": "is a child of", "base": "replaces", "part": "stands on", "order": "comes after", "default": "has as a default a record of", "type": "uses the type of",
        "sub-process": "calls", "step": "calls", "signal": "waits for", "read-data": "reads", "modify-data": "changes", "add-data": "adds to", "delete-data": "deletes from", "binds": "brings rows of",
        "target": "has rules for", "entity": "is a page of", "data-source": "shows", "detail": "shows", "module": "uses", "mixin": "uses", "after": "runs after", "literal": "has as a text",
        "text": "has as a word in code", "string": "has as a text", "table": "has as a word in code"}


def name_of(one: P.About) -> str:
    if isinstance(one, NodeId):
        return path_of(one)
    if isinstance(one, Part):
        return path_of(one.node) + (f" ({one.role} part)" if one.role else "")
    return (one.name or one.uid) if isinstance(one, Reference) else one


def _count(number: int, one: str, many: str = "") -> str:
    return f"{number:,} {one if number == 1 else many or one + 's'}"


def _sentence(pattern: str, finding: Finding, known: Known, number: int = 1) -> str:
    names = [name_of(one) for one in finding.about]
    first = finding.about[0].node if finding.about and isinstance(finding.about[0], Part) else finding.about[0] if finding.about else None
    why, kind = (some.get(first, "") if isinstance(first, NodeId) else "" for some in (known.why, known.kinds))
    return pattern.format(*names, n=f"{number:,}", all=", ".join(names), rest=", ".join(names[1:]), refs=_count(len(finding.needs), "reference"), points="points" if len(finding.needs) == 1 else "point",
                          items=_count(len(names), "item"), packages=_count(len(names), "package"), processes=_count(len(names), "process", "processes"),
                          things=_count(len(names) - 1, "thing"), schemas=_count(len(names) - 1, "schema"),
                          circle=", and ".join(f"{one} needs {other}" for one, other in zip(names, (*names[1:], *names[:1]))), why=f", {why}" if why else "", kind=KINDS.get(kind, (kind or "schema",))[0], name=first.name if isinstance(first, NodeId) else "")


def _line(text: str, section: str, indent: str = "  ") -> str:
    """In two lines at the most, and then cut: the section has all of it."""
    return _beside(indent + text, f"> {section}", WIDTH)


def _beside(text: str, mark: str, width: int) -> str:
    """`mark` stands behind the first line, at `width`."""
    lines = wrap(text, width - 1, subsequent_indent="      ", max_lines=2, placeholder=" ...", break_on_hyphens=False, drop_whitespace=True)
    return "\n".join([f"{lines[0]:<{width}}{mark}", *lines[1:]])


def _head(text: str, plan: Plan) -> str:
    return f"{text}{' ' * max(2, WIDTH - 2 - len(text))}plan {plan.digest[:8]}"


# ---------- the page ----------

def overview(plan: Plan, done: Refreshed | None, known: Known, call: Call) -> list[str]:
    """`done`: the call that read the workspace; it says itself when it did not see all."""
    said, lacking = numbers(plan), _lacking(done)
    of = {weight: [finding for finding in plan.findings if finding.weight == weight] for weight in P.WEIGHTS}
    waits = _waits(plan, said, of[WAITS], known)
    can = ("Nobody can say if it can be carried out." if lacking else "It cannot be carried out yet." if of[STOPS] else "It waits for your answers." if of[DECIDE] else
           "Nothing stands against it but what waits." if waits else "Nothing would happen." if not plan.steps else "Nothing stands against it.")
    lines = [*lacking, _head(f"{_count(len(plan.today), 'package')} into {len(plan.packages)}. {can} Nothing was written.", plan), ""]
    for title, some in (("THIS STOPS IT", _sorts(of[STOPS], known)), (_line("YOU DECIDE, with a line in architecture.json", "lines", ""), _questions(of[DECIDE], known)), ("WHAT WOULD HAPPEN", _happens(said)),
                        ("WAITS FOR A LATER VERSION OF THIS TOOL", waits), ("GOOD TO KNOW", _sorts(of[KNOW], known))):
        lines += [title, *some, ""] if some else []
    lines.append(f"> word: this call with {call(None, 'section=word')}; with {call(None, 'of=name')} only what has to do with one package, schema or path")
    return "\n".join(lines).split("\n")


def _lacking(done: Refreshed | None) -> list[str]:
    """Why an answer is not whole. The first words of a plan then, for nothing below is sure."""
    if not done:
        return []
    still = [package for package in done.open if package not in done.unseen]
    return stale(done) + ([f"(index incomplete: a file of {', '.join(still[:3])}{' ...' if len(still) > 3 else ''} did not open or changed while it was read: something may be missing, ask again)"] if still else [])


def _sorts(findings: Iterable[Finding], known: Known) -> list[str]:
    """One line for each sort, or for each finding where every one is another matter; in the order of the plan."""
    sorts: dict[str, list[Finding]] = {}
    for finding in findings:
        sorts.setdefault(finding.what, []).append(finding)
    lines = []
    for what, same in sorts.items():
        text = TEXTS[what]
        number = len({one.about[0].node.name for one in same}) if what == P.ORDER_CHANGES else len(same)  # of that every pair of copies is one
        if text.many:
            lines.append(_line(_sentence(text.many if number > 1 else text.one, same[0], known, number), text.section))
        else:
            one = _KNOWN.get(what, text.one) if same[0].weight == KNOW else text.one
            lines += [_line(_sentence(one, finding, known), text.section) for finding in same[:3]] + [_line(f"and {len(same) - 3} more of these", text.section)] * (len(same) > 3)
    return lines


def _questions(findings: Sequence[Finding], known: Known) -> list[str]:
    lines = []
    for what in dict.fromkeys(finding.what for finding in findings):  # one line of the file answers all of a word
        same = [finding for finding in findings if finding.what == what]
        lines += [_beside(f"  {_sentence(TEXTS[what].one, finding, known)}", "not answered", WIDTH - 14) for finding in same[:3]] + [f"  and {len(same) - 3} more of these"] * (len(same) > 3)
    return lines


def _happens(said: Numbers) -> list[str]:
    parts = [f"{said.stay:,} stay"] * bool(said.stay) + [f"{said.move:,} only move"] * bool(said.move)
    parts += [f"{said.meet:,} meet another copy and become {said.become:,}"] * bool(said.meet) + [f"{said.parted:,} more {'is' if said.parted == 1 else 'are'} taken apart"] * bool(said.parted) + [f"{said.homeless:,} without a place"] * bool(said.homeless)
    wide = max([len(row.package) for row in said.rows] + [8]) + 2
    lines = [f"  {_count(said.items, 'item')}: {', '.join(parts)}"] + [f"  {'package':<{wide}}{'level':<11}{'has':>7}{'gets':>8}{'then':>8}"] * bool(said.rows)
    for row in said.rows:
        level = f"{row.level} {LEVELS.get(row.level, '')}" if row.level else "stays"
        lines.append(f"  {row.package:<{wide}}{level:<11}{format(row.has, ',') if row.has else '-':>7}{format(row.gets, ',') if row.gets else '-':>8}{row.then:>8,}"
                     + ("   new" if row.is_new else f"   {row.leaves:,} leave" if row.leaves else ""))
    lines += [_line(f"{_count(said.gone, 'package')} {'is' if said.gone == 1 else 'are'} empty then and can go", "packages")] * bool(said.gone)
    return lines + [_line(f"{_count(said.built, 'file')} of build output and {said.tools:,} that tools make go with them", "files")] * bool(said.built or said.tools)


def _waits(plan: Plan, said: Numbers, findings: Sequence[Finding], known: Known) -> list[str]:
    lines = []
    if said.folds:
        kinds = [_count(said.folds[kind], *KINDS.get(kind, (kind, kind))) for kind in sorted(said.folds, key=lambda kind: (list(KINDS).index(kind) if kind in KINDS else len(KINDS), kind))]
        lines += [_line(f"{_count(said.become, 'schema')} {'has' if said.become == 1 else 'have'} several copies that come into one package", "folds"), f"      {', '.join(kinds)}"]
    lines += _sorts([finding for finding in findings if finding.what == NO_ORDER], known)
    if said.up:
        above = ", ".join(sorted({step.part.package for step in plan.steps if isinstance(step, Split) and step.part.role != LOWER}))
        new = "" if not said.new_above else ", as a new replacing object" if said.new_above == said.up == 1 else f", for {said.new_above:,} of them as a new replacing object"
        lines.append(_line(f"{_count(said.up, 'object holds', 'objects hold')} more than columns (defaults, rights, events): that part goes up into {above}{new}", "objects"))
    if said.down:
        lines.append(_line(f"{_count(said.down, 'copy of an object changes', 'copies of objects change')} what the database holds: that goes down into {plan.levels.ground}", "objects"))
    lines += [_line(_count(said.bindings, "binding has a name that two packages use", "bindings have a name that two packages use"), "names")] * bool(said.bindings)
    lines += [_line(_count(said.texts, "folder of texts meets another one", "folders of texts meet another one"), "names")] * bool(said.texts)
    return lines + _sorts([finding for finding in findings if finding.what not in (NO_ORDER, P.ONE_PATH)], known)


# ---------- the sections ----------

class Entry(NamedTuple):
    text: str
    about: tuple[P.About, ...]  # what `of` is asked of


class Block(NamedTuple):
    title: str
    entries: list[Entry]


def section(plan: Plan, done: Refreshed | None, known: Known, name: str, of: str, limit: int, offset: int, call: Call) -> list[str]:
    """`of`: only what has to do with a package, a schema or a path; without the `name` of a section, in all of them."""
    if name and name not in SECTIONS:
        raise QueryError(f"no section {name!r}; there are {', '.join(SECTIONS)}")
    if of and not any(_is_of(plan, about, of) for about in _named(plan)):
        raise QueryError(f"{of}: no package, schema or path of this plan has this name")
    lines: list[str] = []
    for one in [name] if name else SECTIONS:
        for block in _SECTIONS[one](plan, known):
            if entries := [entry for entry in block.entries if not of or any(_is_of(plan, about, of) for about in entry.about)]:
                lines += [*[""] * bool(lines), block.title, *(f"    {entry.text}" for entry in entries)]
    asked = f"{name}: {SECTIONS[name]}" if name else "every section"
    return [*_lacking(done), _head(asked + (f"; only what has to do with {of}" if of else ""), plan), "", *(page(lines, call, limit, offset=offset, paged=True) if lines else ["  nothing"])]


def _named(plan: Plan) -> Iterator[P.About]:
    yield from (*plan.today, *plan.packages, *plan.parts)
    for finding in plan.findings:
        yield from finding.about
    yield from (step.needs for step in plan.steps if isinstance(step, Gain))


def _is_of(plan: Plan, about: P.About, of: str) -> bool:
    """An item has to do with the package it is in, and with each one a part of it goes to."""
    node = about.node if isinstance(about, Part) else about
    names = ((node.package, node.name, path_of(node), *(part.package for part in plan.parts.get(node, ()))) if isinstance(node, NodeId) else
             (node.name, node.uid) if isinstance(node, Reference) else (node,))
    return of.lower() in {name.lower() for name in names}


def _told(plan: Plan, known: Known, name: str, *but: str) -> list[Block]:
    """The findings of a section in full, each sort under its title."""
    blocks: dict[str, Block] = {}
    for finding in plan.findings:
        text = TEXTS[finding.what]
        if text.section != name or finding.what in but:
            continue
        entries = blocks.setdefault(finding.what, Block(text.title, [])).entries
        if finding.what in (P.SEES_LESS, P.SEES_MORE, P.NOT_EMPTIED, P.NOT_HERE):  # long lists: one thing a line
            entries += [Entry(f"{name_of(finding.about[0])}: {name_of(one)}", (finding.about[0], one)) for one in finding.about[1:]]
        elif finding.what in (OUTSIDE, P.COMPUTED, P.UNKNOWN_PAGE, P.APPLICATION_GOES):
            entries += [Entry(name_of(one), (one,)) for one in finding.about]
        else:
            entries.append(Entry(_sentence(text.each, finding, known), finding.about))
        entries += [Entry(f"    {_need(need, known)}", (need.source, need.target)) for need in finding.needs]
    return list(blocks.values())


def _need(need: Need, known: Known) -> str:
    how, _, column = need.via.partition(" ")
    source, target = known.kinds.get(need.source.node), known.kinds.get(need.target.node)
    phrase = f"{_VIA[how]} {column}" if column and how in _VIA else _VIA.get(how, "names")
    if source == "process" and phrase in ("names", "calls") and target in ("process", "page", "classic"):
        phrase = "calls the process" if target == "process" else "opens the page"
    return f"{name_of(need.source):<50} {phrase:<22} {name_of(need.target)}"


def _needs(finding: Finding, known: Known) -> list[Entry]:
    return [Entry(_need(need, known), (need.source, need.target)) for need in finding.needs]


def _upward(plan: Plan, known: Known) -> list[Block]:
    blocks = [Block(TEXTS[P.CIRCLE].title, [Entry(_sentence("{circle}" + ", already today" * (finding.weight == KNOW), finding, known), finding.about) for finding in plan.findings if finding.what == P.CIRCLE])]
    for finding in plan.findings:
        if finding.what in (P.LEVEL_1_NEEDS, P.UPWARD):
            way = " -> ".join(f"{package} ({plan.levels.number[package]})" if package in plan.levels.number else package for package in finding.about)
            blocks.append(Block(f"{way}, {_count(len(finding.needs), 'reference')}. Sure:", _needs(finding, known) or [Entry("no item says so, but a descriptor or dependsOn", finding.about)]))
    helps, rest = way_out(plan, known.kinds)
    blocks += [Block(f"One way out: {_count(len(helps), 'process goes', 'processes go')} down with what calls them, all of them together. For architecture.json, \"map\", \"items\":", _item_lines(helps)),
               Block("These are needed down there too, and do not belong there; the reference has to go:", [Entry(f"{path_of(node)} in {to}", (node, to)) for node, to in rest.items()])]
    return [block for block in [*blocks, *(Block(TEXTS[P.MAYBE_UPWARD].title, _needs(finding, known)) for finding in plan.findings if finding.what == P.MAYBE_UPWARD)] if block.entries]


def _item_lines(goes: Mapping[NodeId, str]) -> list[Entry]:
    return [Entry(json.dumps({"item": path_of(node), "to": to, "why": ""}, ensure_ascii=False) + ",", (node,)) for node, to in goes.items()]


def _lines(plan: Plan, known: Known) -> list[Block]:
    """What can be copied into the file: an answer for each open question, and the way out of what points upward."""
    answers: dict[str, list[Entry]] = {}
    for finding in plan.findings:
        word = {P.SEES_MORE: GAINS, P.SEES_LESS: TOGETHER}.get(finding.what, finding.what)
        if word in WORDS and word not in answers and finding.weight in (STOPS, DECIDE):
            before = plan.levels.said[word].packages if word in plan.levels.said else ()
            line = {"line": word} | ({"packages": sorted({*before, *map(name_of, finding.about)})} if word == OUTSIDE else {}) | {"by": "", "on": ""}
            asks = [TEXTS[TOGETHER].one] if word == TOGETHER else [_sentence(TEXTS[one.what].one, one, known) for one in plan.findings if one.what == finding.what]
            about = [each for one in plan.findings if one.what == finding.what for each in one.about]
            answers[word] = [Entry(ask, tuple(about)) for ask in (*asks[:3], *[f"and {len(asks) - 3} more of these"] * (len(asks) > 3), json.dumps(line, ensure_ascii=False) + ",")]
    blocks = [Block('Your answers, where it is a yes, with your name and the day. For "map", "said":', [entry for each in answers.values() for entry in each]),
              Block('A way out of what points upward. For "map", "items":', _item_lines(way_out(plan, known.kinds)[0])),
              Block('What has no place; "to" is yours to say. For "map", "items":', _item_lines({finding.about[0]: "" for finding in plan.findings if finding.what in (P.NO_RULE, P.NO_PLACE)}))]
    return [block for block in blocks if block.entries] + _told(plan, known, "lines", TOGETHER, NO_SITE)


def _packages(plan: Plan, known: Known) -> list[Block]:
    steps: dict[str, list[Gain | Drop]] = {}
    for step in plan.steps:
        if isinstance(step, Gain | Drop):
            steps.setdefault(step.package, []).append(step)
    blocks = []
    for row in numbers(plan).rows:
        entries = []
        for step in steps.get(row.package, []):
            if isinstance(step, Drop):
                entries.append(Entry(f"does not name {step.named} any more", (row.package, step.named)))
            elif step.is_here:
                why = f"{_count(len(step.because), 'reference')}, for one {' '.join(_need(step.because[0], known).split())}" if step.because else "a descriptor or dependsOn says so, or a package it takes over from"
                entries.append(Entry(f"needs {step.needs}: {why}", (row.package, step.needs)))
        outside = [step.needs for step in steps.get(row.package, []) if isinstance(step, Gain) and not step.is_here]
        entries += [Entry(f"needs from outside {', '.join(outside)}", (row.package, *outside))] * bool(outside)
        blocks.append(Block(f"{row.package}{', new' if row.is_new else ''}:", entries or [Entry("nothing new", (row.package,))]))
    homes: dict[str, dict[str, int]] = {step.package: {} for step in plan.steps if isinstance(step, Remove)}
    for node, parts in plan.parts.items():
        for part in parts if node.package in homes else ():
            homes[node.package][part.package] = homes[node.package].get(part.package, 0) + 1
    blocks.append(Block("Empty then, and where it goes:", [Entry(f"{name}: " + (", ".join(f"{number:,} to {to}" for to, number in sorted(to_.items())) or "nothing is in it"), (name, *to_)) for name, to_ in homes.items()]))
    return [block for block in blocks if block.entries] + _told(plan, known, "packages")


def _folds(plan: Plan, known: Known) -> list[Block]:
    kinds: dict[str, list[Entry]] = {}
    for step in plan.steps:
        if isinstance(step, Fold):
            pairs = ", ".join(f"{one.package} before {two.package}" for one, two in step.pairs or ())
            order = "in this order" if step.pairs is None else f"nothing orders them all{f', only {pairs}' if pairs else ''}"
            copies = ", ".join(part.node.package + f" ({part.role} part)" * bool(part.role) for part in step.parts)
            kinds.setdefault(step.kind, []).append(Entry(f"{step.parts[0].node.name} in {step.to}, {order}: {copies}", (*step.parts, step.to)))
    return [Block(f"{_count(len(entries), *KINDS.get(kind, (kind, kind)))}:", entries) for kind, entries in kinds.items()] + _told(plan, known, "folds")


def _objects(plan: Plan, known: Known) -> list[Block]:
    ways: dict[bool, list[Entry]] = {False: [], True: []}
    for step in plan.steps:
        if isinstance(step, Split):
            ways[step.part.role == LOWER].append(Entry(f"{path_of(step.part.node)}: {', '.join(step.part.words)}; {'a new copy' if step.is_new else 'to the one there'} in {step.part.package}", (step.part,)))
    return [Block(title, ways[is_down]) for title, is_down in (("How the application works goes up:", False), ("What the database holds goes down:", True)) if ways[is_down]] + _told(plan, known, "objects")


def _files(plan: Plan, known: Known) -> list[Block]:
    words = {BUILT: "of build output", TOOL: "that tools make", APPLICATION: "that describes an application"}
    going = []
    for step in plan.steps:
        if isinstance(step, Remove):
            builds = builds_of(step.files)
            sorts = [sort_of(path, builds) for path in step.files]
            going.append(Entry(f"{step.package}: " + ", ".join(f"{_count(sorts.count(sort), 'file')} {word}" for sort, word in words.items() if sort in sorts), (step.package,)))
    moves = [Entry(f"{path_of(step.item)} -> {step.to}", (step.item, step.to)) for step in plan.steps if isinstance(step, Move) and step.item.collection == "Files"]
    return _told(plan, known, "files") + [block for block in (Block("They go with their package:", going), Block("Code and files of their own that move:", moves)) if block.entries]


def _only_told(name: str) -> Callable[[Plan, Known], list[Block]]:
    return lambda plan, known: _told(plan, known, name)


_SECTIONS: dict[str, Callable[[Plan, Known], list[Block]]] = {"upward": _upward, "order": _only_told("order"), "gaps": _only_told("gaps"), "files": _files, "lines": _lines, "packages": _packages, "folds": _folds,
                                                              "names": _only_told("names"), "objects": _objects}


# ---------- the file of the map ----------

EXAMPLE = {"levels": [{"level": 1, "package": "UsrModel"}, {"level": 2, "package": "UsrData"}, {"level": 3, "package": "UsrCode"}, {"level": 4, "package": "UsrPages"}]}


def no_map(where: str) -> str:
    return f"{where} is not there: it says which package takes what. The least it can be, with your names; a package that is not there yet is made:\n{json.dumps(EXAMPLE, ensure_ascii=False)}"


def wrong_map(where: str, reasons: Sequence[str]) -> str:
    return f"{where}: {_count(len(reasons), 'thing is', 'things are')} wrong, and no plan was made:\n" + "\n".join(f"  {reason}" for reason in reasons)


CHANGED = "the workspace changed while it was read, so what was read is not all of one moment, and no plan was made; ask again"
