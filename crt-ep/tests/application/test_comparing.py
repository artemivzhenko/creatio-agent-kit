"""Two workspaces on the disk held against each other: from where a schema is looked at, and every other item. The packages are written here, small; and once the made-up workspace of the plan."""

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import merge_workspace as M  # noqa: E402

from crt_ep.application.merge.comparing import OBJECT, compare, may_publish  # noqa: E402
from crt_ep.domain.schema.identity import NodeId  # noqa: E402
from crt_ep.domain.schema.state import BY_DECISION, DIFFERENT, EQUAL, NOT_KNOWN, Allowed, Key, Mark  # noqa: E402
from crt_ep.infrastructure.files.contents import OnDisk  # noqa: E402
from crt_ep.interfaces.text.state import told  # noqa: E402

ORDER, CODE, NOTE, SUM = (OBJECT, "uid-order"), *(f"c{n}000000-0000-4000-8000-000000000000" for n in range(3))
PAGE = "ClientUnitSchemaManager"


def column(uid, name, **more):
    return f'+ MetaData.Schema.D2 {json.dumps({"UId": uid, "A2": name, **more})}'


def says(uid, key, value):
    return f'+ MetaData.Schema.D2.["{uid}"].{key} {json.dumps(value)}'


class Written:
    """A workspace in a folder of its own. `needs`: {package: the packages it names}."""

    def __init__(self, folder, **needs):
        self.root = Path(folder)
        for name, others in needs.items():
            self.file(f"{name}/descriptor.json", {"Descriptor": {"UId": self.uid(name), "Name": name, "DependsOn": [{"UId": self.uid(other), "Name": other} for other in others.split()]}})

    @staticmethod
    def uid(package):
        return f"{sum(map(ord, package)):08}-0000-4000-8000-000000000000"

    def file(self, path, content):
        place = self.root / "packages" / path
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return self

    def schema(self, package, name, uid, *lines, base="", parent="uid-far", manager=OBJECT, texts=None, **files):
        self.file(f"{package}/Schemas/{name}/descriptor.json", {"Descriptor": {"UId": uid, "Name": name, "ManagerName": manager, "ExtendParent": bool(base), "Parent": {"UId": base or parent, "Name": "x"}, "ModifiedOnUtc": package}})
        self.file(f"{package}/Schemas/{name}/metadata.json", "\n".join([f'= MetaData.Schema.UId "{uid}"', f'= MetaData.Schema.B6 "{self.uid(package)}"', *lines]))
        for file, content in files.items():
            self.file(f"{package}/Schemas/{name}/{name}.{file}", content)
        if texts:
            items = "".join(f'<Item Name="{key}" Value="{value}" />' for key, value in texts.items())
            self.file(f"{package}/Resources/{name}.{'Entity' if manager == OBJECT else 'ClientUnit'}/resource.en-US.xml", f'<Resources Culture="en-US"><Group Type="String"><Items>{items}</Items></Group></Resources>')
        return self

    def copies(self, **lines):
        """`UsrOrder`: {package: its lines}, the first one its own copy."""
        for number, (package, said) in enumerate(lines.items()):
            self.schema(package, "UsrOrder", f"uid-{package}" if number else "uid-order", *said, base="uid-order" if number else "")
        return self


def held(write_before, write_after, **how):
    """`write_...`: a function that gets a folder and writes there. Nothing in them changes."""
    with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as other:
        write_before(one), write_after(other)
        files = [{path: path.read_bytes() for path in Path(folder).rglob("*") if path.is_file()} for folder in (one, other)]
        answer = compare(OnDisk(one), OnDisk(other), **how)
        assert files == [{path: path.read_bytes() for path in Path(folder).rglob("*") if path.is_file()} for folder in (one, other)]
    return answer


def seen(verdict):
    """{view: {path: (before, after)}}"""
    found = {}
    for view, one in verdict.differences:
        found.setdefault(view, {})[one.path[1:]] = one[1:]
    return found


def three(folder):
    """The example of the design: an own copy and two above it."""
    Written(folder, UsrOld1="", UsrOld5="UsrOld1", UsrOld9="UsrOld5", UsrPortal="UsrOld5", UsrApi="UsrOld1").copies(
        UsrOld1=[column(CODE, "Code", E2=1), column(NOTE, "Note")], UsrOld5=[column(SUM, "Sum", E12={"FB1": 1, "FB2": "0"}), says(NOTE, "E2", 1)], UsrOld9=[f'= MetaData.Schema.D2.["{CODE}"].E2 0'])


def parted(folder, *more):
    Written(folder, UsrModel="", UsrPages="UsrModel", UsrPortal="UsrPages", UsrApi="UsrModel").copies(
        UsrModel=[column(CODE, "Code"), column(NOTE, "Note"), column(SUM, "Sum")], UsrPages=[says(CODE, "E2", 0), says(NOTE, "E2", 1), says(SUM, "E12", {"FB1": 1, "FB2": "0"}), *more])


