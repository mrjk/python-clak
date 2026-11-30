"""Table views: ShowView, ListView, and structured payload helpers."""

from __future__ import annotations

from clak.views.base import DEFAULT_FORMAT, ClakView
from clak.views.dataset import DEFAULT_COLUMN_SCAN, Dataset, Kind, ViewDataError
from clak.views.formatters import render_payload
from clak.views.settings import ListSettings, ShowSettings, TableSettings


def _project_item_columns(item, columns):
    """Keep original values while projecting selected columns on one row."""
    try:
        dataset = Dataset.from_payload(item, "one")
    except ViewDataError:
        return item  # not tabular (scalar): nothing to project
    return dataset.select(
        columns, strict_names=dataset.row_type != "sequence"
    ).to_payload()


def _list_dataset(payload, column_scan):
    """Dataset of a list payload, or None when it is not tabular (legacy passthrough)."""
    try:
        dataset = Dataset.from_payload(payload, "list", column_scan)
    except ViewDataError:
        return None
    return None if dataset.row_type == "scalar" else dataset


def _project_list_columns(payload, columns, column_scan=DEFAULT_COLUMN_SCAN):
    """Project columns onto list/dict payloads without table display adapts."""
    dataset = _list_dataset(payload, column_scan)
    if columns is None or dataset is None or not dataset.rows:
        return payload
    strict = dataset.row_type != "mapping"
    return dataset.select(columns, strict_names=strict).to_payload()


class TableView(ClakView):
    "Table view base: shared settings for Show and List"

    settings_class = TableSettings
    kind: Kind = "list"  # "list" or "one"; set by Show/List
    tabular = True
    # Forwarded to every table section / to the primary section only.
    section_all_keys = frozenset({"yaml_cells"})
    section_primary_keys = frozenset(
        {"columns", "sort_columns", "sort_mode", "add_index"}
    )
    column_scan = DEFAULT_COLUMN_SCAN

    def section_settings(self, settings, *, primary, fmt=None):
        child = super().section_settings(settings, primary=primary, fmt=fmt)
        for key in self.section_all_keys & settings.keys():
            child[key] = settings[key]
        if primary:
            for key in self.section_primary_keys & settings.keys():
                value = settings[key]
                # A show table needs a bool; the composite default is None.
                if (
                    key == "add_index"
                    and self.kind == "one"
                    and not isinstance(value, bool)
                ):
                    continue
                child[key] = value
        return child

    def section_export(self, settings, *, primary):
        columns = settings.get("columns") if primary else None
        if columns is None:
            return self.payload
        if self.kind == "list":
            return _project_list_columns(self.payload, columns, self.column_scan)
        return _project_item_columns(self.payload, columns)

    def section_csv(self, settings, *, primary):
        child = self.section_settings(settings, primary=primary, fmt="csv")
        return self.to_string(**child).rstrip("\n")

    def to_text(self, payload, settings):
        fmt = settings.pop("format", None) or DEFAULT_FORMAT
        return render_payload(payload, self.kind, fmt, settings, self.column_scan)


class ShowView(TableView):
    "Render show data"

    settings_class = ShowSettings
    kind = "one"
    section_kind = "show"


class ListView(TableView):
    """Render list data.

    ``column_scan`` is a developer knob (class attribute, not a CLI setting):
    ``union`` (default) takes columns from every row, ``first`` is the legacy
    first-row-only behavior.
    """

    settings_class = ListSettings
    kind = "list"
    section_kind = "list"
    section_primary_keys = TableView.section_primary_keys | {"expand_keys"}
