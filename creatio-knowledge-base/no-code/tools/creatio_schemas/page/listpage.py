"""A list page's own grid (S67-T08): the `DataTable` columns, lookup and date quick filters, the default sorting.

A list page (parent ListPageV2Template or ListPageV3Template) inherits `DataTable` (a `crt.DataGrid` over the `Items`
collection of `PDS`) and the filter bar `LeftFilterContainerInner` from its template. The page changes them with
operations of its own, in the shape of the 8.3.2 site export of a list page:

- columns: a `merge` of `DataTable` whose `columns` replace the template's, each `PDS_<Column>` with a page-string caption,
  and the `PDS_<Column>` paths under `["attributes", "Items", "viewModelConfig", "attributes"]`;
- a quick filter: an `insert` of `crt.QuickFilter` into the filter bar whose `_filterOptions` expose `<Name>_Items`, and that
  attribute registered in `["attributes", "Items", "modelConfig"]` `filterAttributes` (the template's filters repeated: a merge
  replaces the array);
- sorting: `sortingConfig` in the same `modelConfig` merge.
"""

from __future__ import annotations

from ..files import new_uid
from .catalog import LIST_FILTERS, LIST_TEMPLATES
from .schema import DESIGNER_DVT_CODE, PageSchema

GRID, ITEMS, PRIMARY, FILTER_BAR = "DataTable", "Items", "PDS", "LeftFilterContainerInner"
FIRST_FILTER_INDEX = 2  # the template's search and tag filters come first in the bar
MODEL = ["attributes", ITEMS, "modelConfig"]
VIEW_ATTRS = ["attributes", ITEMS, "viewModelConfig", "attributes"]


def _ops(page: PageSchema) -> list:
    """The view model diff of a list page; anything else is refused."""
    parent = (page.descriptor.data.get("Parent") or {}).get("Name")
    if parent not in LIST_TEMPLATES:
        raise ValueError(f"{page.name} is not a list page (parent {parent}; expected {' or '.join(LIST_TEMPLATES)})")
    if "SCHEMA_VIEW_MODEL_CONFIG_DIFF" not in page.sections:
        raise ValueError(f"{page.name} has no viewModelConfigDiff section: a list page in the object form is not written here")
    return page.section("SCHEMA_VIEW_MODEL_CONFIG_DIFF").value


def _columns(page: PageSchema, names: list[str]) -> dict:
    entity = page.entity
    if not entity:
        raise KeyError(f"{page.name} has no {PRIMARY} object")
    known = page.workspace.columns(entity)
    missing = [c for c in names if c not in known]
    if missing:
        raise KeyError(f"{entity} has no column {', '.join(missing)}; it has: {', '.join(sorted(known))}")
    return known


def _grid_merge(page: PageSchema) -> dict | None:
    return next((op for op in page.view_config_diff if op.get("name") == GRID and op.get("operation") == "merge"), None)


def list_columns(page: PageSchema, columns: list[str], captions: dict[str, str] | None = None,
                 widths: dict[str, int] | None = None, culture: str = "en-US") -> dict:
    """Replace the page's own `DataTable` columns with `columns` (in this order): the `merge` of `DataTable`, the `PDS_<Column>`
    view model paths (those of dropped columns removed), a page string per caption (`captions`, else the column's caption).
    A column the page had keeps its id and its other keys (readonly, width)."""
    ops = _ops(page)
    known = _columns(page, columns + list(captions or {}) + list(widths or {}))
    if len(set(columns)) != len(columns):
        raise ValueError("a column is named twice")
    names = page._captions_of(page.entity)
    grid = _grid_merge(page)
    old = {c.get("code"): c for c in ((grid or {}).get("values") or {}).get("columns") or [] if isinstance(c, dict)}
    out = []
    for c in columns:
        code, (kind, ref) = f"{PRIMARY}_{c}", known[c]
        col = {"id": (old.get(code) or {}).get("id") or new_uid(), "code": code, "caption": f"#ResourceString({code})#",
               "dataValueType": DESIGNER_DVT_CODE.get(kind, 1), **({"referenceSchemaName": ref} if ref else {})}
        col.update({k: v for k, v in (old.get(code) or {}).items() if k not in col and k != "referenceSchemaName"})
        if widths and c in widths:
            col["width"] = widths[c]
        out.append(col)
        text = (captions or {}).get(c)
        page.ensure_resource_string(code, text or names.get(c) or c, culture)
        if text:
            page.resources.set(f"LocalizableStrings.{code}.Value", text, [culture])
    if grid is None:
        grid = {"operation": "merge", "name": GRID, "values": {"columns": out}}
        page.view_config_diff.append(grid)
    else:
        grid.setdefault("values", {})["columns"] = out
    attrs = page._merge_values(ops, VIEW_ATTRS, True)
    for key in [k for k in attrs if k.startswith(PRIMARY + "_") and k[len(PRIMARY) + 1:] not in columns]:
        del attrs[key]
    for c in columns:
        attrs[f"{PRIMARY}_{c}"] = {"modelConfig": {"path": f"{PRIMARY}.{c}"}}
    return grid


