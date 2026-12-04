"""Formatter registry: turn a :class:`~clak.views.dataset.Dataset` into text.

Like cliff's formatter plugins: a view normalizes its payload to a
``Dataset`` and hands it to the formatter picked by the ``format`` setting
(``view``/``table``, ``json``, ``yaml``, ``csv``). Developers can add their
own with :func:`register_formatter`; the CLI ``--format`` choices of the
shipped mixins stay the four built-in ones.

Payloads that cannot be normalized (a list of scalars, ...) are rejected with
:class:`~clak.views.dataset.ViewDataError`, except where a formatter keeps
its legacy behavior in :meth:`Formatter.emit_raw` (deprecated leniency).
"""

from __future__ import annotations

import warnings
from abc import ABC, abstractmethod
from collections.abc import Mapping

from clak.views.columns import sort_table_rows
from clak.views.dataset import (
    DEFAULT_COLUMN_SCAN,
    Dataset,
    Kind,
    ViewDataError,
)
from clak.views.serialize import dump, unsupported_format
from clak.views.table_formatter import (
    TableListFormatter,
    TableShowFormatter,
    format_structured,
)

FORMATTERS: dict[str, Formatter] = {}
_ALIASES: dict[str, str] = {}


class Formatter(ABC):
    """One output format. Subclass, set ``name``, implement ``emit``."""

    name: str = ""
    aliases: tuple[str, ...] = ()

    @abstractmethod
    def emit(self, data: Dataset, settings: Mapping) -> str:
        """Render *data* (``data.kind`` tells list from one)."""

    def emit_raw(self, payload, kind: Kind, settings: Mapping, error) -> str:
        """Legacy hook for a payload that is not a valid Dataset (raises)."""
        raise error


# Built-in order, kept for ``--help`` stability; custom formatters follow.
_BUILTIN_ORDER = ("view", "yaml", "json", "csv")


class FormatChoices:
    """Live ``choices`` for a ``--format`` flag: the registered formatters.

    A formatter registered after a mixin class is defined is still accepted
    (argparse reads the container when parsing).
    """

    def names(self) -> list[str]:
        known = [name for name in _BUILTIN_ORDER if name in FORMATTERS]
        return known + [name for name in FORMATTERS if name not in known]

    def __iter__(self):
        return iter(self.names())

    def __len__(self):
        return len(self.names())

    def __contains__(self, name):
        return _ALIASES.get(name, name) in FORMATTERS

    def __eq__(self, other):
        return (
            list(self) == list(other) if hasattr(other, "__iter__") else NotImplemented
        )

    __hash__ = None

    def __repr__(self):
        return repr(self.names())


def register_formatter(formatter: Formatter) -> Formatter:
    """Add (or replace) a formatter under its name and aliases."""
    if not formatter.name:
        raise ValueError(f"{type(formatter).__name__} has no name")
    FORMATTERS[formatter.name] = formatter
    for alias in formatter.aliases:
        _ALIASES[alias] = formatter.name
    return formatter


def get_formatter(name: str) -> Formatter:
    """Formatter registered as *name* (or an alias)."""
    key = _ALIASES.get(name, name)
    try:
        return FORMATTERS[key]
    except (KeyError, TypeError):
        pass
    raise unsupported_format(name, FORMATTERS)


def render_payload(
    payload,
    kind: Kind,
    fmt: str,
    settings: Mapping,
    column_scan: str = DEFAULT_COLUMN_SCAN,
) -> str:
    """Normalize *payload* to a Dataset and emit it with formatter *fmt*."""
    formatter = get_formatter(fmt)
    try:
        dataset = Dataset.from_payload(payload, kind, column_scan)
    except ViewDataError as err:
        rendered = formatter.emit_raw(payload, kind, settings, err)  # may raise
        _warn_legacy_payload(payload, err, stacklevel=4)
        return rendered
    return formatter.emit(dataset, settings)


