"""What a SQL script must be before it is installed."""

from __future__ import annotations

import re

from crt_ep.domain.schema.identity import is_uid
from crt_ep.domain.schema.rules import Problem, check_identity

from .model import ENGINES, INSTALL_TYPES, SqlScript

# engine words a name may end with (the platform's own scripts: ...MSSql / ...Oracle / ...PostgreSql)
_ENDINGS = {"mssql": "mssql", "oracle": "oracle", "postgresql": "postgresql", "pgsql": "postgresql", "postgres": "postgresql", "pg": "postgresql"}
_ENDING = re.compile(r"(mssql|oracle|postgresql|pgsql|postgres|pg)$", re.I)


def check(script: SqlScript) -> list[Problem]:
    problems = check_identity(script.name, script.identity)
    if script.engine not in ENGINES:
        problems.append(Problem(f"unknown DBEngineType {script.engine}"))
    if script.install_type not in INSTALL_TYPES:
        problems.append(Problem(f"unknown InstallType {script.install_type}"))
    if not script.body.strip():
        problems.append(Problem("the script is empty"))
    ending = _ENDING.search(script.name)
    if ending and _ENDINGS[ending[1].lower()] != script.engine:
        problems.append(Problem(f"the name ends with {ending[1]!r} but DBEngineType is {script.engine}", advisory=True))
    if script.name in [needed.name for needed in script.depends_on]:
        problems.append(Problem("the script depends on itself"))
    problems += [Problem(f"dependency {needed.name} has no valid UId") for needed in script.depends_on if not is_uid(needed.uid)]
    if script.engine == "postgresql" and re.search(r"\bGO\s*$", script.body, re.M):
        problems.append(Problem("'GO' is an MSSQL batch separator; PostgreSQL rejects it", advisory=True))
    if script.engine == "mssql" and re.search(r"\$\$|\bplpgsql\b", script.body, re.I):
        problems.append(Problem("the body looks like PostgreSQL ($$ / plpgsql) but DBEngineType is mssql", advisory=True))
    return problems
