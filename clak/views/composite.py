"""Composite view: ordered sections of tables and text."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple

from clak.runtime.rich_style import render_markup_text
from clak.runtime.settings import color_backend_uses_rich, view_colors_enabled
from clak.views.base import (
    DEFAULT_FORMAT_SCOPE,
    FORMAT_SCOPES,
    OUTPUT_FORMATS,
    ClakView,
    resolve_view_width,
    strip_ansi,
)
from clak.views.formatters import get_formatter
from clak.views.serialize import dump
from clak.views.settings import CompositeSettings


class Section(NamedTuple):
    """One composite section (still unpackable as a ``(name, view, meta)``)."""

    name: str
    view: ClakView
    meta: dict


def _as_section_meta(raw) -> dict:
    """Keep only non-empty ``title`` / ``description`` strings."""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise TypeError(
            f"CompositeView section meta must be a mapping, got {type(raw).__name__}"
        )
    meta = {}
    for key in ("title", "description"):
        value = raw.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            meta[key] = text
    return meta


def _escape_markup(text: str) -> str:
    """Escape *text* for Rich markup (no-op when Rich is not in use)."""
    if not color_backend_uses_rich():
        return text
    from rich.markup import escape

    return escape(text)


def _render_markup(text: str, wrap: str = "{}") -> str:
    """Render *text* as Rich markup inside *wrap*; literal text if invalid."""
    try:
        return render_markup_text(wrap.format(text))
    except Exception:  # rich.errors.MarkupError (rich is optional)
        return render_markup_text(wrap.format(_escape_markup(text)))


def _format_section_header(meta: Mapping) -> str:
    """Human header: ``=== Title ===`` then optional description (Rich markup)."""
    lines = []
    title = meta.get("title")
    if title:
        if color_backend_uses_rich():
            lines.append(_render_markup(title, "[dim]===[/dim] {} [dim]===[/dim]"))
        else:
            lines.append(f"=== {title} ===")
    description = meta.get("description")
    if description:
        lines.append(_render_markup(description))
    return "\n".join(lines)


def normalize_sections(sections) -> list[Section]:
    """Normalize section specs to ``(name, ClakView, meta)`` triples."""
    if sections is None:
        return []
    if not isinstance(sections, Sequence) or isinstance(sections, (str, bytes)):
        raise TypeError(
            "CompositeView sections must be a sequence of ClakView or "
            f"(name, ClakView[, meta]), got {type(sections).__name__}"
        )

    result: list[Section] = []
    for index, item in enumerate(sections):
        if isinstance(item, ClakView):
            result.append(Section(f"section_{index}", item, {}))
            continue
        if isinstance(item, (tuple, list)) and len(item) in (2, 3):
            name, view = item[0], item[1]
            if not isinstance(view, ClakView):
                raise TypeError(
                    "CompositeView section view must be a ClakView, "
                    f"got {type(view).__name__}"
                )
            meta = _as_section_meta(item[2] if len(item) == 3 else None)
            result.append(Section(str(name), view, meta))
            continue
        raise TypeError(
            "CompositeView section must be a ClakView or "
            f"(name, ClakView[, meta]), got {type(item).__name__}"
        )
    return result


class CompositeView(ClakView):
    """Render ordered sections (tables and/or text) as one CLI output.

    Human ``view`` mode prints sections separated by a blank line and equalizes
    table outer widths. Machine formats honor ``format_scope``:

    - ``first`` (default): export only the primary section
    - ``all``: export a structured envelope of every section
    """

    settings_class = CompositeSettings

    def __init__(self, sections=None, *, primary: str | None = None, **kwargs):
        super().__init__(payload=sections, **kwargs)
        self.primary_name = primary

    @staticmethod
    def _pop_scope(settings) -> str:
        scope = settings.pop("format_scope", None) or DEFAULT_FORMAT_SCOPE
        if not isinstance(scope, str) or scope.lower() not in FORMAT_SCOPES:
            raise ValueError(
                f"format_scope must be one of {sorted(FORMAT_SCOPES)}, got {scope!r}"
            )
        return scope.lower()

    def to_data(self, payload, settings):
        """Primary section's data; ``format_scope="all"``: the sections envelope."""
        sections = normalize_sections(payload)
        if not sections:
            return None
        settings = dict(settings)
        settings.pop("format", None)
        scope = self._pop_scope(settings)
        primary_name, primary_view, _ = self._resolve_primary(sections)
        if scope == "first":
            child_kw = primary_view.section_settings(settings, primary=True)
            return primary_view.to_data_view(**child_kw)
        return self._envelope(sections, settings, primary_name)

    def to_text(self, payload, settings):
        sections = normalize_sections(payload)
        if not sections:
            return ""

        fmt = settings.pop("format", None) or "view"
        scope = self._pop_scope(settings)

        primary_name, primary_view, _ = self._resolve_primary(sections)

        fmt = get_formatter(fmt).name  # resolves aliases such as ``table``
        if fmt == "view":
            return self._render_view(sections, settings, primary_name)

        if fmt not in OUTPUT_FORMATS:
            raise ValueError(
                f"Format {fmt!r} cannot render sections, "
                f"choose one of: {sorted(OUTPUT_FORMATS)}"
            )

        if scope == "first":
            child_kw = primary_view.section_settings(settings, primary=True, fmt=fmt)
            return primary_view.to_string(**child_kw)

        return self._render_envelope(sections, settings, primary_name, fmt)

    def _resolve_primary(self, sections: Sequence[Section]) -> Section:
        if self.primary_name is None:
            return sections[0]
        for section in sections:
            if section.name == self.primary_name:
                return section
        names = [name for name, _, _ in sections]
        raise ValueError(
            f"primary section {self.primary_name!r} not found; available: {names}"
        )

    def _child_kwargs(self, view, settings, *, name, primary_name, fmt):
        return view.section_settings(settings, primary=name == primary_name, fmt=fmt)

    def _render_view(self, sections, settings, primary_name):
        equalized = self._equalize_table_width_settings(
            sections, settings, primary_name
        )
        parts = []
        for name, view, meta in sections:
            # Shared table-width budget applies only to table children; text
            # sections keep the original width settings so prose is not
            # reflowed to the table border width.
            child_kw = self._child_kwargs(
                view,
                equalized if view.tabular else settings,
                name=name,
                primary_name=primary_name,
                fmt="view",
            )
            body = view.to_string(**child_kw) or ""
            header = _format_section_header(meta)
            if header and body:
                parts.append(f"{header}\n\n{body}")
            elif header:
                parts.append(header)
            elif body:
                parts.append(body)
        return "\n\n".join(parts)

    def _natural_table_widths(self, tables, settings, primary_name):
        """Render each table at content width and return outer border widths."""
        measure_settings = {**settings, "width": "content"}
        naturals = []
        for name, view in tables:
            child_kw = self._child_kwargs(
                view, measure_settings, name=name, primary_name=primary_name, fmt="view"
            )
            text = view.to_string(**child_kw) or ""
            first = text.splitlines()[0] if text else ""
            naturals.append(len(strip_ansi(first)))
        return naturals

    def _equalize_table_width_settings(self, sections, settings, primary_name):
        """Force table sections to share one outer border width."""
        tables = [(name, view) for name, view, _meta in sections if view.tabular]
        if len(tables) < 2:
            return settings

        mode, term_budget = resolve_view_width(
            width=settings.get("width"),
            term_width=settings.get("term_width"),
            stdout_tty=settings.get("stdout_tty"),
        )

        if mode == "terminal" and term_budget is not None:
            # Already a shared budget for every table child.
            return settings

        naturals = self._natural_table_widths(tables, settings, primary_name)
        if not naturals:
            return settings

        max_natural = max(naturals)
        if mode == "fit" and term_budget is not None:
            target = min(max_natural, term_budget)
        else:
            # content (or fit without budget): equalize to widest natural table
            target = max_natural

        # A "terminal" width with an explicit budget is how a table is told to
        # use exactly *target* columns, whether or not stdout is a TTY.
        # The override must not turn colors on for piped output.
        return {
            **settings,
            "width": "terminal",
            "term_width": target,
            "stdout_tty": True,
            "clak_colors": view_colors_enabled(
                stdout_tty=settings.get("stdout_tty"),
                clak_colors=settings.get("clak_colors"),
            ),
        }

    def _render_envelope(self, sections, settings, primary_name, fmt):
        if fmt == "csv":
            return self._render_envelope_csv(sections, settings, primary_name)

        return dump(self._envelope(sections, settings, primary_name), fmt)

    def _envelope(self, sections, settings, primary_name) -> dict:
        envelope = {"sections": []}
        for name, view, meta in sections:
            entry = {
                "name": name,
                "kind": view.section_kind,
                "data": view.section_export(settings, primary=name == primary_name),
            }
            entry.update(
                {key: meta[key] for key in ("title", "description") if key in meta}
            )
            envelope["sections"].append(entry)
        return envelope

    def _render_envelope_csv(self, sections, settings, primary_name):
        blocks = []
        for name, view, meta in sections:
            blocks.append(f"# section: {name}")
            blocks.extend(
                f"# {key}: {meta[key]}"
                for key in ("title", "description")
                if key in meta
            )
            blocks.append(view.section_csv(settings, primary=name == primary_name))
            blocks.append("")
        return "\n".join(blocks).rstrip() + "\n"
