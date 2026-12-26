"""Change the supplied settings or body of one SQL script."""

from datetime import datetime

from crt_ep.application.ports.schemas import Repository
from crt_ep.application.saving import Result, finish
from crt_ep.domain.sqlscript.model import SqlScript, set_backward_compatible, set_body, set_engine, set_install_type
from crt_ep.domain.sqlscript.rules import check


def change(repository: Repository[SqlScript], name: str, now: datetime, *, dry_run: bool = False, engine: str | None = None,
           install_type: str | None = None, body: str | None = None, backward_compatible: bool | None = None) -> Result:
    opened = repository.open(name)
    if engine is not None:
        set_engine(opened.model, engine)
    if install_type is not None:
        set_install_type(opened.model, install_type)
    if body is not None:
        set_body(opened.model, body)
    if backward_compatible is not None:
        set_backward_compatible(opened.model, backward_compatible)
    return finish(opened, check, now, dry_run)