def test_an_object_in_two_parts_is_the_one_of_before():
    answer = held(three, parted)
    verdict = answer.verdicts[ORDER]
    code, its_sum = ("D2", (CODE,), "E2"), ("D2", (SUM,))
    assert seen(verdict)["UsrPortal"] == {code: ("1", "0")} and seen(verdict)["UsrApi"].keys() == {code, its_sum} and seen(verdict).keys() == {"UsrPortal", "UsrApi"}, seen(verdict)
    assert seen(verdict)["UsrApi"][code] == ("1", Mark.NOTHING) and [one.path[-1] for view, one in verdict.differences if one.is_more] == [(SUM,)]
    assert verdict.word == DIFFERENT and (answer.made, answer.gone) == (("UsrModel", "UsrPages"), ("UsrOld1", "UsrOld5", "UsrOld9")) and answer.names[ORDER] == "UsrOrder"
    assert held(three, parted, may_gain=True).verdicts[ORDER].word == DIFFERENT and held(three, parted, is_together=True).verdicts[ORDER].word == BY_DECISION
    for more in (says(CODE, "E22", True), f'- MetaData.Schema.D2.["{NOTE}"].E2', f'~ MetaData.Schema.D2 ["{SUM}"]'):  # the whole is never a matter of these words
        broken = held(three, lambda folder: parted(folder, more), is_together=True).verdicts[ORDER]
        assert broken.word == DIFFERENT and [view for view, _ in broken.left] == [""], (more, broken.left)


def test_a_neighbour_that_loses_a_copy():
    """Case 4 of the review: the whole still has it, and one that saw only the package below does not."""
    needs = {"UsrBase": "", "UsrLow": "UsrBase", "UsrHigh": "UsrLow", "UsrPeer": "UsrLow"}
    before = lambda folder: Written(folder, **needs).copies(UsrBase=[], UsrLow=["+ MetaData.Schema.D15 true"], UsrHigh=[])
    after = lambda folder: Written(folder, **needs).copies(UsrBase=[], UsrHigh=["+ MetaData.Schema.D15 true"])
    verdict = held(before, after).verdicts[ORDER]
    assert seen(verdict) == {view: {("D15",): ("true", Mark.BASE)} for view in ("UsrLow", "UsrPeer")} and verdict.word == NOT_KNOWN
    gone = held(lambda folder: Written(folder, **needs).copies(UsrLow=[]), lambda folder: Written(folder, **needs).copies(UsrHigh=[])).verdicts[ORDER]
    assert gone.word == DIFFERENT and {(view, one.path, one.after) for view, one in gone.left} == {(view, (), Mark.NOTHING) for view in ("UsrLow", "UsrPeer")}


def test_an_allowed_text_hides_no_order():
    """Case 8."""
    def written(text, *order):
        return lambda folder: Written(folder, UsrA="", UsrB="UsrA").schema("UsrA", "UsrOrder", "uid-order", *(column(uid, uid[:2]) for uid in order), texts={"Caption": text, "Columns.c0.Caption": "c"})
    yes = Allowed("", ("texts", "en-US", "Caption"), "below", "above", "the owner")
    every = [yes._replace(view=view) for view in ("", "UsrA", "UsrB")]
    assert held(written("below", CODE, NOTE), written("above", CODE, NOTE), allowed={ORDER: every}).verdicts[ORDER].word == BY_DECISION
    left = held(written("below", CODE, NOTE), written("above", NOTE, CODE), allowed={ORDER: every}).verdicts[ORDER]
    assert left.word == DIFFERENT and {one.path for _, one in left.left} == {("object", "D2", Key.ORDER)}


def test_an_order_nobody_gives():
    """Where it is a matter. As it was, when nothing moves; not known, when one of the two is put into another copy or into another package."""
    def beside(first, second, **needs):
        return lambda folder: Written(folder, **{"UsrBase": "", "UsrA": "UsrBase", "UsrB": "UsrBase", **needs}).copies(UsrBase=[], UsrA=[first], UsrB=[second])
    yes, no, other = "+ MetaData.Schema.D15 true", "+ MetaData.Schema.D15 7", "+ MetaData.Schema.D16 true"
    assert held(beside(yes, no), beside(yes, no)).verdicts[ORDER].word == EQUAL
    ordered = held(beside(yes, no), beside(yes, no, UsrB="UsrA")).verdicts[ORDER]
    assert ordered.reasons == ("nothing says which of two comes first: UsrA/Schemas/UsrOrder, UsrB/Schemas/UsrOrder",) and ordered.word == NOT_KNOWN
    one = lambda folder: Written(folder, UsrBase="", UsrA="UsrBase", UsrB="UsrBase").copies(UsrBase=[], UsrA=[yes, "= MetaData.Schema.D15 7"])
    assert held(beside(yes, no), one, is_together=True).verdicts[ORDER].word == NOT_KNOWN
    both = lambda folder: Written(folder, UsrBase="", UsrA="UsrBase", UsrB="UsrBase").copies(UsrBase=[], UsrA=[yes, other])
    assert held(beside(yes, other), both, is_together=True).verdicts[ORDER].word == BY_DECISION and not held(beside(yes, other), both).verdicts[ORDER].reasons


