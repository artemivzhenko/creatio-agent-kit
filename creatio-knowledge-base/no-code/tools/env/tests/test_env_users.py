"""Checks for roles.py add-user / remove-user:  python tests/test_env_users.py  (a fake environment; no site)."""

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent.parent
sys.path.insert(0, str(TOOLS))

from creatio_schemas import access  # noqa: E402
from creatio_schemas.environment import Response  # noqa: E402

ROLE = "5d2a1c3e-0000-4000-8000-000000000001"
PACKAGE = "5d2a1c3e-0000-4000-8000-000000000002"
USER_ID = "5d2a1c3e-0000-4000-8000-000000000003"


class FakeEnv:
    """Answers the SELECTs by a marker in the text and records every write."""

    def __init__(self, exists=False, licences=(), roles=({"Id": ROLE, "Name": "UsrRole"},), packages=({"Id": PACKAGE, "Name": "UsrLicence"},)):
        self.exists, self.licences, self.roles, self.packages = exists, list(licences), list(roles), list(packages)
        self.writes, self.calls = [], []
        self.url, self.net_core = "https://dev.example.com/", False

    def sql(self, text, counts=None):
        if 'from "SysLicPackage"' in text:
            return self.packages
        if 'from "SysLicUser"' in text:
            return self.licences
        if 'from "SysAdminUnit" u' in text:  # find_user
            return [{"Id": USER_ID, "login": "UsrSource", "contact": "UsrSource"}]
        if '"SysAdminUnitTypeValue" <> 4' in text:
            return self.roles
        if '"SysAdminUnitTypeValue" = 4' in text:  # remove-user
            return [{"Id": USER_ID, "ContactId": None}] if self.exists else []
        return [{"x": 1}] if self.exists else []

    def sql_exec(self, text):
        self.writes.append(text)

    def odata_insert(self, entity, values):
        self.writes.append(f"odata {entity} {values['Name']}")
        return values["Id"]

    def call_service(self, path, body=None, method="POST"):
        self.calls.append((path, body))
        return Response(200, "{}")


def raises(fn, kind, text):
    try:
        fn()
    except kind as e:
        assert text in str(e), (text, str(e))
        return
    raise AssertionError(f"expected {kind.__name__}")


def test_resolve_role_by_id_by_name_and_unknown_lists_candidates():
    env = FakeEnv()
    assert access.resolve_role(env, ROLE.upper()) == ROLE
    assert access.resolve_role(env, "usrrole") == ROLE
    raises(lambda: access.resolve_role(env, "Nope"), KeyError, "candidates: UsrRole")
    print("ok test_resolve_role_by_id_by_name_and_unknown_lists_candidates")


def test_licence_rows_like_package_none_and_ambiguous():
    env = FakeEnv(licences=[{"SysLicPackageId": PACKAGE, "Source": 2}])
    assert access.licence_rows(env, None, "UsrSource") == [{"SysLicPackageId": PACKAGE, "Source": 2}]
    assert access.licence_rows(env, "UsrLicence", None) == [{"SysLicPackageId": PACKAGE, "Source": 0}]
    assert access.licence_rows(env, None, None) == []
    env.packages.append({"Id": ROLE, "Name": "UsrLicence Plus"})
    assert access.licence_rows(env, "UsrLicence", None)[0]["SysLicPackageId"] == PACKAGE  # the exact name wins
    raises(lambda: access.licence_rows(env, "Usr", None), KeyError, "candidates")
    print("ok test_licence_rows_like_package_none_and_ambiguous")


def test_add_user_dry_run_writes_nothing_and_existing_login_stops():
    env, tmp = FakeEnv(), Path(tempfile.mkdtemp()) / "users.local.json"
    steps = access.add_user(env, "UsrNew", ["UsrRole"], tmp, dry_run=True)
    assert env.writes == [] and env.calls == [] and not tmp.exists() and steps[0].startswith("dry run")
    raises(lambda: access.add_user(FakeEnv(exists=True), "UsrNew", [], tmp), ValueError, "already exists")
    print("ok test_add_user_dry_run_writes_nothing_and_existing_login_stops")


