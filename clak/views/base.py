"""Base view class and shared width / settings helpers."""

from __future__ import annotations

import logging
import re
import textwrap
from collections.abc import Mapping
from pprint import pformat
from typing import Any

logger = logging.getLogger(__name__)

OUTPUT_FORMATS = frozenset({"view", "yaml", "json", "csv"})
TEXT_FORMATS = frozenset({"view", "raw"})
WIDTH_MODES = frozenset({"content", "fit", "terminal"})
WIDTH_MODE_ALIASES = {
    "min": "content",
    "auto": "fit",
}
DEFAULT_WIDTH_MODE = "fit"
DEFAULT_LINE_LENGTH = 120
LINE_LENGTH_KEYWORDS = frozenset({"terminal", "nowrap"})
WRAP_MODES = frozenset({"last", "all", "first"})
DEFAULT_WRAP_MODE = "last"
DEFAULT_FORMAT = "view"
DATA_FORMATS = frozenset({"json", "yaml"})
FORMAT_SCOPES = frozenset({"first", "all"})
DEFAULT_FORMAT_SCOPE = "first"

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    """Remove ANSI color codes for width measurements."""
    return _ANSI_RE.sub("", text)


class ClakView:
    """Render command line output.

    Subclasses implement :meth:`to_text`. Settings are layered, last wins:
    ``settings_default`` < constructor kwargs < call kwargs; keys listed in
    ``instance_settings`` keep a non-empty constructor value over call kwargs.

    Three entry points share that one code path:

    * :meth:`to_string` returns the text (no side effect);
    * :meth:`emit` prints it and returns it;
    * :meth:`render` is the historical form: ``stdout=True`` (default) emits,
      ``stdout=False`` only returns.

    A subclass sets ``settings_class`` (a :class:`~clak.views.settings.ViewSettings`
    dataclass): ``settings_default`` is then derived from it (unless declared)
    and the merged settings are validated/normalized before ``to_text``.
    """

    settings_class = None
    settings_default = {}
    instance_settings = ()
    # True: reject settings keys the settings class does not know about
    # (``settings_extra_keys`` lists the custom ones a subclass accepts).
    strict_settings = False
    settings_extra_keys = frozenset()

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        settings_class = cls.__dict__.get("settings_class")
        if settings_class and "settings_default" not in cls.__dict__:
            cls.settings_default = settings_class.defaults()

    def __init__(self, payload=None, **kwargs):
        self.settings = kwargs or {}
        self.payload = payload

    def effective_settings(self, **settings) -> dict:
        """Layered, validated settings for one render (see class docstring)."""
        merged = {**self.settings_default, **self.settings, **settings}
        for key in self.instance_settings:
            if self.settings.get(key):
                merged[key] = self.settings[key]
        if self.settings_class is not None:
            merged = self.settings_class.from_mapping(
                merged,
                strict=self.strict_settings,
                allow=self.settings_extra_keys | self.settings_default.keys(),
            ).as_dict()
        return merged

    def render(self, *args, stdout=True, **settings):
        """Render ``args[0]`` (default: the constructor payload) as text.

        Prints unless ``stdout=False``; always returns the text. Prefer
        :meth:`emit` / :meth:`to_string` in new code.
        """
        payload = args[0] if args else self.payload
        rendered = self.to_text(payload, self.effective_settings(**settings))
        if stdout:
            print(rendered)
        return rendered

    def to_string(self, *args, **settings) -> str:
        """The rendered text, without printing."""
        return self.render(*args, stdout=False, **settings)

    def emit(self, *args, **settings) -> str:
        """Print the rendered text and return it."""
        return self.render(*args, stdout=True, **settings)

    def to_text(self, payload, settings: dict) -> str:
        """Build the output text (*settings* is a fresh dict, safe to pop)."""
        raise NotImplementedError(f"{type(self).__name__} must implement to_text()")

    # Data output
    # ==============================
    # ``to_text`` renders for people, ``to_data`` exports for machines: the
    # CLI's json/yaml dumps, composite envelopes and the HTTP API use it.

    # Response formats the HTTP API may answer with this view (see
    # ``clak.comp.api``): ``json`` / ``yaml`` dump ``to_data``, ``view`` is
    # ``to_text``, ``csv`` and ``raw`` are the matching ``format`` setting.
    api_formats = frozenset({"json", "view"})

    def to_data(self, payload, settings: dict):
        """Plain JSON-able data for *payload* (default: the payload unchanged)."""
        return payload

    def to_data_view(self, *args, **settings):
        """Data output of ``args[0]`` (default: the constructor payload).

        The data counterpart of :meth:`to_string`: same settings layering.
        """
        payload = args[0] if args else self.payload
        return self.to_data(payload, self.effective_settings(**settings))

    # CompositeView protocol
    # ==============================
    # A view tells a CompositeView what it is and which settings it takes, so
    # the composite never inspects concrete classes.

    section_kind = "view"  # name used in envelope exports
    tabular = False  # tables share one outer width in a composite
    section_shared_keys = frozenset(
        {"width", "wrap", "wrap_min", "term_width", "stdout_tty"}
    )

    def section_settings(self, settings, *, primary: bool, fmt=None) -> dict:
        """Render kwargs for this view as a composite section."""
        child = {
            key: settings[key] for key in self.section_shared_keys if key in settings
        }
        if fmt is not None:
            child["format"] = fmt
        return child

    def section_export(self, settings, *, primary: bool):
        """Data of this section in a structured (envelope) export."""
        return self.to_data_view(**self.section_settings(settings, primary=primary))

    def section_csv(self, settings, *, primary: bool) -> str:
        """Text of this section in a csv envelope."""
        return "" if self.payload is None else str(self.payload)

    @staticmethod
    def merge_settings(existing=None, cli_settings=None):
        """Merge CLI view settings over existing view settings.

        CLI values win. When CLI overrides a non-None existing value, log at INFO.
        """
        existing = dict(existing or {})
        cli_settings = dict(cli_settings or {})
        merged = dict(existing)
        for key, cli_val in cli_settings.items():
            old_val = existing.get(key)
            if old_val is not None and old_val != cli_val:
                logger.info(
                    "CLI option %s=%r overrides view setting %r",
                    key,
                    cli_val,
                    old_val,
                )
            merged[key] = cli_val
        return merged


