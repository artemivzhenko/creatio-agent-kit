from crt_ep.domain.package.model import Package, find_cycle
from crt_ep.domain.schema.identity import Reference


def package(name: str, *needs: str) -> Package:
    return Package({"UId": f"uid-{name}", "Name": name, "DependsOn": [{"UId": f"UID-{need}", "Name": need, "PackageVersion": "8.2.3"} for need in needs]})


def test_a_package_and_what_it_depends_on():
    usr = package("UsrB", "UsrA")
    assert (usr.uid, usr.name, usr.depends_on) == ("uid-UsrB", "UsrB", (Reference("UID-UsrA", "UsrA"),))
    assert Package({"UId": "u", "Name": "UsrC"}).depends_on == ()
    half = Package({"UId": "u", "Name": "UsrC", "DependsOn": [{"Name": "UsrA"}, {"UId": None, "Name": "UsrB"}]})
    assert half.depends_on == (Reference("", "UsrA"), Reference("", "UsrB")) and find_cycle([half]) == []  # as a script answers


def test_packages_have_no_cycle():
    assert find_cycle([package("UsrC", "UsrA", "UsrB"), package("UsrB", "UsrA"), package("UsrA", "CrtBase")]) == []  # CrtBase is not here, and no matter
    way = find_cycle([package("UsrA", "UsrB"), package("UsrB", "UsrC"), package("UsrC", "UsrA"), package("UsrD", "UsrA")])
    needs = {"uid-usra": "uid-usrb", "uid-usrb": "uid-usrc", "uid-usrc": "uid-usra"}
    assert way[0] == way[-1] and len(way) == 4 and all(needs[after] == before for before, after in zip(way, way[1:]))
    assert find_cycle([package("UsrA", "UsrA")]) == ["uid-usra", "uid-usra"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
