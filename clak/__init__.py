"""Clak: A Command Line Application Kit.

Clak is a framework for building command line applications in Python. It extends
and enhances Python's argparse with features like:

- Simplified parser composition and inheritance
- Rich command completion support
- XDG Base Directory path flags and config-file loading (`XDGConfFileMixin`,
  `XDGDataDirMixin`, `XDGCacheDirMixin`, `XDGLogDirMixin`)
- Structured logging configuration
- Recursive subcommand handling

Canonical public API (import from ``clak``):
- Parser: root/command class (auto-dispatches on init unless parse=False)
- Argument: positional or optional argument descriptor
- Arg / Opt: optional sugar for positionals vs flags (Argument still accepts both)
- Command: nested subcommand descriptor (``SubParser`` is the class name)

Errors: ClakUserError (clean CLI error, HTTP 400 or its ``status``), ApiError.

Optional mixins (also from ``clak``): ApiServerMixin, ApiEndpointMixin,
ApiGet/Post/Put/Patch/DeleteMixin, LoggingOptMixin, RuntimeOptMixin, RichHelpMixin, LongHelpMixin,
Show/List/Pprint/Raw/Markdown/Rst/Data/CompositeViewMixin, completion,
XDGConfFileMixin / XDGDataDirMixin / XDGCacheDirMixin / XDGLogDirMixin,
WorkDirMixin, InspectMixin (ClakInspect).

Secondary entry points: ``clak.exception``, ``clak.views`` (view classes),
``clak.comp`` (mixins). Internal layout: ``clak.core``, ``clak.runtime``,
``clak.views``, ``clak.comp``.
"""

from typing import TYPE_CHECKING

from clak.core.argp import ONE_OR_MORE, OPTIONAL, SUPPRESS, ZERO_OR_MORE
from clak.core.descriptors import Arg, Argument, Opt, SubParser
from clak.core.help_render import RecursiveHelpFormatter
from clak.core.parser import Command, Parser, ParserNode
from clak.exception import ApiError, ClakUserError

if TYPE_CHECKING:
    from clak.comp.api import (
        ApiDeleteMixin,
        ApiEndpointMixin,
        ApiGetMixin,
        ApiPatchMixin,
        ApiPostMixin,
        ApiPutMixin,
        ApiServeCmd,
        ApiServerMixin,
    )
    from clak.comp.completion import (
        CompCmdRender,
        CompRenderCmdMixin,
        CompRenderOptMixin,
    )
    from clak.comp.config import (
        WorkDirMixin,
        XDGCacheDirMixin,
        XDGConfFileMixin,
        XDGDataDirMixin,
        XDGLogDirMixin,
    )
    from clak.comp.help import LongHelpMixin, RichHelpMixin
    from clak.comp.inspect import ClakInspect, InspectMixin
    from clak.comp.logging import LoggingOptMixin
    from clak.comp.runtime import RuntimeOptMixin
    from clak.comp.views import (
        CompositeViewMixin,
        DataViewMixin,
        ListViewMixin,
        MarkdownViewMixin,
        PprintViewMixin,
        RawViewMixin,
        RstViewMixin,
        ShowViewMixin,
    )


# The UI helpers live in ``clak.comp`` only; every other component is also
# reachable from the root.
_ROOT_EXCLUDED = frozenset({"set_ui_settings", "ui_policy", "ui_session"})


def __getattr__(name):
    """Resolve ``__version__`` and the optional ``clak.comp`` exports lazily."""
    if name == "__version__":
        from importlib.metadata import PackageNotFoundError, version

        try:
            value = version("mrjk.clak")
        except PackageNotFoundError:
            value = "0.0.0"
    else:
        from importlib import import_module

        comp = import_module("clak.comp")
        if name in _ROOT_EXCLUDED or name not in comp._LAZY_EXPORTS:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        value = getattr(comp, name)
    globals()[name] = value
    return value


__all__ = [
    "__version__",
    "Arg",
    "Argument",
    "Command",
    "CompCmdRender",
    "CompRenderCmdMixin",
    "CompRenderOptMixin",
    "CompositeViewMixin",
    "DataViewMixin",
    "ListViewMixin",
    "LoggingOptMixin",
    "MarkdownViewMixin",
    "ONE_OR_MORE",
    "OPTIONAL",
    "Opt",
    "Parser",
    "ParserNode",
    "PprintViewMixin",
    "RawViewMixin",
    "RecursiveHelpFormatter",
    "LongHelpMixin",
    "RichHelpMixin",
    "RstViewMixin",
    "ApiDeleteMixin",
    "ApiEndpointMixin",
    "ApiError",
    "ApiGetMixin",
    "ApiPatchMixin",
    "ApiPostMixin",
    "ApiPutMixin",
    "ApiServeCmd",
    "ApiServerMixin",
    "ClakUserError",
    "RuntimeOptMixin",
    "SUPPRESS",
    "ShowViewMixin",
    "SubParser",
    "WorkDirMixin",
    "InspectMixin",
    "ClakInspect",
    "XDGCacheDirMixin",
    "XDGConfFileMixin",
    "XDGDataDirMixin",
    "XDGLogDirMixin",
    "ZERO_OR_MORE",
]
