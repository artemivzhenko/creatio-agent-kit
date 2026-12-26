"""A SQL script made in memory."""

from crt_ep.domain.schema.identity import Reference
from crt_ep.domain.schema.rules import Problem
from crt_ep.domain.sqlscript import model
from crt_ep.domain.sqlscript.rules import check

FIRST, SECOND = "5d2a1c3e-0000-4000-8000-000000000001", "5d2a1c3e-0000-4000-8000-000000000002"


def script(name="UsrDemo", body="select 1;", **more) -> model.SqlScript:
    return model.new_script(name, FIRST, body, **more)


def test_a_new_script_has_the_keys_of_the_platform_in_its_order():
    new = script(engine="oracle", install="after-data", backward_compatible=True)
    assert list(new.descriptor) == ["UId", "Name", "DBEngineType", "InstallType", "ModifiedOnUtc", "BackwardCompatibilityConfirmed", "DependsOn"]
    assert (new.uid, new.engine, new.install_type, new.backward_compatible, new.depends_on, new.body) == (FIRST, "oracle", "after-data", True, (), "select 1;")
    assert check(new) == []


def test_what_a_script_refuses():
    for act, words in ((lambda: script("Usr-Demo"), "'Usr-Demo' is not a valid script name"), (lambda: script(engine="db2"), "unknown engine db2"),
                       (lambda: script(install="now"), "unknown install type now")):
        try:
            act()
        except ValueError as error:
            assert words in str(error), error
        else:
            raise AssertionError(words)
    try:
        model.remove_dependency(script(), "UsrGone")
    except KeyError as error:
        assert "UsrDemo does not depend on UsrGone" in str(error)
    else:
        raise AssertionError("removed what is not there")


def test_a_dependency_added_twice_is_one_entry():
    new = script()
    for name, uid in (("UsrA", FIRST), ("UsrB", FIRST), ("UsrA", SECOND)):
        model.add_dependency(new, name, uid)
    assert new.depends_on == (Reference(FIRST, "UsrB"), Reference(SECOND, "UsrA"))  # the last one given wins, and goes last
    model.remove_dependency(new, "UsrB")
    assert new.depends_on == (Reference(SECOND, "UsrA"),)


def test_the_settings_of_a_script_change():
    new = script()
    model.set_engine(new, "mssql")
    model.set_install_type(new, "uninstall-app")
    model.set_backward_compatible(new, True)
    assert (new.engine, new.install_type, new.backward_compatible) == ("mssql", "uninstall-app", True)
    assert [new.descriptor[key] for key in ("DBEngineType", "InstallType", "BackwardCompatibilityConfirmed")] == [0, 3, True]


def test_the_body_keeps_line_ends_that_are_data():
    new = script()
    model.set_body(new, "select 1;\r\nselect 2;\r\n")
    assert new.body == "select 1;\nselect 2;\n"
    model.set_body(new, "select 'a\nb';\r\n")
    assert new.body == "select 'a\nb';\r\n"


def test_each_rule():
    def broken(change=lambda new: None, **given) -> list[Problem]:
        new = script(**given)
        change(new)
        return check(new)

    def put(key, value):
        return lambda new: new.descriptor.update({key: value})

    assert broken(put("UId", "x")) == [Problem("'x' is not a UId")]
    assert broken(put("Name", "UsrOther")) == [Problem("the folder is UsrDemo and the descriptor says UsrOther")]
    assert broken(put("DBEngineType", 7)) == [Problem("unknown DBEngineType 7")]
    assert broken(put("DBEngineType", "mssql")) == [Problem("unknown DBEngineType 'mssql'")]
    assert broken(put("InstallType", None)) == [Problem("unknown InstallType None")]
    assert broken(body=" \n") == [Problem("the script is empty")]
    assert broken(put("DependsOn", [{"UId": FIRST, "Name": "UsrDemo"}])) == [Problem("the script depends on itself")]
    assert broken(put("DependsOn", [{"UId": "x", "Name": "UsrA"}])) == [Problem("dependency UsrA has no valid UId")]
    assert broken(put("DependsOn", [{"UId": None, "Name": "UsrA"}])) == [Problem("dependency UsrA has no valid UId")]
    assert broken(name="UsrDemoPg", engine="mssql") == [Problem("the name ends with 'Pg' but DBEngineType is mssql", advisory=True)]
    assert broken(name="UsrDemoPostgres") == broken(name="UsrDemoPgSql") == []
    assert broken(body="select 1\nGO\n") == [Problem("'GO' is an MSSQL batch separator; PostgreSQL rejects it", advisory=True)]
    assert broken(body="select 1\nGO\n", engine="mssql") == []
    assert broken(body="do $$ begin end $$", engine="mssql") == [Problem("the body looks like PostgreSQL ($$ / plpgsql) but DBEngineType is mssql", advisory=True)]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
