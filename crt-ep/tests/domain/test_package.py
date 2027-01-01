from crt_ep.domain.package.dependencies import Dependency, dependencies, direct, find_cycles, reach
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Reference


def package(name: str, *needs: str) -> Package:
    return Package({"UId": f"uid-{name}", "Name": name, "DependsOn": [{"UId": f"UID-{need}", "Name": need, "PackageVersion": "8.2.3"} for need in needs]})


def test_a_package_and_what_it_depends_on():
    usr = package("UsrB", "UsrA")
    assert (usr.uid, usr.name, usr.depends_on) == ("uid-UsrB", "UsrB", (Reference("UID-UsrA", "UsrA"),))
    assert Package({"UId": "u", "Name": "UsrC"}).depends_on == () and usr.version is None and Package({"PackageVersion": "1.2"}).version == "1.2" and Package({}).uid == ""
    half = Package({"UId": "u", "Name": "UsrC", "DependsOn": [{"Name": "UsrA"}, {"UId": None, "Name": "UsrB"}]})
    assert half.depends_on == (Reference("", "UsrA"), Reference("", "UsrB"))
    assert find_cycles([half]) == []


def test_packages_have_no_cycle():
    assert find_cycles([package("UsrC", "UsrA", "UsrB"), package("UsrB", "UsrA"), package("UsrA", "UsrBase")]) == []
    [way] = find_cycles([package("UsrA", "UsrB"), package("UsrB", "UsrC"), package("UsrC", "UsrA"), package("UsrD", "UsrA")])
    needs = {"uid-usra": "uid-usrb", "uid-usrb": "uid-usrc", "uid-usrc": "uid-usra"}
    assert way == [(source, target, Dependency(0, "agreed")) for source, target in needs.items()]
    assert find_cycles([package("UsrA", "UsrA")]) == [[("uid-usra", "uid-usra", Dependency(0, "agreed"))]]
    knots = find_cycles([package("UsrA", "UsrB"), package("UsrB", "UsrA"), package("UsrC", "UsrD"), package("UsrD", "UsrC", "UsrA"), package("UsrE", "UsrE")])
    assert [[edge[0] for edge in way] for way in knots] == [["uid-usra", "uid-usrb"], ["uid-usrc", "uid-usrd"], ["uid-usre"]]  # one for each knot


def test_resolution_by_entry():
    source = package("UsrA", "UsrB")
    source.descriptor["DependsOn"].extend([
        {"Name": "UsrB"}, {"UId": "", "Name": "UsrB"}, {"UId": "unknown", "Name": "UsrB"},
        {"Name": "usrb"}, {"UId": "UID-UsrB", "Name": "UsrA"}, {"UId": "unknown"}
    ])
    target = package("UsrB")
    graph = dependencies([target, source])
    assert list(graph.nodes.items()) == [("uid-usrb", target), ("uid-usra", source)]
    expected = ["agreed", "no-uid", "no-uid", "mismatch", "outside", "stale-name", "outside"]
    assert graph.entries == [("uid-usra", Dependency(i, r)) for i, r in enumerate(expected)]
    assert graph.edges == [("uid-usra", "uid-usrb", Dependency(i, expected[i])) for i in (0, 1, 2, 3, 5)]


def test_what_a_package_reaches():
    """By the keys of the caller. One that is needed and not here is no way; one in a circle reaches itself."""
    packages = {"a": package("UsrA"), "b": package("UsrB", "UsrA", "UsrFar"), "c": package("UsrC", "UsrB"), "d": package("UsrD", "UsrE"), "e": package("UsrE", "UsrD", "UsrC")}
    packages["a"].descriptor["Name"] = "UsrNew"  # UsrB knows its old name, and its UId
    assert reach(packages) == {"a": set(), "b": {"a"}, "c": {"a", "b"}, "d": {*"abcde"}, "e": {*"abcde"}} and reach({}) == {}


