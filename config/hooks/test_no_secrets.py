"""Checks for the no-secrets hook:  python config/hooks/test_no_secrets.py"""

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import no_secrets as hook  # noqa: E402

# the planted values are assembled here, so this file carries no secret shape itself
TOKEN = "gh" + "p_" + "Zk4Qw9Lm2Xv7Bn5Rt8Yh3Jd6Fs1Pc0Ua9Ge7"
PASSWORD = "Tr0ub4dor" + "&3xYz"


def kinds(name, text):
    return [(n, k) for n, k in hook.scan(name, text)]


def test_a_token_a_key_and_a_jwt_are_found_with_the_line_and_never_the_value():
    assert kinds("a.md", f"line one\nexport X={TOKEN}\n") == [(2, "token")]
    assert kinds("k.txt", "-----BEGIN RSA " + "PRIVATE KEY-----") == [(1, "private key")]
    jwt = "eyJ" + "hbGciOiJIUzI1NiJ9.eyJ" + "zdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk1234"
    assert kinds("a.json", f'{{"t": "{jwt}"}}') == [(1, "jwt")]
    assert all(PASSWORD not in k for _, k in kinds("a.json", f'{{"Password": "{PASSWORD}"}}'))


def test_a_basic_auth_url_and_a_password_key_in_every_format_are_found():
    assert kinds("a.py", f'URL = "https://admin:{PASSWORD}@dev.example.com/x"') == [(1, "url with a password")]
    assert kinds("project.json", f'{{"environment": {{"password": "{PASSWORD}"}}}}') == [(1, "value of password")]
    assert kinds("a.yaml", f"db:\n  password: {PASSWORD}") == [(2, "value of password")]
    assert kinds(".env", f"CLIENT_SECRET={PASSWORD}") == [(1, "value of CLIENT_SECRET")]
    assert kinds("a.ps1", f'$password = "{PASSWORD}"') == [(1, "value of $password")]
    assert kinds("a.py", f'API_TOKEN = "{PASSWORD}"') == [(1, "value of API_TOKEN")]


def test_placeholders_code_and_ids_pass():
    for line in ['"password": "<password>"', '"password": "***"', "password: ${PASSWORD}", '"password": "changeme"',
                 'password = args.password', 'pwd = os.environ["PWD_VALUE"]', '"Password": "put-the-password-here"',
                 '"password": "abc"', '"token": "5d2a1c3e-0000-4000-8000-000000000001"', "https://user:<password>@dev.example.com",
                 "the password is stored in a vault", "cancellationToken = default", '<assemblyIdentity publicKeyToken="b77a5c561934e089"/>']:
        assert kinds("a.json", line) == [], line
    assert kinds("a.py", f"password: {PASSWORD}") == []  # a bare value in code is an expression, not a literal


def test_the_check_lists_path_and_line_and_skips_tests_and_ignored_folders():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "ok.md").write_text("UsrOrder\n", encoding="utf-8")
        (d / "bad.json").write_text(f'{{\n"secret": "{PASSWORD}"\n}}\n', encoding="utf-8")
        (d / "tests").mkdir()
        (d / "tests" / "planted.json").write_text(f'{{"secret": "{PASSWORD}"}}', encoding="utf-8")
        (d / "test_x.py").write_text(f'S = "{TOKEN}"', encoding="utf-8")
        (d / ".venv").mkdir()
        (d / ".venv" / "x.json").write_text(f'{{"secret": "{PASSWORD}"}}', encoding="utf-8")
        found = hook.check([str(d)])
        assert len(found) == 1 and found[0].endswith("bad.json:2: value of secret"), found
        assert hook.main([str(d / "ok.md")]) == 0 and hook.main([str(d / "bad.json")]) == 1


def test_framework_config_requires_file_references_for_passwords():
    name = "creatio.env.config.json"
    assert kinds(name, '{"Password": "abc"}') == [(1, "inline framework password")]
    assert kinds(name, '{"Password": "@file"}') == []
    assert kinds(name, '{"Password": ""}') == []


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