def test_an_order_is_as_open_as_it_was_only_where_all_it_hangs_on_is():
    """A1, twice. A site goes by what the packages need, and by theirs (MG-3): here the winner changes and no file of the schema does. And with the same needs one of the two says something else than before: it can be the winner."""
    def written(low, high, first="true", **needs):
        return lambda folder: Written(folder, UsrBase="", UsrLow="UsrBase", UsrHigh="UsrLow", UsrA=low, UsrB=high, **needs).copies(UsrBase=[], UsrA=[f"+ MetaData.Schema.D15 {first}"], UsrB=["+ MetaData.Schema.D15 7"])
    same = written("UsrBase", "UsrHigh")
    assert held(same, same, is_together=True).verdicts[ORDER].word == EQUAL
    for other in (written("UsrHigh", "UsrBase"), written("UsrBase", "UsrBase"), written("UsrBase", "UsrHigh", first="false"), written("UsrBase", "UsrHigh CrtFar")):
        verdict = held(same, other, is_together=True).verdicts[ORDER]
        assert verdict.word == NOT_KNOWN and "nothing says which of two comes first" in verdict.reasons[0], verdict
    longer = lambda needs: lambda folder: Written(folder, UsrBase="", UsrLow=needs, UsrFar="UsrBase", UsrA="UsrBase", UsrB="UsrLow").copies(UsrBase=[], UsrA=["+ MetaData.Schema.D15 true"], UsrB=["+ MetaData.Schema.D15 7"])
    assert held(longer("UsrBase"), longer("UsrFar"), is_together=True).verdicts[ORDER].word == NOT_KNOWN  # what one of them needs needs more


def test_an_order_hangs_on_the_whole_graph():
    """R3: a package from outside can need one of these. R6: two of one level go by their names, and that of a package is in its descriptor."""
    def written(far="", name="UsrA", **needs):
        def write(folder):
            made = Written(folder, UsrBase="", UsrBottom="", UsrLow="UsrBottom", UsrHigh="UsrLow", UsrMiddle=far, UsrA="UsrBase UsrFar", UsrB="UsrBase UsrHigh").copies(UsrBase=[], UsrA=["+ MetaData.Schema.D15 true"], UsrB=["+ MetaData.Schema.D15 7"])
            made.file("UsrA/descriptor.json", {"Descriptor": {"UId": made.uid("UsrA"), "Name": name, "DependsOn": [{"UId": made.uid(other), "Name": other} for other in ("UsrBase", "UsrFar")]}})
        return write
    assert held(written(), written(), is_together=True).verdicts[ORDER].word == EQUAL
    for other in (written(far="UsrHigh"), written(name="UsrZ")):
        assert held(written(), other, is_together=True).verdicts[ORDER].word == NOT_KNOWN


def test_two_copies_are_tried_below_another_one_as_well():
    """R2: what the last copy takes away counts, and below one more it does not. Each place shows an order the other does not show."""
    last = lambda needs: lambda folder: Written(folder, UsrBase="", UsrLow="UsrBase", UsrA="UsrBase", UsrB=needs).copies(UsrBase=[], UsrA=["- MetaData.Schema.D20.FA4"], UsrB=["= MetaData.Schema.D20.FA4 true"])
    assert "nothing says which of two comes first" in held(last("UsrBase"), last("UsrBase UsrLow"), is_together=True).verdicts[ORDER].reasons[0]
    def written(**needs):
        return lambda folder: Written(folder, **({"UsrBase": "", "UsrLow": "UsrBase", "UsrA": "UsrBase", "UsrB": "UsrBase", "UsrC": "UsrA UsrB"} | needs)).copies(
            UsrBase=[], UsrA=["= MetaData.Schema.D20.FA4 true", "- MetaData.Schema.D20.FA4"], UsrB=["= MetaData.Schema.D20.FA4 false"], UsrC=[])
    verdict = held(written(UsrA="UsrBase UsrLow"), written(UsrB="UsrBase UsrLow"), is_together=True).verdicts[ORDER]
    assert verdict.word == NOT_KNOWN and "nothing says which of two comes first" in verdict.reasons[0]