def test_add_user_writes_the_secret_only_to_the_file_and_sends_the_endpoint_body():
    env, tmp = FakeEnv(licences=[{"SysLicPackageId": PACKAGE, "Source": 1}]), Path(tempfile.mkdtemp()) / "users.local.json"
    steps = access.add_user(env, "UsrNew", ["UsrRole", ROLE], tmp, like="UsrSource")
    entry = json.loads(tmp.read_text(encoding="utf-8"))["UsrNew"]
    assert len(entry["password"]) >= 12 and entry["createdContact"] is True
    assert entry["password"] not in "\n".join(steps + env.writes)
    (path1, body1), (path2, body2) = env.calls
    assert path1.endswith("UpdateOrCreateUser") and json.loads(body1["jsonObject"])["UserPassword"] == entry["password"]
    assert body1["roleId"] == access.ALL_EMPLOYEES and json.loads(body1["jsonObject"])["Contact"] == entry["contactId"]
    assert path2.endswith("AddUserRoles") and json.loads(body2["roleIds"]) == [ROLE]  # the two spellings of one role collapse
    assert env.writes[0] == "odata Contact UsrNew" and 'insert into "SysLicUser"' in env.writes[1] and PACKAGE in env.writes[1] and ", 1)" in env.writes[1]
    print("ok test_add_user_writes_the_secret_only_to_the_file_and_sends_the_endpoint_body")


def test_add_user_keeps_a_password_already_in_the_file_and_all_employees_adds_no_role_call():
    env, tmp = FakeEnv(), Path(tempfile.mkdtemp()) / "users.local.json"
    tmp.write_text(json.dumps({"UsrNew": "fixed-secret", "Other": {"password": "x"}}), encoding="utf-8")
    access.add_user(env, "UsrNew", [access.ALL_EMPLOYEES], tmp)
    users = json.loads(tmp.read_text(encoding="utf-8"))
    assert users["UsrNew"]["password"] == "fixed-secret" and users["Other"] == {"password": "x"}
    assert [c[0].rsplit("/", 1)[1] for c in env.calls] == ["UpdateOrCreateUser"]
    print("ok test_add_user_keeps_a_password_already_in_the_file_and_all_employees_adds_no_role_call")


def test_remove_user_deletes_the_contact_only_when_the_tool_created_it():
    tmp = Path(tempfile.mkdtemp()) / "users.local.json"
    env = FakeEnv(exists=True)
    assert access.remove_user(env, "UsrNew", tmp)[1].startswith("contact kept")
    assert not any('"Contact"' in w for w in env.writes) and any('delete from "SysAdminUnit"' in w for w in env.writes)
    tmp.write_text(json.dumps({"UsrNew": {"password": "p", "contactId": ROLE, "createdContact": True}}), encoding="utf-8")
    env = FakeEnv(exists=True)
    assert access.remove_user(env, "UsrNew", tmp)[1] == "contact deleted" and ROLE in env.writes[-1]
    assert json.loads(tmp.read_text(encoding="utf-8")) == {}  # the entry goes with the user
    raises(lambda: access.remove_user(FakeEnv(), "UsrNew", tmp), KeyError, "no user")
    print("ok test_remove_user_deletes_the_contact_only_when_the_tool_created_it")


def test_cli_with_a_clio_name_and_no_password_file_stops():
    import importlib.util
    spec = importlib.util.spec_from_file_location("roles_cli", HERE.parent / "roles.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = mod.main(["add-user", "UsrNew", "-e", "somesite"], opener=object())
    assert code == 2 and "--password-file is required" in err.getvalue(), err.getvalue()
    print("ok test_cli_with_a_clio_name_and_no_password_file_stops")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