def _result_view(data, leaf):
    """``(view, call_args)`` that renders a ``cli_run`` result, or ``(None, ())``."""
    if isinstance(data, ClakView):
        return data, ()
    viewer = leaf.query_cfg_parents("cli_view", default=None)
    if isinstance(viewer, type) and issubclass(viewer, ClakView):
        viewer = viewer()
    if viewer is None:
        return None, ()
    if not isinstance(viewer, ClakView):
        raise TypeError("Meta.cli_view must be a ClakView instance or subclass")
    return viewer, (data,)


def render_result(data, leaf, view_settings: dict) -> None:
    """Print a ``cli_run`` result with the view that applies.

    A returned :class:`ClakView` renders itself; otherwise *leaf*'s
    ``Meta.cli_view`` (instance or subclass), if any, renders *data*. CLI
    view settings win over the view's own (overrides are logged).
    """
    view, args = _result_view(data, leaf)
    if view is not None:
        view.emit(*args, **ClakView.merge_settings(view.settings, view_settings))


def normalize_width_mode(mode: str | None = None) -> str:
    """Return a canonical table width mode (``content`` / ``fit`` / ``terminal``).

    Accepts aliases ``min`` -> ``content`` and ``auto`` -> ``fit``.
    """
    if mode is None:
        return DEFAULT_WIDTH_MODE
    if not isinstance(mode, str):
        raise TypeError(f"width must be a string, got {type(mode).__name__}")
    key = mode.lower()
    key = WIDTH_MODE_ALIASES.get(key, key)
    if key not in WIDTH_MODES:
        raise ValueError(f"width must be one of {sorted(WIDTH_MODES)}, got {mode!r}")
    return key


