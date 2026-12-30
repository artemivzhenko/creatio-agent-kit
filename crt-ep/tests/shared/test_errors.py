"""Cross-layer errors live in shared/errors.py and stay ValueError."""

from crt_ep.shared import errors
from crt_ep.shared.errors import QueryError, RefusedSave, UnreadableFile


def test_shared_errors():
    defined = {name for name, value in vars(errors).items() if isinstance(value, type) and issubclass(value, BaseException)}
    assert defined == {"UnreadableFile", "RefusedSave", "QueryError"}, defined
    u = UnreadableFile("a/b.json", "not JSON")
    assert isinstance(u, ValueError) and (u.path, u.reason) == ("a/b.json", "not JSON") and str(u) == "a/b.json: not JSON"
    r = RefusedSave("a/b.json", "changed on disk")
    assert isinstance(r, ValueError) and (r.path, r.reason) == ("a/b.json", "changed on disk") and str(r) == "a/b.json: changed on disk; nothing was written"
    q = QueryError("bad regex")
    assert isinstance(q, ValueError) and str(q) == "bad regex"


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