def test_a_copy_that_names_no_event_process_below_two_that_do():
    """M1 of the architect-reviewer: whose its element is hangs on the order of the two, and nothing else in them does. Where they name one process, or it names its own, no order changes that."""
    def written(deeper, two="p2", own=()):
        needs = {"UsrBase": "", "UsrLow": "UsrBase", "UsrA": "UsrBase", "UsrB": "UsrBase", "UsrC": "UsrA UsrB", deeper: "UsrBase UsrLow"}
        return lambda folder: Written(folder, **needs).copies(UsrBase=['= MetaData.Schema.EG1.UId "p0"'], UsrA=['= MetaData.Schema.EG1.UId "p1"'], UsrB=[f'= MetaData.Schema.EG1.UId "{two}"'], UsrC=[*own, f'+ MetaData.Schema.EG1.BK4 {{"UId": "{CODE}", "A3": "p1"}}'])
    verdict = held(written("UsrB"), written("UsrA"), is_together=True).verdicts[ORDER]
    assert verdict.word == NOT_KNOWN and "no event process of its own" in verdict.reasons[0]
    for same in ({"two": "p1"}, {"own": ['= MetaData.Schema.EG1.UId "p3"']}):
        assert held(written("UsrB", **same), written("UsrA", **same), is_together=True).verdicts[ORDER].word == EQUAL, same
    assert held(written("UsrA"), written("UsrA")).verdicts[ORDER].word == EQUAL


def test_the_descriptor_of_a_package_is_compared():
    """Found by the design of S78-T04: one that lost its version was `equal`. What it needs is in the views, and its date is none of anybody."""
    was = {"UId": "u", "Name": "UsrA", "PackageVersion": "1", "ModifiedOnUtc": 1, "UsrMore": [1]}
    def written(beside=None, **said):
        return lambda folder: Written(folder, UsrB="").file("UsrA/descriptor.json", {"Descriptor": {key: value for key, value in (was | said).items() if value is not None}, **({"Y": 1} | (beside or {}))})
    at = NodeId("UsrA", "Files", "descriptor.json")
    for change, path in (({"PackageVersion": None}, ("Descriptor", "PackageVersion")), ({"PackageVersion": "2"}, ("Descriptor", "PackageVersion")), ({"UsrMore": [True]}, ("Descriptor", "UsrMore")), ({"beside": {"Z": 1, "Y": 1}}, ("Z",))):
        verdict = held(written(), written(**change)).verdicts[at]
        assert held(written(), written(beside={"Y": 2})).verdicts[at].word == DIFFERENT
        assert verdict.word == DIFFERENT and [one.path for _, one in verdict.left] == [("descriptor", *path)], change
        [(view, one)] = verdict.left
        assert held(written(), written(**change), allowed={at: [Allowed(view, *one, "the owner")]}).verdicts[at].word == BY_DECISION
    assert held(written(), written(UId="v")).verdicts[at].word == DIFFERENT
    # It is followed by who it is, into another folder; and one that is gone has to be one that was to go (M17)
    gone, moved = lambda folder: Written(folder, UsrB=""), lambda **said: lambda folder: Written(folder, UsrB="").file("UsrZ/descriptor.json", {"Descriptor": {**was, **said}, "Y": 1})
    assert held(written(), gone).verdicts[at].word == DIFFERENT and at not in held(written(), gone, emptied={"UsrA"}).verdicts
    assert held(written(), moved()).verdicts[at].word == EQUAL and [one.path for _, one in held(written(), moved(Name="UsrZ"), emptied={"UsrA"}).verdicts[at].left] == [("descriptor", "Descriptor", "Name")]
    assert held(written(), written(ModifiedOnUtc=2, DependsOn=[{"UId": Written.uid("UsrB"), "Name": "UsrB"}])).verdicts[at].word == EQUAL


def test_what_an_answer_stands_on():
    """S78-T04: who publishes has to show that all of it was compared. A file that is another one when it is asked for again is none that anybody knows."""
    write = lambda folder: Written(folder, UsrA="").schema("UsrA", "UsrPage", "uid-page", manager=PAGE, js="x").file("UsrA/Files/src/a.js", "y")
    with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as other:
        write(one), write(other)
        answer = compare(OnDisk(one), OnDisk(other))
        places = {("UsrA", path) for path in ("descriptor.json", "Schemas/UsrPage/descriptor.json", "Schemas/UsrPage/metadata.json", "Schemas/UsrPage/UsrPage.js", "Files/src/a.js")}
        assert [dict(side) for side in answer.seen] == [{(package, path): hashlib.sha256((Path(one) / "packages" / package / path).read_bytes()).hexdigest() for package, path in places}] * 2 and may_publish(answer) == {}

        class Changing(OnDisk):
            times = 0

            def read(self, package, path):
                self.times += path.endswith("UsrPage/descriptor.json")
                return super().read(package, path) + b" " * (self.times if path.endswith("UsrPage/descriptor.json") else 0)
        verdicts = may_publish(compare(Changing(one), Changing(other)))
        assert verdicts.keys() == {(PAGE, "uid-page")} and "is another one than a moment ago" in verdicts[PAGE, "uid-page"].reasons[0]


