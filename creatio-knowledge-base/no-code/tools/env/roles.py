#!/usr/bin/env python3
"""Who is in a role, which roles a user has, and which users are missing from a role - the closure, nested roles included.

    python roles.py members -e <env> <Role> [--units]
    python roles.py user    -e <env> <login or contact name>
    python roles.py diff    -e <env> <Role> <user>[,<user>...]
    python roles.py add-user    <login> --role <role> [--role ...] [--licence <package>|--licence-like <user>] [--contact <name>]
                                [--password-file <path>] [--dry-run] -e <project.json|clio name>
    python roles.py remove-user <login> [--password-file <path>] -e <project.json|clio name>

Reads `SysAdminUnitInRole` (what the platform resolves), never `SysUserInRole` (direct members only). `diff` exits 1
when a user is not in the role; 2 on a usage error or an unknown role or user.

`add-user` writes a test user: the secret is generated (or read from the file) and lives only in the password file
(`users.local.json` beside the project.json; a bare clio name needs `--password-file`); the output never shows it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from creatio_schemas.access import add_user, remove_user, render_members, render_roles, role_diff, role_members, user_roles  # noqa: E402
from creatio_schemas.environment import open_environment  # noqa: E402


def main(argv=None, **env_kw) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = p.add_subparsers(dest="command", required=True, metavar="command")
    members = commands.add_parser("members", help="the users (and with --units the units) a role reaches")
    members.add_argument("role")
    members.add_argument("--units", action="store_true", help="organization units and roles too, not only users")
    user = commands.add_parser("user", help="the roles a user has, direct or through another unit")
    user.add_argument("user")
    diff = commands.add_parser("diff", help="the users of a list who are not in the role (exit 1)")
    diff.add_argument("role")
    diff.add_argument("users", help="comma-separated logins or contact names")
    add = commands.add_parser("add-user", help="a test user with a password, roles and a licence (the password goes to the password file)")
    add.add_argument("login")
    add.add_argument("--role", action="append", default=[], help="a role Id or name; repeatable")
    add.add_argument("--contact", help="the contact's name (default: the login)")
    add.add_argument("--licence", help="a SysLicPackage name")
    add.add_argument("--licence-like", help="copy the SysLicUser rows of this user")
    add.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    remove = commands.add_parser("remove-user", help="delete the user's rows; the contact only when add-user created it")
    remove.add_argument("login")
    for sub in (add, remove):
        sub.add_argument("--password-file", help="JSON map login -> {password, ...}; default users.local.json beside the project.json")
    for sub in (members, user, diff, add, remove):
        sub.add_argument("-e", "--env", help="clio environment name, or a project.json path")
        sub.add_argument("--project", help="project.json")
    a = p.parse_args(argv)
    try:
        if a.env and a.env.lower().endswith(".json") and Path(a.env).is_file():
            a.project, a.env = a.env, None
        if a.command in ("add-user", "remove-user"):
            pf = Path(a.password_file) if a.password_file else Path(a.project).resolve().parent / "users.local.json" if a.project else None
            if pf is None:
                raise ValueError("--password-file is required when --env is a clio name (no project.json folder to keep the secrets in)")
        env = open_environment(a.env, a.project, **env_kw)
        if a.command in ("add-user", "remove-user"):
            if a.command == "remove-user":
                print("\n".join(remove_user(env, a.login, pf)))
                return 0
            if not (a.licence or a.licence_like):
                print("warning: no licence - the user may be unable to log in", file=sys.stderr)
            print("\n".join(add_user(env, a.login, a.role, pf, a.contact, a.licence, a.licence_like, a.dry_run)))
            if not a.dry_run:
                from creatio_schemas.environment import Environment
                pw = json.loads(pf.read_text(encoding="utf-8-sig"))[a.login]["password"]
                Environment(env.url, a.login, pw, env.net_core).login()
                print("login ok")
            return 0
        if a.command == "members":
            print(render_members(role_members(env, a.role, a.units)))
        elif a.command == "user":
            print(render_roles(user_roles(env, a.user)))
        else:
            result = role_diff(env, [u.strip() for u in a.users.split(",") if u.strip()], a.role)
            print(f"in {a.role}: {', '.join(result['present']) or '-'}\nnot in {a.role}: {', '.join(result['missing']) or '-'}")
            return 1 if result["missing"] else 0
    except (ValueError, KeyError, FileNotFoundError, RuntimeError) as e:
        print(f"error: {e.args[0] if e.args else e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # S33-T09: a Cyrillic caption must not need PYTHONIOENCODING
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    sys.exit(main())
