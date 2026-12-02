"""Table views: ShowView, ListView, and structured payload helpers."""

from __future__ import annotations

from clak.views.base import DEFAULT_FORMAT, ClakView
from clak.views.dataset import DEFAULT_COLUMN_SCAN, Kind, ViewDataError
from clak.views.formatters import (
    _DumpFormatter,
    export_payload,
    get_formatter,
    render_payload,
)
from clak.views.serialize import dump
from clak.views.settings import ListSettings, ShowSettings, TableSettings


class TableView(ClakView):
    "Table view base: shared settings for Show and List"

    settings_class = TableSettings
    kind: Kind = "list"  # "list" or "one"; set by Show/List
    tabular = True
    api_formats = ClakView.api_formats | {"yaml", "csv"}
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
        try:
            return super().section_export(settings, primary=primary)
        except ViewDataError:
            return self.payload  # not tabular: exported as-is

    def section_csv(self, settings, *, primary):
        child = self.section_settings(settings, primary=primary, fmt="csv")
        return self.to_string(**child).rstrip("\n")

    def to_text(self, payload, settings):
        fmt = settings.pop("format", None) or DEFAULT_FORMAT
        formatter = get_formatter(fmt)
        if isinstance(formatter, _DumpFormatter):
            # json / yaml export what ``to_data`` returns (subclasses included)
            return dump(self.to_data(payload, settings), formatter.name)
        return render_payload(payload, self.kind, fmt, settings, self.column_scan)

    def to_data(self, payload, settings):
        """Rows (or the record) keeping ``columns``, sorted like the table."""
        return export_payload(payload, self.kind, settings, self.column_scan)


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