def test_who_may_publish():
    """All of an answer says it: one thing that is another one, or that nobody knows, and nothing is published."""
    write = lambda text: lambda folder: Written(folder, UsrA="").file("UsrA/Files/a.js", "a").file("UsrA/Files/b.js", text)
    at = NodeId("UsrA", "Files", "Files/b.js")
    assert may_publish(held(write("b"), write("c"))).keys() == {at}
    [(view, one)] = held(write("b"), write("c")).verdicts[at].left
    assert may_publish(held(write("b"), write("c"), allowed={at: [Allowed(view, *one, "the owner")]})) == {}


def test_what_was_not_read_the_first_time_stays_unread():
    """R5: a descriptor that opens with the second try has its copy outside all the same."""
    class Late(OnDisk):
        tried = ()
        def read(self, package, path):
            if package == "UsrA" and path == "Schemas/UsrOrder/descriptor.json" and not self.tried:
                self.tried = (path,)
                raise PermissionError("not yet")
            return super().read(package, path)
    with tempfile.TemporaryDirectory() as folder:
        Written(folder, UsrBase="", UsrA="UsrBase").copies(UsrBase=[], UsrA=["+ MetaData.Schema.D15 true"])
        verdict = compare(Late(folder), Late(folder)).verdicts[NodeId("UsrA", "Schemas", "UsrOrder")]
        assert verdict.word == NOT_KNOWN and "cannot be opened: not yet" in verdict.reasons[0]


def test_a_file_a_project_names_is_no_output():
    """R7."""
    def written(body, project):
        return lambda folder: [Written(folder, UsrA="").file(f"UsrA/{path}", content) for path, content in (("Files/UsrPkg.csproj", f"<Project><ItemGroup>{project}</ItemGroup></Project>"), ("Files/bin/UsrScript.js", body), ("Files/bin/UsrPkg.dll", "x"))]
    script = NodeId("UsrA", "Files", "Files/bin/UsrScript.js")
    for named in ('<Content Include="bin/UsrScript.js" />', '<None Update="a.txt;BIN\\UsrScript.js" />', '<EmbeddedResource Include="bin/**/*.js" />', '<Reference Include="x"><HintPath>../Files/bin/UsrScript.js</HintPath></Reference>', '<Content Include="$(Far)/bin/UsrScript.js" />', '<Content Include="bin/Usr%53cript.js" />'):
        answer = held(written("a", named), written("b", named))
        assert answer.verdicts[script].word == DIFFERENT and answer.built == 2, named
    for silent in ("", '<Content Remove="bin/UsrScript.js" />'):
        assert held(written("a", silent), written("b", silent)).built == 4, silent
    assert held(written("a", "<"), written("b", "<")).verdicts[script].word == DIFFERENT  # nobody knows what it names


def test_what_the_lines_do_not_say_is_open_in_these_lines():
    """An order that names a thing twice, in both, and beside it a change somebody allowed: the lines are others, so nobody knows if that is all."""
    def written(value):
        return lambda folder: Written(folder, UsrA="").copies(UsrA=[f"+ MetaData.Schema.D15 {value}", f'~ MetaData.Schema.D2 ["{CODE}","{NOTE}","{CODE}"]'])
    yes = [Allowed(view, ("object", "D15"), "1", "2", "the owner") for view in ("", "UsrA")]
    assert held(written(1), written(1)).verdicts[ORDER].word == EQUAL
    verdict = held(written(1), written(2), allowed={ORDER: yes}).verdicts[ORDER]
    assert not verdict.left and verdict.word == NOT_KNOWN and "names one thing twice" in verdict.reasons[0]


def test_another_parent():
    """M9. Beside the one of today, or past it to what that one stands on; and a circle."""
    def written(parent, **parents):
        def write(folder):
            made = Written(folder, UsrA="")
            for name, its in {"UsrOrder": "uid-far", "UsrOther": "uid-far", **parents}.items():
                made.schema("UsrA", name, f"uid-{name}", parent=its)
            made.schema("UsrA", "UsrChild", "uid-child", parent=parent)
        return write
    child = (OBJECT, "uid-child")
    for other in ("uid-UsrOther", "uid-far"):
        verdict = held(written("uid-UsrOrder"), written(other)).verdicts[child]
        assert verdict.word == DIFFERENT and {one.path for _, one in verdict.left} >= {("parents",)}, other
    ring = written("uid-UsrOrder", UsrOrder="uid-UsrOther", UsrOther="uid-UsrOrder")
    broken = held(written("uid-UsrOrder", UsrOrder="uid-UsrOther"), ring).verdicts[child]
    assert broken.word == DIFFERENT and any("parents in a circle" in reason for reason in broken.reasons) and held(ring, ring).verdicts[child].word == EQUAL