def parse_line_length(value: Any = None):
    """Parse a text ``line_length``: positive int, ``terminal``, or ``nowrap``.

    ``0`` is rejected; use ``nowrap`` or ``terminal``.
    """
    if value is None:
        return DEFAULT_LINE_LENGTH
    if isinstance(value, bool):
        raise TypeError("line_length must be an int, 'terminal', or 'nowrap'")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError("line_length must be > 0, 'terminal', or 'nowrap' (not 0)")
        return value
    if isinstance(value, str):
        lowered = value.lower().strip()
        if lowered in LINE_LENGTH_KEYWORDS:
            return lowered
        try:
            parsed = int(lowered)
        except ValueError as err:
            raise ValueError(
                "line_length must be a positive int, 'terminal', or 'nowrap'"
            ) from err
        if parsed <= 0:
            raise ValueError("line_length must be > 0, 'terminal', or 'nowrap' (not 0)")
        return parsed
    raise TypeError(
        "line_length must be an int, 'terminal', or 'nowrap', "
        f"got {type(value).__name__}"
    )


def _term_context(settings, term_width, stdout_tty):
    """``(settings dict, term_width, stdout_tty)``, gaps filled from *settings*."""
    settings = dict(settings or {})
    if term_width is None:
        term_width = settings.get("term_width")
    if stdout_tty is None:
        stdout_tty = settings.get("stdout_tty")
    return settings, term_width, stdout_tty


def resolve_view_width(
    settings: Mapping[str, Any] | None = None,
    *,
    width: str | None = None,
    term_width: int | None = None,
    stdout_tty: bool | None = None,
) -> tuple[str, int | None]:
    """Resolve effective table width mode and optional terminal budget.

    Non-TTY stdout forces ``fit`` / ``terminal`` down to ``content`` (no wrap).
    Returns ``(effective_mode, term_budget_or_none)``.
    """
    settings, term_width, stdout_tty = _term_context(settings, term_width, stdout_tty)
    if width is None:
        width = settings.get("width")

    mode = normalize_width_mode(width)

    if mode != "content" and not stdout_tty:
        mode = "content"

    if mode == "content":
        return mode, None

    if term_width is None:
        return "content", None

    return mode, int(term_width)


def resolve_line_length(
    settings: Mapping[str, Any] | None = None,
    *,
    line_length: Any = None,
    term_width: int | None = None,
    stdout_tty: bool | None = None,
) -> tuple[bool, int | None]:
    """Resolve whether to wrap text and the column budget.

    ``nowrap`` or non-TTY stdout: no wrap. ``terminal``: wrap to ``term_width``.
    A positive int N: wrap to ``min(term_width, N)``.
    Returns ``(wrap, budget_or_none)``.
    """
    settings, term_width, stdout_tty = _term_context(settings, term_width, stdout_tty)
    if line_length is None:
        line_length = settings.get("line_length")

    parsed = parse_line_length(line_length)

    if parsed == "nowrap" or not stdout_tty:
        return False, None

    if term_width is None:
        return False, None

    term = int(term_width)
    if parsed == "terminal":
        return True, term
    return True, min(term, int(parsed))


def wrap_lines(text: str, width: int) -> str:
    """Wrap each line of *text* to *width*, keeping line breaks and indentation."""
    out = []
    for line in text.split("\n"):
        indent = line[: len(line) - len(line.lstrip())]
        if len(line) <= width or not line.strip():
            out.append(line)
            continue
        out.append(
            textwrap.fill(
                line.strip(),
                width=width,
                initial_indent=indent,
                subsequent_indent=indent,
                break_long_words=False,
                break_on_hyphens=False,
            )
        )
    return "\n".join(out)


def pformat_truncated(data, line_length=None, term_width=None, stdout_tty=None, **_):
    """Pretty-print *data*, optionally wrapping to the resolved line length."""
    wrap, budget = resolve_line_length(
        line_length=line_length, term_width=term_width, stdout_tty=stdout_tty
    )
    if not wrap or budget is None:
        return pformat(data)

    formatted = pformat(data, width=budget)
    return wrap_lines(formatted, budget)