def _warn_legacy_payload(payload, err, stacklevel: int) -> None:
    warnings.warn(
        f"{type(payload).__name__} payload is not tabular ({err}); the lenient "
        "legacy rendering is deprecated, return a list/dict of rows, "
        "a Dataset or (columns, rows)",
        DeprecationWarning,
        stacklevel=stacklevel,
    )


def export_dataset(data: Dataset, settings: Mapping):
    """Plain data of *data*: original values, projected then sorted like the table."""
    columns = settings.get("columns")
    sort_columns = settings.get("sort_columns")
    mode = settings.get("sort_mode")
    if data.kind == "one":
        data = data.select(columns, strict_names=data.row_type == "sequence")
        return data.sort_fields(sort_columns, mode).to_payload()
    if data.row_type == "scalar":  # no columns to project or sort
        return data.to_payload()
    if data.rows:
        data = data.select(columns, strict_names=data.row_type != "mapping")
    return data.sort(sort_columns, mode).to_payload()


def export_payload(
    payload,
    kind: Kind,
    settings: Mapping,
    column_scan: str = DEFAULT_COLUMN_SCAN,
):
    """Plain data of a table payload (see :func:`export_dataset`).

    A list that is not tabular is returned as-is (deprecated leniency);
    any other invalid payload raises :class:`ViewDataError`.
    """
    try:
        dataset = Dataset.from_payload(payload, kind, column_scan)
    except ViewDataError as err:
        if kind != "list":
            raise
        _warn_legacy_payload(payload, err, stacklevel=4)
        return payload
    return export_dataset(dataset, settings)


# Built-in formatters
# ==============================


class TableFormatter(Formatter):
    """Human table (PrettyTable). Registered as ``view``, alias ``table``."""

    name = "view"
    aliases = ("table",)
    fmt = "view"

    def table_payload(self, data: Dataset, settings: Mapping):
        """Payload for the table engine.

        Expanded lists get every union column, absent cells filled with
        ``-``; otherwise rows stay as given.
        """
        if data.kind == "list" and settings.get("expand_keys", True):
            return data.to_payload(fill="-")
        return data.to_payload()

    def emit(self, data, settings):
        return self.emit_raw(
            self.table_payload(data, settings), data.kind, settings, None
        )

    def emit_raw(self, payload, kind, settings, error):
        settings = {k: v for k, v in settings.items() if k != "format"}
        if kind == "one":
            return TableShowFormatter().render(payload, **settings)
        return TableListFormatter().render(payload, format=self.fmt, **settings)


class CsvFormatter(TableFormatter):
    """CSV with a header row, built from the table rows."""

    name = "csv"
    aliases = ()
    fmt = "csv"

    def emit(self, data, settings):
        if data.kind == "list":
            return super().emit(data, settings)
        return self._show_csv(data.to_payload(), settings)

    def emit_raw(self, payload, kind, settings, error):
        if kind == "one":
            return self._show_csv(payload, settings)
        return super().emit_raw(payload, kind, settings, error)

    @staticmethod
    def _show_csv(payload, settings):
        add_index = settings.get("add_index")
        rows, headers = TableShowFormatter().process_table(
            payload,
            columns=settings.get("columns"),
            add_index=add_index if isinstance(add_index, bool) else True,
        )
        rows = sort_table_rows(
            rows, headers, settings.get("sort_columns"), settings.get("sort_mode")
        )
        return format_structured(rows, headers, "csv")


class _DumpFormatter(Formatter):
    """json / yaml: original values, projected then sorted like the table."""

    def emit(self, data, settings):
        return dump(export_dataset(data, settings), self.name)

    def emit_raw(self, payload, kind, settings, error):
        if kind == "list":  # legacy: list of scalars is dumped as-is
            return dump(payload, self.name)
        raise error


class JsonFormatter(_DumpFormatter):
    """JSON (2-space indent)."""

    name = "json"


class YamlFormatter(_DumpFormatter):
    """Block-style YAML."""

    name = "yaml"


for _formatter in (TableFormatter(), JsonFormatter(), YamlFormatter(), CsvFormatter()):
    register_formatter(_formatter)