def test_who_sees_only_the_parent_sees_nothing_of_the_child():
    """L1: a package that gains it gains a whole schema."""
    def written(needs):
        return lambda folder: Written(folder, UsrA="", UsrB="UsrA", UsrC=needs).schema("UsrA", "UsrOrder", "uid-order", column(CODE, "Code")).schema("UsrB", "UsrChild", "uid-child", parent="uid-order")
    verdict = held(written("UsrA"), written("UsrA UsrB"), may_gain=True).verdicts[OBJECT, "uid-child"]
    assert verdict.word == BY_DECISION and [(view, one.path, one.is_more) for view, one in verdict.differences] == [("UsrC", (), True)]


def test_a_file_is_what_is_in_it():
    """M3 and M4: blanks, a name that metadata has as well, and what looks like the output of a build where nobody builds."""
    def written(project="", **more):
        def write(folder):
            made = Written(folder, UsrA="")
            for path, content in {"Files/UsrBanner.txt": " ", "Files/UsrPkg/metadata.json": json.dumps({"UsrSettings": {"A5": made.uid("UsrA")}}), "Files/UsrPkg/descriptor.json": '{"UsrSettings": {"ModifiedOnUtc": 1}}', "Files/bin/UsrScript.js": "a",
                                  "Files/UsrBundle.cache": "a", "Schemas/UsrX/descriptor.json": {"Descriptor": {"UId": "uid-x", "Name": "UsrX", "ManagerName": PAGE}}, "Schemas/UsrX/UsrX.less": "", **more, **({project: "<Project/>"} if project else {})}.items():
                made.file(f"UsrA/{path}", content)
        return write
    for path, content in {"Files/UsrBanner.txt": "\n", "Files/UsrPkg/metadata.json": '{"UsrSettings": {"A5": "x"}}', "Files/UsrPkg/descriptor.json": '{"UsrSettings": {"ModifiedOnUtc": 2}}', "Files/bin/UsrScript.js": "b", "Files/UsrBundle.cache": "b"}.items():
        answer = held(written(), written(**{path: content}))
        assert {key for key, verdict in answer.verdicts.items() if verdict.word != EQUAL} == {NodeId("UsrA", "Files", path)} and not answer.built, path
    assert held(written(), written(**{"Schemas/UsrX/UsrX.less": " "})).verdicts[PAGE, "uid-x"].word == DIFFERENT
    built = held(written("Files/UsrA.csproj"), written("Files/UsrA.csproj", **{"Files/bin/UsrScript.js": "b"}))
    assert {verdict.word for verdict in built.verdicts.values()} == {EQUAL} and built.built == 4  # said and not compared


def test_what_cannot_be_opened_ends_nothing_else():
    """M13. Nobody knows what is in it, so it is not as it was either."""
    class Closed(OnDisk):
        def read(self, package, path):
            if "UsrOrder" in path and path.endswith("metadata.json"):
                raise PermissionError("closed")
            return super().read(package, path)
    with tempfile.TemporaryDirectory() as folder:
        Written(folder, UsrA="").copies(UsrA=["+ MetaData.Schema.D15 true"]).schema("UsrA", "UsrOther", "uid-other")
        side = Closed(folder)
        verdicts = compare(side, side).verdicts
        assert verdicts[ORDER].word == NOT_KNOWN and "cannot be opened: closed" in verdicts[ORDER].reasons[0] and verdicts[OBJECT, "uid-other"].word == EQUAL
        for broken in ('{"MetaData": {"Schema": []}}', '{"MetaData": {"Schema": {"EG1": 7}}}'):
            Written(folder).file("UsrA/Schemas/UsrOrder/metadata.json", broken)
            assert {verdict.word for verdict in compare(OnDisk(folder), OnDisk(folder)).verdicts.values()} == {EQUAL}


def test_what_changes_below_changes_what_stands_on_it():
    """A schema nobody touched, whose parent in another package got a copy more."""
    def written(*more):
        def write(folder):
            made = Written(folder, UsrA="", UsrB="UsrA").copies(UsrA=[column(CODE, "Code")]).schema("UsrB", "UsrChild", "uid-child", column(NOTE, "Note"), parent="uid-order")
            if more:
                made.schema("UsrB", "UsrOrder", "uid-above", *more, base="uid-order")
        return write
    answer = held(written(), written(says(CODE, "E2", 1)))
    child = answer.verdicts[OBJECT, "uid-child"]
    assert child.word == DIFFERENT and seen(child) == {"": {("D2", (CODE,), "E2"): (Mark.NOTHING, "1")}, "UsrB": {("D2", (CODE,), "E2"): (Mark.NOTHING, "1")}}


