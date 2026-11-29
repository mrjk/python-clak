"""Table views: ShowView, ListView, and structured payload helpers."""

from __future__ import annotations

from clak.views.base import (
    DEFAULT_WIDTH_MODE,
    DEFAULT_WRAP_MODE,
    OUTPUT_FORMATS,
    ClakView,
)
from clak.views.columns import default_sort_columns, sort_table_rows
from clak.views.dataset import DEFAULT_COLUMN_SCAN, Dataset, ViewDataError
from clak.views.serialize import dump
from clak.views.table_formatter import (
    TableListFormatter,
    TableShowFormatter,
    format_structured,
)


def _project_item_columns(item, columns):
    """Keep original values while projecting selected columns on one row."""
    try:
        dataset = Dataset.from_payload(item, "one")
    except ViewDataError:
        return item  # not tabular (scalar): nothing to project
    return dataset.select(columns, strict_names=dataset.row_type != "sequence").to_payload()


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


def format_show_payload(
    payload,
    fmt,
    columns=None,
    sort_columns=None,
    sort_mode="asc",
    add_index=True,
):
    """Render a single show payload as yaml, json, or csv.

    Sort is applied before serialization (same column rules as the table path).
    """
    if fmt not in OUTPUT_FORMATS - {"view"}:
        raise ValueError(
            f"Unsupported format {fmt!r}, choose one of: {sorted(OUTPUT_FORMATS)}"
        )

    if fmt == "csv":
        rows, headers = TableShowFormatter().process_table(
            payload, columns=columns, add_index=add_index
        )
        if sort_columns is None and headers:
            sort_columns = default_sort_columns(headers)
        if sort_columns:
            rows = sort_table_rows(rows, headers, sort_columns, sort_mode=sort_mode)
        return format_structured(rows, headers, "csv")

    # json / yaml: project original values, then reorder by sort
    dataset = Dataset.from_payload(payload, "one")
    strict = dataset.row_type == "sequence"
    dataset = dataset.select(columns, strict_names=strict)
    return dump(dataset.sort_fields(sort_columns, sort_mode).to_payload(), fmt)


def format_list_payload(
    payload,
    fmt,
    columns=None,
    sort_columns=None,
    sort_mode="asc",
    column_scan=DEFAULT_COLUMN_SCAN,
):
    """Render a list payload as yaml or json with original values.

    Unlike the table path, this does not fill missing cells with ``"-"``,
    strip tabs, add Index columns, or otherwise adapt values for display.
    Sort is applied to the projected payload before serialization.
    Non-tabular payloads (e.g. a list of scalars) are dumped as-is.
    """
    if fmt not in {"json", "yaml"}:
        raise ValueError(f"Unsupported format {fmt!r}, choose one of: ['json', 'yaml']")

    dataset = _list_dataset(payload, column_scan)
    if dataset is None:
        return dump(payload, fmt)
    if dataset.rows:
        strict = dataset.row_type != "mapping"
        dataset = dataset.select(columns, strict_names=strict)
    return dump(dataset.sort(sort_columns, sort_mode).to_payload(), fmt)


class TableView(ClakView):
    "Table view base: shared settings for Show and List"

    settings_default = {
        "columns": None,
        "width": DEFAULT_WIDTH_MODE,
        "wrap": DEFAULT_WRAP_MODE,
        "wrap_min": None,
        "format": "view",
        "sort_columns": None,
        "sort_mode": "asc",
        "add_index": None,
        "yaml_cells": True,
    }


class ShowView(TableView):
    "Render show data"

    settings_default = {
        **TableView.settings_default,
        "add_index": True,
    }

    def to_text(self, payload, settings):
        fmt = settings.pop("format", None) or "view"
        if fmt == "view":
            return TableShowFormatter().render(payload, **settings)
        add_index = settings.get("add_index")
        return format_show_payload(
            payload,
            fmt,
            columns=settings.get("columns"),
            sort_columns=settings.get("sort_columns"),
            sort_mode=settings.get("sort_mode") or "asc",
            add_index=add_index if isinstance(add_index, bool) else True,
        )


class ListView(TableView):
    """Render list data.

    ``column_scan`` is a developer knob (class attribute, not a CLI setting):
    ``union`` (default) takes columns from every row, ``first`` is the legacy
    first-row-only behavior. It applies to json/yaml output for now.
    """

    column_scan = DEFAULT_COLUMN_SCAN

    settings_default = {
        **TableView.settings_default,
        "expand_keys": True,
        "add_index": None,
    }

    def to_text(self, payload, settings):
        fmt = settings.pop("format", None) or "view"
        if fmt in {"yaml", "json"}:
            return format_list_payload(
                payload,
                fmt,
                columns=settings.get("columns"),
                sort_columns=settings.get("sort_columns"),
                sort_mode=settings.get("sort_mode") or "asc",
                column_scan=self.column_scan,
            )
        return TableListFormatter().render(payload, format=fmt, **settings)
