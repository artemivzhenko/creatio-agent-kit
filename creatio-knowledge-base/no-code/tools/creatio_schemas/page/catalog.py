"""Freedom UI component types -> the element types of the UI test utility's page files (automatic-creatio-tests).

The framework addresses an element by its `element-name`, which is the `name` of the view-config
item (all 11 own controls of a two-tab test page matched what `analyse` wrote). None means the type
depends on the bound column or the control's options (see PageSchema.page_file).
"""

FRAMEWORK_TYPE: dict[str, str | None] = {
    "crt.Input": "Text",
    "crt.RichTextEditor": "RichText",
    "crt.EmailInput": "Email",
    "crt.PhoneInput": "Phone",
    "crt.WebInput": "Link",
    "crt.NumberInput": None,       # Integer for an Integer column, else Decimal
    "crt.DateTimePicker": None,    # pickerType date / time / datetime, else the column's type
    "crt.Checkbox": "Boolean",
    "crt.ComboBox": "Lookup",
    "crt.Button": "Button",
    "crt.TabContainer": "Tab",     # one tab of a tab panel
    "crt.DataGrid": "DataGrid",
    "crt.EntityStageProgressBar": "CasesBar",
    "crt.ButtonToggleGroup": "ToggleTab",
}
PICKER_TYPE = {"date": "Date", "time": "Time", "datetime": "DateTime"}

# What `analyse` found on pages of a template that the page's own schema never lists (the template's elements).
# Read off the analysed pages of the test bed; a page that removes or hides one drops it.
TEMPLATE_ELEMENTS: dict[str, list[dict]] = {
    "PageWithTabsFreedomTemplate": [
        {"code": "AttachmentAddButton", "label": "", "type": "Button"},
        {"code": "AttachmentRefreshButton", "label": "", "type": "Button"},
        {"code": "BackButton", "label": "", "type": "Button"},
        {"code": "CloseButton", "label": "Close", "type": "Button"},
        {"code": "SetRecordRightsButton", "label": "", "type": "Button"},
        {"code": "SaveButton", "label": "Save", "type": "Button", "pinned": True, "isSave": True},  # as the tester's page files have them
        {"code": "CancelButton", "label": "Cancel", "type": "Button", "pinned": True},
        {"code": "GeneralInfoTab", "label": "General information", "type": "Tab"},
        {"code": "CardButtonToggleGroup", "label": "", "type": "ToggleTab", "tabs": ["Feed", "Attachments"]},
    ],
    # a process's pre-configured page (S45-T09): the buttons a page task element completes on; a page with no data source saves nothing
    "BaseMiniPageTemplate": [
        {"code": "CancelButton", "label": "Cancel", "type": "Button"},
        {"code": "CloseButton", "label": "Close", "type": "Button"},
        {"code": "SaveButton", "label": "Save", "type": "Button"},
    ],
}

# The list page templates (8.2.3 clio pages: V2; the 8.3.2 designer: V3) and the names of their own elements a page may `merge`
# or `remove` (S67-T08): the grid, its collection, the filter bar and its registered filters. Read off the pilot pages built on
# both templates (their merges of AddButton / DataImportButton / DataTable / MenuItem_ImportFromExcel / FolderTree / Dashboards).
LIST_TEMPLATES = ("ListPageV2Template", "ListPageV3Template")
LIST_ELEMENTS = ("DataTable", "AddButton", "DataImportButton", "MenuItem_ImportFromExcel", "ActionButtonsContainer",
                 "LeftFilterContainerInner", "FolderTree", "SearchFilter", "LookupQuickFilterByTag", "Dashboards")
# the filter attributes the list templates register on `Items`: a page's `filterAttributes` merge replaces the array, so it repeats them
LIST_FILTERS = ("FolderTree_active_folder_filter", "Items_PredefinedFilter", "LookupQuickFilterByTag_Items", "SearchFilter_Items")
# template -> the element names `set-value` and `remove` address with a merge / remove op of the page's own (the list templates
# only: an own form page's `set-value` of a template button stays refused, as the form tests require)
TEMPLATE_NAMES: dict[str, tuple[str, ...]] = {t: LIST_ELEMENTS for t in LIST_TEMPLATES}

# UIds of base Freedom pages (SysSchema, ExtendParent false): the same row on every site; `pages.py replace` reads them when the
# workspace has no copy. Read on 8.3.2 (S48-T07); a page not listed is looked up on the site (--env).
BASE_PAGES: dict[str, str] = {
    "Accounts_FormPage": "22cc919e-9774-4117-b32d-39e829f2f197",
    "Contacts_FormPage": "e785a54d-7cc8-467f-9768-958ff8ad34d2",
    "Leads_FormPage": "925f6863-2ffd-49b9-b3b8-f12232583dfe",
    "Opportunities_FormPage": "d205e43b-228c-4725-aed2-d1c9dbef650e",
}