def test_the_first_copy_above_raises_events():
    away = [f"- MetaData.Schema.D20.FA{number}" for number in (12, 11)]
    written = lambda quiet: lambda folder: Written(folder, UsrA="", UsrB="UsrA").copies(**{"UsrA": away, **({"UsrB": []} if quiet else {})})
    verdict = held(written(False), written(True)).verdicts[ORDER]
    lines = told("UsrOrder", verdict)
    assert verdict.word == NOT_KNOWN and lines[0] == "UsrOrder: not known" and lines[1].startswith("  raises Saved, Saving again, if its parent does:") and "(MG-34)" in lines[1] and "seen from UsrB: raises" in lines[2] and len(lines) == 3


def test_what_a_parent_takes_away_from_its_events_never_reaches_a_child():
    """The platform asks for the last copy of the whole row, parents and child together (`SchemaManager.ActualizeSchemaMetaDataInternal`), and a child has a copy of its own on top. Run on 8.3.2 (MG-38): the child raises all seven events
    when its parent takes them away, and when the parent gets a first copy above its own. So the child is equal, and only the parent is not."""
    child, gone, override = (OBJECT, "uid-child"), "- MetaData.Schema.D20.FA12", f'+ MetaData.Schema.EG1.B1.["{CODE}"].C2 true'
    def written(own, *above, child_says=()):
        def write(folder):
            made = Written(folder, UsrA="", UsrB="UsrA", UsrC="UsrB").copies(UsrA=own, **dict(zip(("UsrB",), above))).schema("UsrC", "UsrChild", "uid-child", *child_says, parent="uid-order")
            return made
        return write
    for one, other in ((written([gone]), written([])), (written([gone]), written([gone], [])), (written([override]), written([]))):
        verdicts = held(one, other).verdicts
        assert verdicts[child].word == EQUAL and verdicts[ORDER].word == NOT_KNOWN
    for line in ("- MetaData.Schema.D15", "= MetaData.Schema.D20.FA12 false"):  # every other line does, also one that says it is off
        assert held(written([line]), written([])).verdicts[child].word == NOT_KNOWN, line
    assert held(written([gone]), written(["= MetaData.Schema.D20.FA12 false"])).verdicts[child].word == NOT_KNOWN  # so who writes the one for the other changes the children
    assert held(written([], child_says=[gone]), written([])).verdicts[child].word == NOT_KNOWN


def test_copies_that_do_not_say_who_they_are():
    """Two own ones, one that does not say what it replaces, one that replaces a copy and not the original: then nobody knows what stands above what."""
    def written(**bases):
        def write(folder):
            made = Written(folder, UsrA="", UsrB="UsrA", UsrC="UsrB")
            for package, base in {"UsrA": "", "UsrB": "uid-order", **bases}.items():
                made.schema(package, "UsrOrder", "uid-order" if not base else f"uid-{package}", base=base)
            return made
        return write
    good = written()
    for bases, words in (({"UsrC": ""}, "several own copies"), ({"UsrC": "uid-UsrB"}, "replaces a copy that replaces another")):
        reasons = [reason for verdict in held(good, written(**bases), is_together=True).verdicts.values() for reason in verdict.reasons]
        assert reasons and all(words in reason for reason in reasons), (bases, reasons)
    nameless = lambda folder: good(folder).file("UsrC/Schemas/UsrOrder/descriptor.json", {"Descriptor": {"UId": "uid-c", "Name": "UsrOrder", "ManagerName": OBJECT, "ExtendParent": True}})
    assert held(good, nameless).verdicts[OBJECT, "uid-c"].reasons[0].startswith("does not say what it replaces")


