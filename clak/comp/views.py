"""View mixins for automatic CLI rendering and view options.

Every view option is declared once, as a field of a typed settings class
(:mod:`clak.views.settings`), and exposed here as a :class:`ViewOption` (flag,
help, CLI parser, ``Meta.view_<name>`` normalizer). A concrete mixin only
names its view (``view = ListView``): its options and ``Meta.cli_view`` are
derived from ``view.settings_class``. The ``--flag`` Argument and the
``meta__config__view_<name>`` declaration are generated from them, and
settings collection iterates the same registry. Point ``view`` at your own
``ClakView`` subclass to get a mixin for it.

Option layers (mirror ClakView hierarchy):

1. ClakViewOptMixin — generic (no CLI flags)
2. TableViewOptMixin — table (Show/List): ``width``, ``columns``,
   ``add_index``, ``format``, ``sort_columns``, ``sort_mode``, ``wrap``,
   ``yaml_cells``
3. ListViewMixin — list-only: ``expand_keys``
4. TextLayoutOptMixin — text wrap: ``line_length``
5. TextViewOptMixin — text (Markdown/Rst): ``format`` (``view`` / ``raw``)
   plus ``line_length``
6. PprintViewMixin / RawViewMixin — ``line_length`` only
7. DataViewMixin — structured dump: ``format``, ``compact``, ``color``,
   ``anchors``
8. CompositeViewMixin — table opts + ``expand_keys`` + ``format_scope`` +
   ``line_length`` (return a ``CompositeView``; no auto ``cli_view``)

Example:

    class App(ListViewMixin, Parser):
        class Meta:
            view_cli_options = True  # or False, or ("columns", "add_index")
            view_columns = ("name", "role")
            view_column_names = ("name", "role", "city")
            view_sort_columns = 1
            view_format = "view"
            view_width = "fit"
            view_wrap = "last"

        def cli_run(self, **_):
            return [{"name": "a"}, {"name": "b"}]
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from clak.comp._base import MixinBase
from clak.core.descriptors import Argument, MetaSetting
from clak.views import (
    DataView,
    ListView,
    MarkdownView,
    PprintView,
    RawView,
    RstView,
    ShowView,
)
from clak.views.columns import normalize_wrap_min
from clak.views.settings import (
    CompositeSettings,
    DataSettings,
    ListSettings,
    MarkupSettings,
    TableSettings,
    TextSettings,
)

logger = logging.getLogger(__name__)

_OUTPUT_OPTIONS_GROUP = "output options"
_BOOL_FLAG = {"action": argparse.BooleanOptionalAction}


@dataclass(frozen=True)
class ViewOption:
    """One view option: CLI flag, ``Meta.view_<name>`` default, and parsers.

    Attributes:
        name: Settings key and argparse dest (``columns``).
        help: ``--flag`` help text.
        meta_help: Help for ``meta__config__view_<name>``.
        arg_kwargs: Extra ``Argument`` kwargs (choices, action, metavar...).
        parse: CLI string -> setting (None: use the parsed value as-is).
        normalize: ``Meta`` value -> setting (None: use as-is).
    """

    name: str
    help: str
    meta_help: str
    arg_kwargs: Mapping[str, Any] = field(default_factory=dict)
    parse: Callable[[Any], Any] | None = None
    normalize: Callable[[Any], Any] | None = None

    @property
    def flag(self) -> str:
        """``--kebab-case`` flag for this option."""
        return "--" + self.name.replace("_", "-")

    @property
    def meta_name(self) -> str:
        """``Meta`` attribute holding the default (``view_<name>``)."""
        return f"view_{self.name}"

    def argument(self) -> Argument:
        """Build the CLI ``Argument`` (default None = unset)."""
        return Argument(
            self.flag,
            default=None,
            option_group=_OUTPUT_OPTIONS_GROUP,
            help=self.help,
            api="view",  # always a query parameter shaping the response
            **self.arg_kwargs,
        )


def _option(settings_cls, name: str) -> ViewOption:
    """Build the :class:`ViewOption` of a settings field from its metadata."""
    meta = settings_cls.declared()[name].metadata
    return ViewOption(
        name,
        help=meta["help"],
        meta_help=meta["meta_help"],
        arg_kwargs=meta["flag"],
        parse=meta["parse"],
        normalize=meta["normalize"],
    )


def options_of(settings_cls) -> tuple[ViewOption, ...]:
    """CLI-exposed options of a settings class (fields declaring ``help``)."""
    return tuple(
        _option(settings_cls, name)
        for name, spec in settings_cls.declared().items()
        if spec.metadata["help"]
    )


WIDTH = _option(TableSettings, "width")
COLUMNS = _option(TableSettings, "columns")
ADD_INDEX = _option(TableSettings, "add_index")
YAML_CELLS = _option(TableSettings, "yaml_cells")
TABLE_FORMAT = _option(TableSettings, "format")
SORT_COLUMNS = _option(TableSettings, "sort_columns")
SORT_MODE = _option(TableSettings, "sort_mode")
WRAP = _option(TableSettings, "wrap")
EXPAND_KEYS = _option(ListSettings, "expand_keys")
LINE_LENGTH = _option(TextSettings, "line_length")
TEXT_FORMAT = _option(MarkupSettings, "format")
DATA_FORMAT = _option(DataSettings, "format")
COMPACT = _option(DataSettings, "compact")
COLOR = _option(DataSettings, "color")
ANCHORS = _option(DataSettings, "anchors")
FORMAT_SCOPE = _option(CompositeSettings, "format_scope")

# Every declared view option, derived from the settings classes
# (``*_FORMAT`` share the ``format`` dest).
VIEW_OPTIONS: tuple[ViewOption, ...] = ()
for _cls in (
    TableSettings,
    ListSettings,
    TextSettings,
    MarkupSettings,
    DataSettings,
    CompositeSettings,
):
    VIEW_OPTIONS += tuple(o for o in options_of(_cls) if o not in VIEW_OPTIONS)
del _cls
# Every view option dest, across all mixins (used to filter Arguments).
_ALL_VIEW_OPTION_NAMES = frozenset(opt.name for opt in VIEW_OPTIONS)

_SYNTAX_THEME_SETTING = MetaSetting(
    help=(
        "Pygments/Rich Syntax theme for DataView and Markdown code. "
        "Overrides CLAK_SYNTAX_THEME; default ansi_dark"
    ),
)


class _ViewMixinBase(MixinBase):
    """Shared view-mixin plumbing: option registry, hook, settings collection."""

    # Read by ``docs/scripts/gen_mixin_docs.py`` (inherited by every view mixin).
    __doc_meta__ = {"category": "views"}

    # Options added by this class (not inherited); see ``_view_option_map``.
    _view_options: tuple[ViewOption, ...] = ()
    # When True, ``Meta.view_syntax_theme`` feeds the ``theme`` setting.
    _uses_syntax_theme = False

    meta__config__view_cli_options = MetaSetting(
        help=(
            "Which view CLI options to expose: True (all), False (none), "
            "or a sequence of option names"
        ),
    )

    # Set on a concrete mixin: the view it renders with. Its settings class
    # then provides ``_view_options`` and ``Meta.cli_view``.
    view: type | None = None
    # Extra settings classes whose options are exposed too (no view needed).
    _view_settings_classes: tuple = ()

    def __init_subclass__(cls, **kwargs):
        """Derive options from ``view``; materialize Arguments and Meta."""
        super().__init_subclass__(**kwargs)
        view = vars(cls).get("view")
        sources = vars(cls).get("_view_settings_classes") or (
            (view.settings_class,) if view is not None else ()
        )
        if view is not None and "meta__cli_view" not in vars(cls):
            cls.meta__cli_view = view
        if sources and "_view_options" not in vars(cls):
            inherited = cls._view_option_map()
            derived: dict[str, ViewOption] = {}
            for source in sources:
                for opt in options_of(source):
                    if opt.name not in derived and inherited.get(opt.name) != opt:
                        derived[opt.name] = opt
            cls._view_options = tuple(derived.values())
        for opt in vars(cls).get("_view_options", ()):
            if opt.name not in vars(cls):
                setattr(cls, opt.name, opt.argument())
            setattr(
                cls, f"meta__config__{opt.meta_name}", MetaSetting(help=opt.meta_help)
            )

    @classmethod
    def _view_option_map(cls) -> dict[str, ViewOption]:
        """Options of this mixin stack, nearest class wins per name."""
        out: dict[str, ViewOption] = {}
        for klass in reversed(cls.__mro__):
            for opt in vars(klass).get("_view_options", ()):
                out[opt.name] = opt
        return out

    def _enabled_view_options(self, node=None) -> set[str]:
        """View option names enabled by ``Meta.view_cli_options`` on *node*."""
        node = node or self
        available = set(self._view_option_map())
        configured = node.query_cfg_parents("view_cli_options", default=True)
        if configured is True:
            return available
        if configured is False:
            return set()
        if isinstance(configured, (list, tuple, set, frozenset)):
            requested = set(configured)
            unknown = requested - available
            if unknown:
                raise ValueError(
                    f"Unknown view_cli_options {sorted(unknown)}, "
                    f"available: {sorted(available)}"
                )
            return requested
        raise TypeError(
            "view_cli_options must be True, False, or a sequence of names, "
            f"got {type(configured).__name__}"
        )

    def _column_flag_help(self, base_help: str) -> str:
        """Append Available: names from Meta.view_column_names when configured."""
        names = self.query_cfg_parents("view_column_names", default=None)
        if not names:
            return base_help
        available = ", ".join(str(name) for name in names)
        base = base_help.rstrip()
        if base.endswith("."):
            return f"{base} Available: {available}"
        return f"{base}. Available: {available}"

    def _skip_argument_names(self) -> frozenset[str]:
        return _ALL_VIEW_OPTION_NAMES - frozenset(self._enabled_view_options())

    def _prepare_argument(self, key: str, arg: Argument) -> Argument:
        arg = super()._prepare_argument(key, arg)
        if key in (COLUMNS.name, SORT_COLUMNS.name, WRAP.name):
            arg = arg.with_kwargs(
                help=self._column_flag_help(arg.kwargs.get("help", ""))
            )
        return arg

    @staticmethod
    def _args_get(args: Any, key: str, default=None):
        if isinstance(args, Mapping):
            return args.get(key, default)
        return getattr(args, key, default)

    def collect_view_settings(self, args: Any, node=None) -> dict:
        """Build view render kwargs: set CLI flags, then ``Meta.view_*``.

        *node* is the parser whose ``Meta`` supplies defaults (default: self).
        """
        node = node or self
        options = self._view_option_map()
        enabled = self._enabled_view_options(node)
        settings: dict = {}
        for name, opt in options.items():
            if name not in enabled:
                continue
            raw = self._args_get(args, name, None)
            if raw is not None:
                settings[name] = opt.parse(raw) if opt.parse else raw
                continue
            value = node.query_cfg_parents(opt.meta_name, default=None)
            if value is not None:
                settings[name] = opt.normalize(value) if opt.normalize else value

        if WRAP.name in options:
            value = node.query_cfg_parents("view_wrap_min", default=None)
            if value is not None:
                settings["wrap_min"] = normalize_wrap_min(value)

        if self._uses_syntax_theme:
            value = node.query_cfg_parents("view_syntax_theme", default=None)
            if value is not None:
                settings["theme"] = value
        return settings

    def cli_hook__views(self, instance, ctx, **_):
        "Collect view CLI options into ctx.plugins['view_settings']."
        settings = self.collect_view_settings(ctx.args, node=instance)
        ctx.plugins["view_settings"] = settings
        logger.debug("View settings for %s: %s", instance, settings)


class _SyntaxThemeMixin(_ViewMixinBase):
    """Views that highlight code: adds ``Meta.view_syntax_theme``."""

    _uses_syntax_theme = True
    meta__config__view_syntax_theme = _SYNTAX_THEME_SETTING


class ClakViewOptMixin(_ViewMixinBase):
    """Layer 1: generic ClakView (no CLI flags)."""


class TableViewOptMixin(ClakViewOptMixin):
    """Layer 2: table view options shared by Show and List."""

    _view_settings_classes = (TableSettings,)

    meta__config__view_column_names = MetaSetting(
        help=(
            "Full set of selectable column names shown in --columns / "
            "--sort-columns help (view_columns remains the default display subset)"
        ),
    )
    meta__config__view_wrap_min = MetaSetting(
        help=(
            "Shrink floor for flexible columns: positive int (all of them) "
            "or mapping of column spec to positive int"
        ),
    )


class ShowViewMixin(TableViewOptMixin):
    """Auto-render command results with :class:`~clak.views.ShowView`.

    Adds ``--columns``, ``--add-index`` / ``--no-add-index``,
    ``--format``, ``--sort-columns``, ``--sort-mode``, ``--width``,
    and ``--wrap``.
    Configure exposed flags with ``Meta.view_cli_options``.
    """

    view = ShowView


class ListViewMixin(TableViewOptMixin):
    """Auto-render command results with :class:`~clak.views.ListView`.

    Adds ``--columns``, ``--add-index`` / ``--no-add-index``,
    ``--expand-keys`` / ``--no-expand-keys``, ``--format``,
    ``--sort-columns``, ``--sort-mode``, ``--width``, and ``--wrap``.
    Configure exposed flags with ``Meta.view_cli_options``.
    """

    view = ListView


class TextLayoutOptMixin(ClakViewOptMixin):
    """Text wrap options shared by Raw, Pprint, Markdown, Rst, and Composite."""

    _view_settings_classes = (TextSettings,)


class PprintViewMixin(TextLayoutOptMixin):
    """Auto-render command results with :class:`~clak.views.PprintView`.

    Adds ``--line-length``. Configure exposed flags with ``Meta.view_cli_options``.
    """

    view = PprintView


class TextViewOptMixin(TextLayoutOptMixin):
    """Layer 2: text view options shared by Markdown and Rst."""

    _view_settings_classes = (MarkupSettings,)


class RawViewMixin(TextLayoutOptMixin):
    """Auto-render command results with :class:`~clak.views.RawView`.

    Adds ``--line-length``. Configure exposed flags with ``Meta.view_cli_options``.
    """

    view = RawView


class MarkdownViewMixin(_SyntaxThemeMixin, TextViewOptMixin):
    """Auto-render command results with :class:`~clak.views.MarkdownView`.

    Adds ``--format`` (``view`` / ``raw``) and ``--line-length``.
    Syntax theme: ``Meta.view_syntax_theme`` or ``CLAK_SYNTAX_THEME``, else
    ``ansi_dark``. Configure exposed flags with ``Meta.view_cli_options``.
    """

    view = MarkdownView


class RstViewMixin(TextViewOptMixin):
    """Auto-render command results with :class:`~clak.views.RstView`.

    Adds ``--format`` (``view`` / ``raw``) and ``--line-length``.
    Configure exposed flags with ``Meta.view_cli_options``.
    """

    view = RstView


class DataViewMixin(_SyntaxThemeMixin):
    """Auto-render command results with :class:`~clak.views.DataView`.

    Adds ``--format`` (``json`` / ``yaml``), ``--compact`` / ``--no-compact``,
    ``--color`` / ``--no-color``, and ``--anchors`` / ``--no-anchors``.
    Syntax theme: ``Meta.view_syntax_theme`` or ``CLAK_SYNTAX_THEME``, else
    ``ansi_dark``. Configure exposed flags with ``Meta.view_cli_options``.
    """

    view = DataView


class CompositeViewMixin(TextLayoutOptMixin, TableViewOptMixin):
    """CLI flags for multi-section :class:`~clak.views.CompositeView` output.

    Adds table options, ``--expand-keys``, ``--format-scope``, ``--width``,
    and ``--line-length``. Does **not** set ``Meta.cli_view``: return a
    ``CompositeView(...)`` from ``cli_run``. Table flags apply to the primary
    section only. ``--line-length`` applies to text/pprint sections only.
    ``--expand-keys`` is for a ListView primary; hide it with
    ``Meta.view_cli_options`` when the primary is ShowView.
    ``--format`` is table-scoped (``view`` / ``yaml`` / ``json`` / ``csv``);
    markdown source is in ``--format-scope all`` envelopes, not ``--format raw``.
    """

    _view_settings_classes = (CompositeSettings, TextSettings)