def _filter_list(page: PageSchema) -> list:
    model = page._merge_values(_ops(page), MODEL, True)
    return model.setdefault("filterAttributes", [{"name": n, "loadOnChange": True} for n in LIST_FILTERS])


def _exposed(op: dict) -> str | None:
    expose = (((op.get("values") or {}).get("_filterOptions") or {}).get("expose") or [{}])[0]
    return expose.get("attribute")


def add_quick_filter(page: PageSchema, column: str, captions: dict[str, str] | None = None, name: str | None = None) -> dict:
    """A quick filter on `column` of the page's object: `lookup` for a lookup column (multi-select is built in), `date-range` for a
    date; the insert into the filter bar, its caption as a page string, its `<Name>_Items` registered in `filterAttributes`."""
    _ops(page)
    kind, ref = _columns(page, [column])[column]
    name = name or f"QuickFilterBy{column}"
    if page.has(name):
        raise KeyError(f"{page.name} already has an element {name}")
    key = f"{name}_config_caption"
    config = {"caption": f"#ResourceString({key})#", "hint": ""}
    if kind == "Lookup":
        ftype = "lookup"
        config.update(icon="filter-column-icon", iconPosition="left-icon", defaultValue=[], entitySchemaName=ref, recordsFilter=None)
    elif kind in ("Date", "DateTime"):
        ftype = "date-range"
        config.update(icon="date", iconPosition="left-icon")
    else:
        raise ValueError(f"{column} is a {kind} column: a quick filter takes a lookup or a date column")
    captions = captions or {"en-US": page._captions_of(page.entity).get(column) or column}
    first, text = next(iter(captions.items()))
    page.ensure_resource_string(key, text, first)
    for culture, text in captions.items():
        page.resources.set(f"LocalizableStrings.{key}.Value", text, [culture])
    own = [op for op in page.view_config_diff if op.get("operation") == "insert" and op.get("parentName") == FILTER_BAR]
    op = {"operation": "insert", "name": name,
          "values": {"type": "crt.QuickFilter", "filterType": ftype, "config": config,
                     "_filterOptions": {"expose": [{"attribute": f"{name}_{ITEMS}", "converters": [{
                         "converter": "crt.QuickFilterAttributeConverter",
                         "args": [{"target": {"viewAttributeName": ITEMS, "filterColumn": column}, "quickFilterType": ftype}]}]}],
                         "from": f"{name}_Value"},
                     "visible": True},
          "parentName": FILTER_BAR, "propertyName": "items", "index": FIRST_FILTER_INDEX + len(own)}
    page.view_config_diff.append(op)
    registered = _filter_list(page)
    if not any(f.get("name") == f"{name}_{ITEMS}" for f in registered):
        registered.append({"name": f"{name}_{ITEMS}", "loadOnChange": True})
    return op


