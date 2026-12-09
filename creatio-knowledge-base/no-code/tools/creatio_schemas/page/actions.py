"""A form's actions (S67-T09): a button that calls a REST service, a handler, a `SCHEMA_DEPS` module, a page attribute with a
value, a label, one grid column's properties.

The JSON sections go through PageSchema as every writer does; the JavaScript sections (`SCHEMA_DEPS`, `SCHEMA_ARGS`,
`SCHEMA_HANDLERS`) are text, edited in place: a handler is appended to the array in the indentation of the items before it,
every other byte of the body is kept. The service button's handler is the template `assets/service_button_handler.js`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .schema import PageSchema

SDK = "@creatio-devkit/common"
TEMPLATE = Path(__file__).resolve().parent / "assets" / "service_button_handler.js"


def _raw(page: PageSchema, section: str) -> re.Match:
    m = re.search(rf"/\*\*{section}\*/(.*?)/\*\*{section}\*/", page.body, re.S)
    if not m:
        raise KeyError(f"{page.name} has no {section} section")
    return m


def _put_raw(page: PageSchema, m: re.Match, inner: str) -> None:
    page.body = page.body[:m.start(1)] + inner + page.body[m.end(1):]


def deps(page: PageSchema) -> list[tuple[str, str]]:
    """(module, argument name) of each `SCHEMA_DEPS` entry."""
    modules = json.loads(_raw(page, "SCHEMA_DEPS").group(1))
    args = [a.strip() for a in _raw(page, "SCHEMA_ARGS").group(1).strip()[1:-1].split(",") if a.strip()]
    return list(zip(modules, args + [""] * (len(modules) - len(args))))


def add_dep(page: PageSchema, module: str, alias: str) -> str:
    """`module` in `SCHEMA_DEPS` and `alias` in `SCHEMA_ARGS`; the alias the page already uses for it when it has the module."""
    have = deps(page)
    for mod, arg in have:
        if mod == module:
            return arg
    if not re.fullmatch(r"[A-Za-z_$][\w$]*", alias) or alias in {a for _, a in have}:
        raise ValueError(f"{alias!r} is not a free JavaScript name in {page.name}")
    if any(not a for _, a in have):
        raise ValueError(f"{page.name} has more SCHEMA_DEPS than SCHEMA_ARGS: add the argument by hand first")
    modules = [m for m, _ in have] + [module]
    _put_raw(page, _raw(page, "SCHEMA_DEPS"), json.dumps(modules).replace('", "', '","'))
    _put_raw(page, _raw(page, "SCHEMA_ARGS"), "(" + ", ".join([a for _, a in have] + [alias]) + ")")
    return alias


def _indent(page: PageSchema) -> tuple[str, str]:
    """(indent of the handlers array's closing bracket, one step) from the body: the `handlers:` line and the section's items."""
    line = re.search(r"(?m)^([ \t]*)\w+\s*:\s*/\*\*SCHEMA_HANDLERS\*/", page.body)
    base = line.group(1) if line else "\t\t"
    step = "\t" if "\t" in base or not base else base[: max(1, len(base) // 2)]
    return base, step


def add_handler_object(page: PageSchema, request: str, text: str) -> None:
    """Append a handler object (`{ request: ..., handler: ... }`, written at column 0) to the `SCHEMA_HANDLERS` array."""
    if any(r == request for r, _ in page.handlers()):
        raise KeyError(f"{page.name} already handles {request}: edit that handler")
    m = _raw(page, "SCHEMA_HANDLERS")
    base, step = _indent(page)
    nl = page.body_newline
    item = nl.join((base + step + line) if line else line for line in text.strip("\r\n").replace("\r\n", "\n").split("\n"))
    inner = m.group(1)
    close = inner.rstrip().rfind("]")
    head = inner[:close].rstrip()
    _put_raw(page, m, head + ("," if head.rstrip() != "[" else "") + nl + item + nl + base + "]")


def add_handler(page: PageSchema, request: str, function: str) -> None:
    """A handler for `request` whose function is `function` (`async (request, next) => {...}` as written in a file)."""
    lines = function.strip("\r\n").replace("\r\n", "\n").split("\n")
    body = "\n".join([lines[0]] + ["\t" + line if line else line for line in lines[1:]])
    add_handler_object(page, request, "{\n\trequest: " + json.dumps(request) + ",\n\thandler: " + body + "\n}")


def call_module(page: PageSchema, module: str, request: str, method: str, when: str | None = None) -> str:
    """`module` in SCHEMA_DEPS and a handler of `request` whose body is one call into `module.method(request, next)`; with `when`
    (an attribute) the call runs for that attribute's change only. `same` when the page already calls that method."""
    alias = add_dep(page, module, module)
    call = f"{alias}.{method}(request, next)"
    for req, src in page.handlers():
        if req == request and call in src:
            return "same"
    guard = f'request.attributeName === {json.dumps(when)} ? {call} : next?.handle(request)' if when else call
    add_handler(page, request, f"async (request, next) => {guard}")
    return "add"


def module_method(package: Path, module: str, method: str, request: str = "", inputs: str = "", outputs: str = "",
                  caption: str | None = None) -> str:
    """The domain module's schema in `package` (created when absent) with an empty `method` that passes the request on
    (`next.handle`), a comment holding the contract's in and out. `same` when the module has the method, `add` otherwise.
    The caller's `next` is the module's to call: a method that forgets it stops the request chain."""
    from ..files import read_text, write_text
    from ..classicui import ClassicSchema
    path = Path(package) / "Schemas" / module / f"{module}.js"
    called = f"Called on {request}.\n\t\t * " if request else ""
    stub = (f"\t\t/**\n\t\t * {called}in: {inputs or '-'}\n\t\t * out: {outputs or '-'}\n\t\t */\n"
            f"\t\t{method}: function(request, next) {{\n\t\t\treturn next.handle(request);\n\t\t}}")
    if not path.is_file():
        ClassicSchema.create_module(Path(package), module, caption)
        text, bom = read_text(path)
        write_text(path, text.replace("return {};", "return {\n" + stub + "\n\t};"), bom)
        return "add"
    text, bom = read_text(path)
    if re.search(rf"(?m)^\s*{re.escape(method)}\s*:\s*function", text):
        return "same"
    if "return {};" in text:
        write_text(path, text.replace("return {};", "return {\n" + stub + "\n\t};"), bom)
        return "add"
    close = text.rfind("\n\t};")
    if close < 0 or "return {" not in text:
        raise ValueError(f"{module} is not a plain `return {{...}}` module: add {method} by hand")
    head = text[:close].rstrip()
    write_text(path, head + ("" if head.endswith("{") else ",") + "\n" + stub + text[close:], bom)
    return "add"


def set_attribute(page: PageSchema, name: str, value) -> dict:
    """A page attribute with a value (`{name: {value: ...}}`): set where the page declares it, else added."""
    if not re.fullmatch(r"[A-Za-z_]\w*", name):
        raise ValueError(f"{name!r} is not an attribute name")
    if "SCHEMA_VIEW_MODEL_CONFIG" in page.sections:
        attrs = page.attributes_w()
    else:
        attrs = next((op["values"] for op in page.section("SCHEMA_VIEW_MODEL_CONFIG_DIFF").value
                      if op.get("operation") == "merge" and op.get("path") == ["attributes"] and name in (op.get("values") or {})), None)
        attrs = attrs if attrs is not None else page._added("attributes")
    current = attrs.get(name)
    attrs[name] = {**current, "value": value} if isinstance(current, dict) else {"value": value}
    return attrs[name]


def _caption(page: PageSchema, key: str, texts: dict[str, str]) -> str:
    first, text = next(iter(texts.items()))
    page.ensure_resource_string(key, text, first)
    for culture, text in texts.items():
        page.resources.set(f"LocalizableStrings.{key}.Value", text, [culture])
    return f"#ResourceString({key})#"


def _insert(page: PageSchema, name: str, values: dict, parent: str) -> dict:
    if page.has(name):
        raise KeyError(f"{page.name} already has an element {name}")
    op = {"operation": "insert", "name": name,
          "values": {"layoutConfig": {"column": 1, "row": page._next_row(parent), "colSpan": 1, "rowSpan": 1}, **values},
          "parentName": parent, "propertyName": "items", "index": len(page._siblings(parent))}
    page.view_config_diff.append(op)
    return op


def add_label(page: PageSchema, name: str, texts: dict[str, str], parent: str = "SideAreaProfileContainer", style: str = "body") -> dict:
    """A `crt.Label` whose caption is the page string `<Name>_caption` in each culture of `texts`."""
    return _insert(page, name, {"type": "crt.Label", "caption": _caption(page, f"{name}_caption", texts), "labelType": style,
                                "labelThickness": "default", "labelEllipsis": False, "labelColor": "auto",
                                "labelBackgroundColor": "transparent", "labelTextAlign": "start", "visible": True}, parent)


def grid_column(page: PageSchema, grid: str, column: str, readonly: bool | None = None, width: int | None = None,
                captions: dict[str, str] | None = None) -> dict:
    """One column of a grid the page writes columns for (its insert, or its merge of a lower layer's or the template's grid):
    `readonly` True sets `readonly`, False drops it; `width`; `captions` make the caption a page string (as grid-caption)."""
    op = next((o for o in page.view_config_diff if o.get("name") == grid and isinstance((o.get("values") or {}).get("columns"), list)), None)
    if op is None:
        raise KeyError(f"{page.name} writes no columns of {grid}: list-columns (a list page) or extend-grid (a lower layer's grid) first")
    cols = op["values"]["columns"]
    col = next((c for c in cols if column in (c.get("code"), c.get("path")) or str(c.get("code", "")).endswith("_" + column)), None)
    if col is None:
        raise KeyError(f"{grid} has no column {column}; it has: {', '.join(str(c.get('code')) for c in cols)}")
    if readonly is True:
        col["readonly"] = True
    elif readonly is False:
        col.pop("readonly", None)
    if width is not None:
        col["width"] = width
    if captions:
        page.grid_caption(grid, col["code"], captions)
    return col


def _payload(params: dict[str, str]) -> str:
    """The JavaScript object literal of the call: `$Attr` reads the page attribute, `$Attr.value` a lookup's id, else a literal."""
    parts = []
    for key, raw in params.items():
        if not re.fullmatch(r"[A-Za-z_]\w*", key):
            raise ValueError(f"{key!r} is not a parameter name")
        m = re.fullmatch(r"\$([A-Za-z_]\w*)(\.value)?", raw)
        if m:
            parts.append(f"{key}: (await context.{m.group(1)})" + ("?.value" if m.group(2) else ""))
        else:
            try:
                parts.append(f"{key}: {json.dumps(json.loads(raw))}")
            except ValueError:
                parts.append(f"{key}: {json.dumps(raw)}")
    return "{" + ", ".join(parts) + "}"


def add_button(page: PageSchema, name: str, captions: dict[str, str], parent: str = "SideAreaProfileContainer",
               style: str = "default", service: str | None = None, params: dict[str, str] | None = None,
               confirm: str | None = None, refresh: bool = False, visible_when: str | None = None) -> dict:
    """A `crt.Button` whose click is `usr.<Name>Request`. With `service` (`<Service>/<Method>`) the handler posts the record's
    values to `/rest/<Service>/<Method>` through `HttpClientService` (the template's text), shows a refused call's `error` in a
    dialog, reloads the main data source after success (`refresh`); `confirm` (the input's label) adds a required text input
    beside the button, sent as `comment` and cleared after success."""
    if (confirm or refresh or params) and not service:
        raise ValueError("--param, --confirm and --refresh go with --service")
    request = f"usr.{name}Request"
    values = {"type": "crt.Button", "caption": _caption(page, f"{name}_caption", captions), "color": style, "size": "medium",
              "iconPosition": "only-text", "visible": f"${visible_when}" if visible_when else True, "clicked": {"request": request}}
    op = _insert(page, name, values, parent)
    if not service:
        return op
    if not re.fullmatch(r"\w+/\w+", service):
        raise ValueError("--service is <Service>/<Method>")
    sdk = add_dep(page, SDK, "sdk")
    payload = dict(params or {"recordId": "$Id"})
    text = TEMPLATE.read_text(encoding="utf-8")
    if confirm:
        comment = f"{name}Comment"
        set_attribute(page, comment, "")
        _insert(page, f"{name}Input", {"type": "crt.Input", "label": _caption(page, f"{name}Input_label", {"en-US": confirm}),
                                      "control": f"${comment}", "labelPosition": "auto"}, parent)
        page.ensure_resource_string(f"{name}_required", f"Fill in {confirm} first.")
        payload_js = _payload(payload)[:-1] + (", " if payload else "") + "comment}"
        text = text.replace("@COMMENT@", comment).replace("@REQUIRED@", f"{name}_required")
    else:
        payload_js = _payload(payload)
    lines = []
    for line in text.split("\n"):
        for mark, keep in (("/*CONFIRM*/", bool(confirm)), ("/*REFRESH*/", refresh)):
            if line.startswith(mark):
                line = line[len(mark):] if keep else None
                break
        if line is not None:
            lines.append(line)
    text = "\n".join(lines).replace("@REQUEST@", request).replace("@SDK@", sdk).replace("@URL@", f"/rest/{service}") \
        .replace("@PAYLOAD@", payload_js).replace("@DS@", page.main_data_source())
    add_handler_object(page, request, text)
    return op


# -- the money rule of the audit ------------------------------------------------------ #

MONEY = re.compile(r"(toFixed\s*\(|Math\.round\s*\()")
PRODUCT = re.compile(r"(?:\$?context\.\w+|\w+)\s*\)?\s*[*/]\s*\(?\s*(?:await\s+)?(?:request\.)?\$?context\.\w+")


def money_handlers(page: PageSchema) -> list[str]:
    """Handlers that multiply or divide page attributes and round the result: money computed in the page, not the server."""
    return [req for req, src in page.handlers() if MONEY.search(src) and PRODUCT.search(src)]
