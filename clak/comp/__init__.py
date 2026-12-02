"""Clak Component Module

This module provides core component mixins for extending parser functionality:

- CompCmdRender: Base completion rendering class
- CompRenderCmdMixin: Adds command completion support to parsers
- CompRenderOptMixin: Adds option completion support to parsers
- XDGConfFileMixin: Adds --conf-file (XDG default) and config-file loading
- XDGDataDirMixin / XDGCacheDirMixin / XDGLogDirMixin: Add one XDG path flag each
- WorkDirMixin: Adds -W/--work-dir (changes the process working directory)
- InspectMixin (ClakInspect): Adds --cli-inspect (env vars, mixins, tree, runtime)
- LoggingOptMixin: Adds structured logging configuration
- RuntimeOptMixin: Adds --interactive/--no-input/--yes runtime flags
- ApiServerMixin / ApiEndpointMixin / ApiServeCmd: Serve commands over HTTP (extra: api);
  ApiGetMixin / ApiPostMixin / ApiPutMixin / ApiPatchMixin / ApiDeleteMixin set the method
- LongHelpMixin: -h prints the short help, --help the full one
- RichHelpMixin: Optional re-opt-in for Rich-colored --help after a parent opt-out
- Show/List/Pprint/Raw/Markdown/Rst/Data/CompositeViewMixin: Auto CLI views + options

These components can be mixed into parser classes to add specific features.
The completion mixins enable rich command-line completion; config and logging
mixins provide XDG paths, config loading, and logging setup.
"""

from typing import TYPE_CHECKING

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
    from clak.comp.ui import set_ui_settings, ui_policy, ui_session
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
    "ApiDeleteMixin": "clak.comp.api",
    "ApiEndpointMixin": "clak.comp.api",
    "ApiGetMixin": "clak.comp.api",
    "ApiPatchMixin": "clak.comp.api",
    "ApiPostMixin": "clak.comp.api",
    "ApiPutMixin": "clak.comp.api",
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
    "ClakInspect": "clak.comp.inspect",
    "InspectMixin": "clak.comp.inspect",
    "LoggingOptMixin": "clak.comp.logging",
    "RuntimeOptMixin": "clak.comp.runtime",
    "set_ui_settings": "clak.comp.ui",
    "ui_policy": "clak.comp.ui",
    "ui_session": "clak.comp.ui",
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
    value = _lazy_export(name)
    if value is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return value


def __dir__():
    return sorted([*globals(), *_LAZY_EXPORTS])
