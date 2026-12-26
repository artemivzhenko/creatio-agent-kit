from datetime import datetime, timezone

from crt_ep.application.saving import Result
from crt_ep.application.sqlscript.change import change
from crt_ep.domain.schema.rules import Problem
from crt_ep.domain.sqlscript.model import new_script

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
UID = "5d2a1c3e-0000-4000-8000-000000000001"


class Memory:
    def __init__(self):
        self.calls = []

    def open(self, name):
        assert name == "UsrOrder"
        return self.new(new_script(name, UID, "select 1", backward_compatible=True))

    def new(self, model):
        self.model = model
        return self

    def diff(self, now):
        self.calls.append(("diff", now))
        return self.model.body

    def save(self, now):
        self.calls.append(("save", now))
        return [self.model.name]


def test_save_with_advice():
    repo = Memory()
    result = change(repo, "UsrOrder", NOW, engine="mssql", install_type="after-data", body="select $$x$$", backward_compatible=False)
    assert result == Result([Problem("the body looks like PostgreSQL ($$ / plpgsql) but DBEngineType is mssql", advisory=True)], "", ["UsrOrder"])
    assert repo.calls == [("save", NOW)]
    assert repo.model == new_script("UsrOrder", UID, "select $$x$$", "mssql", "after-data", False)


def test_preview_keeps_unspecified_settings():
    repo = Memory()
    assert change(repo, "UsrOrder", NOW, dry_run=True, body="select 2") == Result([], "select 2", [])
    assert repo.calls == [("diff", NOW)]
    assert repo.model == new_script("UsrOrder", UID, "select 2", backward_compatible=True)
    assert [problem.advisory for problem in change(repo, "UsrOrder", NOW, dry_run=True, body="select 1\nGO").problems] == [True]  # advice is shown before the save


def test_errors_stop_the_save():
    repo = Memory()
    assert change(repo, "UsrOrder", NOW, body="") == Result([Problem("the script is empty")], "", [])
    try:
        change(repo, "UsrOrder", NOW, engine="unknown")
    except ValueError as error:
        assert "unknown" in str(error)
    else:
        raise AssertionError("accepted an unknown engine")
    assert repo.calls == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