def test_what_moves_as_it_is():
    """A page, a process, a binding, a script, a file, and strings of a schema that is elsewhere. Who is no schema is found by the step of the plan: not named, it is gone here and new there. The day of a save and the package are
    no difference; the same UId in a text is one."""
    def written(package, body="a", told_in="A5", **more):
        def write(folder):
            made = Written(folder, UsrOld="", UsrNew="")
            made.schema(package, "UsrPage", "uid-page", f'= MetaData.Schema.A5 "{made.uid(package)}"', manager=PAGE, js=body, texts={"Caption": "x"})
            made.file(f"{package}/Schemas/UsrFlow/descriptor.json", {"Descriptor": {"UId": "uid-flow", "Name": "UsrFlow", "ManagerName": "ProcessSchemaManager"}})
            made.file(f"{package}/Schemas/UsrFlow/metadata.json", {"MetaData": {"Schema": {"UId": "uid-flow", "B6": made.uid(package), "BK4": [{told_in: made.uid(package)}]}}})
            made.file(f"{package}/Data/UsrRows/descriptor.json", {"Descriptor": {"UId": "rows", "Name": "UsrRows", "ModifiedOnUtc": package}})
            made.file(f"{package}/SqlScripts/UsrDo/descriptor.json", {"SqlScript": {"UId": "do", "Name": "UsrDo"}})
            made.file(f"{package}/Files/src/a.js", "a")
            made.file(f"{package}/Resources/UsrFar.Entity/resource.ru-RU.xml", '<Resources Culture="ru-RU"><Group Type="String"><Items><Item Name="a" Value="b" /></Items></Group></Resources>')
            for path, content in more.items():
                made.file(f"{package}/{path}", content)
        return write
    nodes = {NodeId("UsrOld", *place): NodeId("UsrNew", *place) for place in (("Data", "UsrRows"), ("SqlScripts", "UsrDo"), ("Files", "Files/src/a.js"), ("Resources", "UsrFar.Entity"))}
    page, flow, both = (PAGE, "uid-page"), ("ProcessSchemaManager", "uid-flow"), {NodeId(package, "Files", "descriptor.json") for package in ("UsrOld", "UsrNew")}
    moved = held(written("UsrOld"), written("UsrNew"), moves=nodes, is_together=True)
    assert set(moved.verdicts) == {page, flow, *nodes, *both} and {moved.verdicts[node].word for node in nodes} == {EQUAL} and not [one for key in (page, flow) for view, one in moved.verdicts[key].differences if not view]
    unnamed = held(written("UsrOld"), written("UsrNew")).verdicts
    assert all(unnamed[place].word == DIFFERENT for pair in nodes.items() for place in pair)
    assert held(written("UsrOld"), written("UsrOld"), moves=dict.fromkeys(nodes)).verdicts.keys() == {page, flow, *nodes, *both}  # taken away, it says, and there it is
    assert held(written("UsrOld"), written("UsrOld", body="b")).verdicts[page].word == DIFFERENT
    told_of = [held(written("UsrOld", told_in=key), written("UsrNew", told_in=key), moves=nodes, is_together=True).verdicts[flow].left for key in ("A5", "FB2")]
    assert not told_of[0] and [one.path for _, one in told_of[1]] == [("copies", "1", "metadata.json")]


def test_a_page_put_together_is_another_one():
    """Nobody can replay a page yet."""
    def written(*copies):
        def write(folder):
            made = Written(folder, UsrA="", UsrB="UsrA")
            for package in copies:
                made.schema(package, "UsrPage", f"uid-{package}", base="uid-stock", manager=PAGE, js=package)
        return write
    assert held(written("UsrA", "UsrB"), written("UsrA", "UsrB")).verdicts[PAGE, "uid-stock"].word == EQUAL
    assert held(written("UsrA", "UsrB"), written("UsrB"), is_together=True).verdicts[PAGE, "uid-stock"].word == DIFFERENT


def test_what_nobody_can_read():
    """Untouched it is as it was, and next to it everything else has its answer. One that is mended or broken is another one."""
    def written(descriptor="{", strings="<x"):
        def write(folder):
            made = Written(folder, UsrA="").copies(UsrA=["+ MetaData.Schema.D15 true"])
            made.file("UsrA/Schemas/UsrBroken/descriptor.json", descriptor)
            made.file("UsrA/Resources/UsrOrder.Entity/resource.en-US.xml", strings)
        return write
    broken = NodeId("UsrA", "Schemas", "UsrBroken")
    same = held(written(), written()).verdicts
    assert {same[key].word for key in (broken, ORDER)} == {EQUAL}
    assert held(written(), written("{ ")).verdicts[broken].word == DIFFERENT
    mended = held(written(), written(strings="<Resources/>")).verdicts[ORDER]
    assert mended.word == DIFFERENT and "resource.en-US.xml cannot be read" in mended.reasons[0]


def test_the_made_up_workspace_against_itself_and_with_one_byte_changed():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        one, other = Path(folder) / "one", Path(folder) / "other"
        M.write(one)
        shutil.copytree(one, other)
        assert {verdict.word for verdict in compare(OnDisk(one), OnDisk(other)).verdicts.values()} == {EQUAL}
        body = next(other.glob("packages/*/Schemas/UsrThing*_FormPage/*.js"))
        body.write_text(body.read_text(encoding="utf-8") + " ", encoding="utf-8")
        answer = compare(OnDisk(one), OnDisk(other))
        assert [answer.names[key] for key, verdict in answer.verdicts.items() if verdict.word != EQUAL] == [body.stem]


def test_keys_nobody_knows_are_counted():
    written = lambda folder: Written(folder, UsrA="").copies(UsrA=[column(CODE, "Code", Z1=1), "+ MetaData.Schema.Z2 1"])
    assert dict(held(written, written).unknown) == {"Z2": 1, "D2.Z1": 1}


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
