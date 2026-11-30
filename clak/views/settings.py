"""Typed view settings: one dataclass per view family.

Each field is declared once, with its default and (through :func:`opt`) the
CLI/Meta metadata: help texts, argparse kwargs, CLI parser and ``Meta``
normalizer. Views validate through these classes in ``ClakView.render()``,
``ClakView.settings_default`` is derived from them, and
:mod:`clak.comp.views` builds its CLI options from the same metadata.

Compatibility: ``from_mapping`` accepts any mapping. Declared fields are
normalized; unknown keys (``term_width``, ``stdout_tty``, ``clak_colors``,
custom keys of subclasses) are kept in ``extras`` and handed back untouched
by :meth:`ViewSettings.as_dict`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field, fields
from typing import Any, ClassVar

from clak.exception import ClakAppError
from clak.views.base import (
    DATA_FORMATS,
    DEFAULT_FORMAT,
    DEFAULT_LINE_LENGTH,
    DEFAULT_WIDTH_MODE,
    DEFAULT_WRAP_MODE,
    FORMAT_SCOPES,
    TEXT_FORMATS,
    WIDTH_MODES,
    normalize_width_mode,
    parse_line_length,
)
from clak.views.columns import (
    DEFAULT_SORT_MODE,
    SORT_MODES,
    normalize_columns,
    normalize_sort_columns,
    normalize_wrap,
    normalize_wrap_min,
    parse_columns,
    parse_sort_columns,
    parse_wrap,
)
from clak.views.formatters import FormatChoices

BOOL_FLAG = {"action": argparse.BooleanOptionalAction}
_COLUMN_SPEC = "(string, int index, or sequence; same syntax as --{flag})"


def opt(
    default=None,
    *,
    help: str | None = None,
    meta_help: str | None = None,
    flag: dict | None = None,
    parse=None,
    normalize=None,
):
    """Declare a settings field.

    Without *help* the field has no CLI flag / ``Meta.view_<name>`` (it is a
    plain render setting). *flag* are extra ``Argument`` kwargs (choices,
    action, metavar...), *parse* converts a CLI string, *normalize* converts
    (and validates) a ``Meta`` value or a render kwarg.
    """
    return field(
        default=default,
        metadata={
            "help": help,
            "meta_help": meta_help,
            "flag": flag or {},
            "parse": parse,
            "normalize": normalize,
        },
    )


class ViewSettingsError(ClakAppError, ValueError):
    """Unknown or invalid view setting (developer error)."""


# Set by the CLI / runtime for any view, never declared by a family.
RUNTIME_KEYS = frozenset({"term_width", "stdout_tty", "clak_colors"})


@dataclass(frozen=True)
class ViewSettings:
    """Base of the typed settings; see module docstring."""

    # Extra keys a family accepts without declaring them as fields.
    extra_keys: ClassVar[frozenset] = frozenset()

    extras: dict = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def declared(cls) -> dict:
        """Declared option fields by name (``extras`` excluded)."""
        return {f.name: f for f in fields(cls) if f.name != "extras"}

    @classmethod
    def defaults(cls, **overrides) -> dict:
        """Default values as a plain dict (what ``settings_default`` holds)."""
        out = {name: f.default for name, f in cls.declared().items()}
        out.update(overrides)
        return out

    @classmethod
    def from_mapping(cls, mapping=None, *, strict=False, allow=()) -> ViewSettings:
        """Build validated settings; ``None`` values mean *unset*.

        With *strict*, keys that are not declared fields, runtime keys,
        ``extra_keys`` or in *allow* raise :class:`ViewSettingsError`.
        """
        mapping = dict(mapping or {})
        declared = cls.declared()
        values = {}
        for name, spec in declared.items():
            if name not in mapping:
                continue
            value = mapping.pop(name)
            normalize = spec.metadata.get("normalize")
            values[name] = (
                normalize(value) if normalize and value is not None else value
            )
        if strict:
            unknown = set(mapping) - RUNTIME_KEYS - cls.extra_keys - set(allow)
            if unknown:
                raise ViewSettingsError(
                    f"Unknown {cls.__name__} setting(s) {sorted(unknown)}, "
                    f"available: {sorted(declared)}"
                )
        return cls(**values, extras=mapping)

    def as_dict(self) -> dict:
        """Declared fields plus pass-through extras, as ``to_text`` expects."""
        out = {name: getattr(self, name) for name in self.declared()}
        out.update(self.extras)
        return out


@dataclass(frozen=True)
class TableSettings(ViewSettings):
    """Options shared by Show and List tables."""

    width: str = opt(
        DEFAULT_WIDTH_MODE,
        help=(
            "Table width: content (size to data), fit (shrink if wider than "
            "terminal), terminal (use terminal width). No wrap when stdout "
            "is not a TTY."
        ),
        meta_help="Default table width: content, fit, or terminal",
        flag={"choices": sorted(WIDTH_MODES)},
        normalize=normalize_width_mode,
    )
    columns: Any = opt(
        None,
        help=(
            "Comma-separated columns to display (names, 1-based indexes, "
            "or negatives from end: -1=last)"
        ),
        meta_help="Default columns when --columns is unset "
        + _COLUMN_SPEC.format(flag="columns"),
        parse=parse_columns,
        normalize=normalize_columns,
    )
    add_index: Any = opt(
        None,
        help="Include key/index column in the table",
        meta_help="Default for --add-index / --no-add-index",
        flag=BOOL_FLAG,
    )
    format: Any = opt(
        DEFAULT_FORMAT,
        help="Output format (default: view table)",
        meta_help="Default output format: view, yaml, json, or csv",
        flag={"choices": FormatChoices()},
    )
    sort_columns: Any = opt(
        None,
        help=(
            "Comma-separated columns to sort by (names, 1-based indexes, "
            "or negatives from end: -1=last). Use --sort-columns=-1,1 when "
            "values start with '-'."
        ),
        meta_help="Default sort columns when --sort-columns is unset "
        + _COLUMN_SPEC.format(flag="sort-columns"),
        parse=parse_sort_columns,
        normalize=normalize_sort_columns,
    )
    sort_mode: str = opt(
        DEFAULT_SORT_MODE,
        help="Sort direction (default: asc)",
        meta_help="Default sort mode: asc or desc",
        flag={"choices": sorted(SORT_MODES)},
    )
    wrap: Any = opt(
        DEFAULT_WRAP_MODE,
        help=(
            "Flexible table columns: they expand or shrink to the terminal. "
            "last (rightmost), first (leftmost), all (any column), or "
            "comma-separated names/indexes in priority order. Use --wrap=-1 "
            "when the value starts with '-'. Ignored when width is content or "
            "stdout is not a TTY."
        ),
        meta_help=(
            "Flexible table columns: last, first, all, or column "
            "names/indexes (same syntax as --columns)"
        ),
        flag={"metavar": "MODE|COL,..."},
        parse=parse_wrap,
        normalize=normalize_wrap,
    )
    wrap_min: Any = opt(None, normalize=normalize_wrap_min)  # Meta-only, see mixin
    yaml_cells: bool = opt(
        True,
        help="Render list/dict cells as YAML in table view (default: on)",
        meta_help="Default for --yaml-cells / --no-yaml-cells",
        flag=BOOL_FLAG,
    )


@dataclass(frozen=True)
class ShowSettings(TableSettings):
    """ShowView: the index column is on by default."""

    add_index: Any = opt(
        True,
        help="Include key/index column in the table",
        meta_help="Default for --add-index / --no-add-index",
        flag=BOOL_FLAG,
    )


@dataclass(frozen=True)
class ListSettings(TableSettings):
    """ListView: adds ``expand_keys``."""

    expand_keys: bool = opt(
        True,
        help="Expand nested dict items into table columns",
        meta_help="Default for --expand-keys / --no-expand-keys",
        flag=BOOL_FLAG,
    )


@dataclass(frozen=True)
class TextSettings(ViewSettings):
    """Text wrap, shared by Raw, Pprint, Markdown, Rst and Composite."""

    line_length: Any = opt(
        DEFAULT_LINE_LENGTH,
        help=(
            "Wrap text at N columns (default 120), terminal, or nowrap. "
            "No wrap when stdout is not a TTY."
        ),
        meta_help="Default text wrap: positive int, terminal, or nowrap",
        flag={"type": parse_line_length, "metavar": "N|terminal|nowrap"},
        normalize=parse_line_length,
    )


@dataclass(frozen=True)
class MarkupSettings(TextSettings):
    """Rst: rendered or raw source."""

    format: Any = opt(
        "view",
        help="Output format: view (rendered) or raw (source). Default: view",
        meta_help="Default output format: view (rendered) or raw (source)",
        flag={"choices": sorted(TEXT_FORMATS)},
    )


@dataclass(frozen=True)
class MarkdownSettings(MarkupSettings):
    """Markdown: adds the syntax theme (``Meta.view_syntax_theme``)."""

    theme: Any = opt(None)


@dataclass(frozen=True)
class DataSettings(ViewSettings):
    """JSON / YAML dump."""

    format: Any = opt(
        None,
        help=(
            "Output format: json or yaml. Default: yaml when PyYAML is "
            "installed, else json"
        ),
        meta_help="Default data format: json, yaml, or unset for auto",
        flag={"choices": sorted(DATA_FORMATS)},
    )
    compact: bool = opt(
        False,
        help="Compact JSON (single line). Ignored for YAML. Default: off",
        meta_help="Default for --compact / --no-compact (JSON only)",
        flag=BOOL_FLAG,
    )
    color: Any = opt(
        None,
        help=(
            "Colorize JSON/YAML with rich when available. Default: on for "
            "TTY when CLAK_COLORS is enabled"
        ),
        meta_help="Default for --color / --no-color",
        flag=BOOL_FLAG,
    )
    anchors: bool = opt(
        True,
        help=(
            "Allow YAML anchors/aliases for shared references. Ignored for "
            "JSON. Default: on"
        ),
        meta_help="Default for --anchors / --no-anchors (YAML only)",
        flag=BOOL_FLAG,
    )
    theme: Any = opt(None)


@dataclass(frozen=True)
class CompositeSettings(ListSettings):
    """CompositeView: table options for the primary section, plus scope."""

    # CompositeView forwards ``--line-length`` to its text sections.
    extra_keys: ClassVar[frozenset] = frozenset({"line_length"})

    format_scope: str = opt(
        "first",
        help=(
            "When using CompositeView with machine formats: first (primary "
            "section only) or all (envelope of every section). Default: first"
        ),
        meta_help="Default format scope for CompositeView: first or all",
        flag={"choices": sorted(FORMAT_SCOPES)},
    )