def remove_quick_filter(page: PageSchema, name: str) -> None:
    """Drop a quick filter of the page (its name, or the column it filters) and its `filterAttributes` entry."""
    _ops(page)
    chips = [op for op in page.view_config_diff if (op.get("values") or {}).get("type") == "crt.QuickFilter" and op.get("operation") == "insert"]
    op = next((c for c in chips if c.get("name") == name), None) or next(
        (c for c in chips if (((c["values"].get("_filterOptions") or {}).get("expose") or [{}])[0].get("converters") or [{}])[0]
         .get("args", [{}])[0].get("target", {}).get("filterColumn") == name), None)
    if op is None:
        raise KeyError(f"{page.name} has no quick filter {name}; it has: {', '.join(c['name'] for c in chips) or 'none'}")
    page.view_config_diff.remove(op)
    attr = _exposed(op)
    registered = _filter_list(page)
    registered[:] = [f for f in registered if f.get("name") != attr]


def sort(page: PageSchema, column: str | None, direction: str = "asc") -> None:
    """The list's default sorting by `column` (`asc` / `desc`); None clears the page's own sorting."""
    ops = _ops(page)
    if column is None:
        page._merge_values(ops, MODEL, False).pop("sortingConfig", None)
        return
    if direction not in ("asc", "desc"):
        raise ValueError("direction is asc or desc")
    _columns(page, [column])
    page._merge_values(ops, MODEL, True)["sortingConfig"] = {"attributeName": f"{ITEMS}Sorting",
                                                            "default": [{"direction": direction, "columnName": column}]}


# -- the describe topics ---------------------------------------------------------- #

def columns_text(page: PageSchema) -> str:
    """One line per column of every grid the page writes columns for (its own grids and its merges of template grids)."""
    out = []
    for op in page.view_config_diff:
        cols = (op.get("values") or {}).get("columns")
        if not isinstance(cols, list) or not op.get("name"):
            continue
        out.append(f"{op['name']} ({op.get('operation')}): {len(cols)} column(s)")
        for c in cols:
            extra = " ".join(f"{k}={c[k]}" for k in ("width", "readonly", "referenceSchemaName") if k in c)
            out.append(f"  {str(c.get('code')):<30} {page._text(c.get('caption')) or '':<24} dvt={c.get('dataValueType')} {extra}".rstrip())
    return "\n".join(out) or "(no grid columns)"


def filters_text(page: PageSchema) -> str:
    """The quick filters (type, column, lookup object, registered or not) and each collection's `filterAttributes`."""
    out, registered = [], {}
    for key, attr in page.attributes.items():
        fa = ((attr or {}).get("modelConfig") or {}).get("filterAttributes") if isinstance(attr, dict) else None
        if fa:
            registered[key] = [f.get("name") for f in fa if isinstance(f, dict)]
    for op in page.view_config_diff:
        v = op.get("values") or {}
        if v.get("type") != "crt.QuickFilter":
            continue
        arg = ((((v.get("_filterOptions") or {}).get("expose") or [{}])[0].get("converters") or [{}])[0].get("args") or [{}])[0]
        target, attr = arg.get("target") or {}, _exposed(op)
        on = target.get("viewAttributeName")
        state = "registered" if attr in registered.get(on, []) else f"NOT registered in {on}.filterAttributes: filters nothing"
        out.append(f"{op['name']:<30} {v.get('filterType', '?'):<11} {target.get('filterColumn', '?'):<20} "
                   f"{(v.get('config') or {}).get('entitySchemaName', '')}  {state}".rstrip())
    for key, names in registered.items():
        out.append(f"{key}.filterAttributes: {', '.join(names)}")
    return "\n".join(out) or "(no quick filters)"


def sorting_text(page: PageSchema) -> str:
    out = []
    for key, attr in page.attributes.items():
        sc = ((attr or {}).get("modelConfig") or {}).get("sortingConfig") if isinstance(attr, dict) else None
        if sc:
            out.append(f"{key}: " + ", ".join(f"{d.get('columnName')} {d.get('direction')}" for d in sc.get("default") or []))
    return "\n".join(out) or "(no sorting of the page's own: the template's)"
