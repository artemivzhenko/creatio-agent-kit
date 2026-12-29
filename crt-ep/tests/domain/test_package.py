from crt_ep.domain.package.dependencies import Dependency, dependencies, find_cycles
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Reference


def package(name: str, *needs: str) -> Package:
    return Package({"UId": f"uid-{name}", "Name": name, "DependsOn": [{"UId": f"UID-{need}", "Name": need, "PackageVersion": "8.2.3"} for need in needs]})


def test_a_package_and_what_it_depends_on():
    usr = package("UsrB", "UsrA")
    assert (usr.uid, usr.name, usr.depends_on) == ("uid-UsrB", "UsrB", (Reference("UID-UsrA", "UsrA"),))
    assert Package({"UId": "u", "Name": "UsrC"}).depends_on == () and usr.version is None and Package({"PackageVersion": "1.2"}).version == "1.2"
    half = Package({"UId": "u", "Name": "UsrC", "DependsOn": [{"Name": "UsrA"}, {"UId": None, "Name": "UsrB"}]})
    assert half.depends_on == (Reference("", "UsrA"), Reference("", "UsrB"))
    assert find_cycles([half]) == []


def test_packages_have_no_cycle():
    assert find_cycles([package("UsrC", "UsrA", "UsrB"), package("UsrB", "UsrA"), package("UsrA", "UsrBase")]) == []
    [way] = find_cycles([package("UsrA", "UsrB"), package("UsrB", "UsrC"), package("UsrC", "UsrA"), package("UsrD", "UsrA")])
    needs = {"uid-usra": "uid-usrb", "uid-usrb": "uid-usrc", "uid-usrc": "uid-usra"}
    assert way == [(source, target, Dependency(0, "agreed")) for source, target in needs.items()]
    assert find_cycles([package("UsrA", "UsrA")]) == [[("uid-usra", "uid-usra", Dependency(0, "agreed"))]]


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