def test_what_a_package_names():
    packages = {"a": package("UsrA", "UsrFar"), "b": package("UsrB", "UsrA", "UsrFar", "UsrB"), "c": Package({"Name": "UsrC", "DependsOn": [{"Name": "UsrA"}, {"Name": "UsrNone"}]})}
    assert direct(packages) == {"a": (set(), [Reference("UID-UsrFar", "UsrFar")]), "b": ({"a", "b"}, [Reference("UID-UsrFar", "UsrFar")]), "c": ({"a"}, [Reference("", "UsrNone")])} and direct({}) == {}


def test_a_package_without_a_uid_is_nobody():
    """Nothing finds it by a UId, and what does not say one finds no other. Its name finds it when only one has it."""
    for said in ({}, {"UId": None}, {"UId": ""}, {"UId": False}, {"UId": 0}, {"UId": []}, {"UId": "\ud800"}):
        bare = Package({"Name": "UsrBase"} | said)
        assert bare.uid == ""
        bare.check()
        far, named = Package({"UId": "u", "Name": "UsrNext", "DependsOn": [{"Name": "UsrFar"}]}), Package({"UId": "v", "Name": "UsrLast", "DependsOn": [{"Name": "UsrBase"}, {"Name": "UsrNext"}]})
        assert reach({"base": bare, "next": far}) == {"base": set(), "next": set()}, said
        assert reach({"base": bare, "next": far, "last": named, "other": Package({"Name": "UsrOther", "DependsOn": [{"Name": "UsrBase"}]})}) == {"base": set(), "next": set(), "last": {"base", "next"}, "other": {"base"}}, said
        assert [data.resolution for _, data in dependencies([bare, far, named]).entries] == ["outside", "no-uid", "no-uid"]


def test_a_name_that_is_not_there_finds_nobody():
    """A package whose name is empty is no target of an entry that says no name."""
    bare = Package({"UId": "uid-UsrBase", "Name": ""})
    for said in ({"UId": "unknown"}, {"UId": "unknown", "Name": ""}, {}):
        needs = Package({"UId": "u", "Name": "UsrNext", "DependsOn": [said, {"Name": "UsrLast"}]})
        assert reach({"base": bare, "next": needs}) == {"base": set(), "next": set()}, said
        assert [data.resolution for _, data in dependencies([bare, Package({"UId": "v", "Name": ""}), needs, package("UsrLast")]).entries] == ["outside", "no-uid"]


def test_case_only_rename():
    source = package("UsrA", "UsrB")
    source.descriptor["DependsOn"][0]["Name"] = "usrb"
    assert dependencies([source, package("UsrB")]).edges == [("uid-usra", "uid-usrb", Dependency(0, "stale-name"))]


def test_rename_preserves_the_cycle():
    packages = [package("UsrA", "UsrB"), package("UsrB", "UsrA")]
    [before] = find_cycles(packages)
    packages[1].descriptor["Name"] = "UsrC"
    [after] = find_cycles(packages)
    assert [edge[:2] for edge in after] == [edge[:2] for edge in before]
    assert after[0][2] == Dependency(0, "stale-name")


def test_ambiguous_identities():
    first, second = package("UsrA"), package("UsrB")
    second.descriptor["UId"] = first.uid.upper()
    try:
        dependencies([first, second])
    except ValueError as error:
        assert "UsrA" in str(error) and "UsrB" in str(error)
    else:
        assert False
    second = package("UsrB")
    second.descriptor["Name"] = first.name
    source = package("UsrC", "UsrA")
    assert dependencies([first, second, source]).edges == [("uid-usrc", "uid-usra", Dependency(0, "agreed"))]
    del source.descriptor["DependsOn"][0]["UId"]
    try:
        dependencies([first, second, source])
    except ValueError as error:
        assert "uid-usra" in str(error) and "uid-usrb" in str(error)
    else:
        assert False


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
