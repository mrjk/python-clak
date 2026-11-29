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

Optional mixins (also from ``clak``): ApiServerMixin, ApiEndpointMixin, LoggingOptMixin, RuntimeOptMixin, RichHelpMixin, LongHelpMixin,
Show/List/Pprint/Raw/Markdown/Rst/Data/CompositeViewMixin, completion,
XDGConfFileMixin / XDGDataDirMixin / XDGCacheDirMixin / XDGLogDirMixin,
WorkDirMixin.

Secondary entry points: ``clak.exception``, ``clak.views`` (view classes),
``clak.comp`` (mixins). Internal layout: ``clak.core``, ``clak.runtime``,
``clak.views``, ``clak.comp``.
"""

from typing import TYPE_CHECKING

from clak.core.argp import ONE_OR_MORE, OPTIONAL, SUPPRESS, ZERO_OR_MORE
from clak.core.descriptors import Arg, Argument, Opt, SubParser
from clak.core.help_render import RecursiveHelpFormatter
from clak.core.parser import Command, Parser, ParserNode

if TYPE_CHECKING:
    from clak.comp.api import ApiEndpointMixin, ApiServeCmd, ApiServerMixin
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


_LAZY_EXPORTS = {
    "ApiEndpointMixin": "clak.comp.api",
    "ApiServeCmd": "clak.comp.api",
    "ApiServerMixin": "clak.comp.api",
    "CompCmdRender": "clak.comp.completion",
    "CompRenderCmdMixin": "clak.comp.completion",
    "CompRenderOptMixin": "clak.comp.completion",
    "WorkDirMixin": "clak.comp.config",
    "XDGCacheDirMixin": "clak.comp.config",
    "XDGConfFileMixin": "clak.comp.config",
    "XDGDataDirMixin": "clak.comp.config",
    "XDGLogDirMixin": "clak.comp.config",
    "LongHelpMixin": "clak.comp.help",
    "RichHelpMixin": "clak.comp.help",
    "LoggingOptMixin": "clak.comp.logging",
    "RuntimeOptMixin": "clak.comp.runtime",
    "CompositeViewMixin": "clak.comp.views",
    "DataViewMixin": "clak.comp.views",
    "ListViewMixin": "clak.comp.views",
    "MarkdownViewMixin": "clak.comp.views",
    "PprintViewMixin": "clak.comp.views",
    "RawViewMixin": "clak.comp.views",
    "RstViewMixin": "clak.comp.views",
    "ShowViewMixin": "clak.comp.views",
}


def _lazy_export(name):
    """Import an optional component on first access (keeps ``import clak`` light)."""
    module = _LAZY_EXPORTS.get(name)
    if module is None:
        return None
    from importlib import import_module

    value = getattr(import_module(module), name)
    globals()[name] = value
    return value


def __getattr__(name):
    """Resolve ``__version__`` and the optional ``clak.comp`` exports lazily."""
    if name != "__version__":
        value = _lazy_export(name)
        if value is None:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        return value
    from importlib.metadata import PackageNotFoundError, version

    try:
        value = version("mrjk.clak")
    except PackageNotFoundError:
        value = "0.0.0"
    globals()["__version__"] = value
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
    "ApiEndpointMixin",
    "ApiServeCmd",
    "ApiServerMixin",
    "RuntimeOptMixin",
    "SUPPRESS",
    "ShowViewMixin",
    "SubParser",
    "WorkDirMixin",
    "XDGCacheDirMixin",
    "XDGConfFileMixin",
    "XDGDataDirMixin",
    "XDGLogDirMixin",
    "ZERO_OR_MORE",
]
