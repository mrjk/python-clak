"""
Provides logging functionality and configuration for CLI applications.

This module implements a flexible logging system with the following key features:
- Configurable log levels and verbosity through CLI arguments
- Support for colored output (when coloredlogs is installed)
- Multiple log formatters (default, extended, audit, debug)
- Hierarchical logger naming with prefix/suffix support
- Mixin class for easy integration with CLI parsers

The logging system can be configured through Meta settings in parser classes:
- log_prefix: Sets the base name for loggers (typically __name__)
- log_suffix: Controls the right part of logger names
- log_default_level: Sets the default logging level
- log_levels: Cumulative ``-v`` tiers as ``LEVEL|logger`` entries; logger names
  may use the ``{package}`` field (e.g. ``"INFO|{package}"``)
- log_package: Value of ``{package}``. Default: first segment of ``log_prefix``,
  else of the parser module

Notes:
- Set ``log_prefix`` (typically ``__name__``) so ``self.logger`` uses your app namespace.



Example:

    class AppMain(LoggingOptMixin,Parser):


        class Meta:

            log_prefix = f"{__name__}"    # AKA myapp
            # log_prefix = f"other_prefix.{__name__}"
            # log_prefix = f"{__name__}.other_prefix"
            # log_suffix = "suffix"

        def cli_group(self, ctx, **_):
            "Main group"

            # Usual logger, usually from logger = logging.getLogger(__name__)
            logger.debug("Hello World - App")
            logger.info("Hello World - App")
            logger.warning("Hello World - App")
            logger.error("Hello World - App")

            # Only useful when `log_prefix` is set
            self.logger.debug("Hello World - Self")
            self.logger.info("Hello World - Self")
            self.logger.warning("Hello World - Self")
            self.logger.error("Hello World - Self")


Without log_prefix set (by default):
```
 WARNING myapp.cli                 Hello World - App
   ERROR myapp.cli                 Hello World - App
 WARNING clak.core.parser          Hello World - Self
   ERROR clak.core.parser          Hello World - Self
```


With log_prefix set:
```
 WARNING myapp.cli                 Hello World - App
   ERROR myapp.cli                 Hello World - App
 WARNING myapp.cli.AppMain         Hello World - Self
   ERROR myapp.cli.AppMain         Hello World - Self
```

"""

import argparse
import logging
import logging.config
from types import SimpleNamespace

from clak._optional import optional
from clak.common import env_bool
from clak.comp._base import MixinBase
from clak.core._dispatch import TRACE_FLAG
from clak.core.descriptors import Argument, MetaSetting
from clak.exception import ClakAppError
from clak.runtime.envvars import get as env_get
from clak.runtime.envvars import node_prefixes
from clak.runtime.log_levels import register_clak_log_levels
from clak.runtime.settings import CLAK_LOG_COLORS_ENV as DEFAULT_LOG_COLORS_ENV
from clak.runtime.settings import (
    ENV_LOG_COLORS,
    LOG_FORMAT,
    ClakSettings,
    apply_coloredlogs_defaults,
    resolve_log_colors,
)


def _coloredlogs():
    """coloredlogs module with Clak styles applied, or None."""
    if not ClakSettings.current().colors:
        return None
    module = optional("coloredlogs")
    if module is not None:
        apply_coloredlogs_defaults(module)
    return module


register_clak_log_levels()

logger = logging.getLogger(__name__)

# Available ``--log-format`` styles: name -> logging.Formatter options.
LOG_FORMATTERS = {
    "default": {"format": LOG_FORMAT},
    "extended": {
        "format": "[%(levelname)8s] %(name)s: %(message)s",
        "datefmt": "%H:%M:%S",
    },
    "audit": {
        "format": "%(asctime)s.%(msecs)03d [%(levelname)s] %(name)s: %(message)s",
        "datefmt": "%Y-%m-%d %H:%M:%S",
    },
    "debug": {
        "format": "%(msecs)03d %(levelname)8s %(name)-30s %(message)-80s"
        "\t[%(filename)s/%(funcName)s:%(lineno)d]",
        "datefmt": "%H:%M:%S",
    },
}

DEFAULT_LOG_LEVEL = logging.WARNING
# Logger names accept ``str.format`` fields (``{package}``).
DEFAULT_LOG_LEVELS = [
    ["WARNING|{package}"],  # no -v
    ["INFO|{package}"],  # -v
    ["DEBUG|{package}", "DEBUG|clak"],  # -vv
    ["DEBUG|"],  # -vvv (root)
]


def _logger_entry(**conf):
    """Build a dictConfig logger entry bound to the default handler."""
    return {
        "handlers": ["default"],
        "propagate": False,
        **conf,
    }


LOG_SUFFIX_FLAT = "==FLAT=="  # {log_prefix}.{ClassName}
LOG_SUFFIX_NESTED = "==NESTED=="  # {log_prefix} + dotted command path


def _dotted_suffix(value):
    """Normalize a logger suffix so a non-empty value starts with ``.``."""
    suffix = str(value)
    if suffix and not suffix.startswith("."):
        return f".{suffix}"
    return suffix


def configure_logging(
    loggers=None,
    level="WARNING",
    colors=False,
    formatter="default",
    level_styles=None,
):
    "Apply the application logging configuration (dictConfig); returns nothing"

    loggers = loggers or {}

    # Settings
    fclass = "logging.Formatter"
    formatter_kwargs = {}
    if colors and _coloredlogs():
        # Require coloredlogs
        fclass = "coloredlogs.ColoredFormatter"
        if level_styles is not None:
            formatter_kwargs["level_styles"] = level_styles

    # Define formatters
    formatters = {
        name: {"()": fclass, **spec, **formatter_kwargs}
        for name, spec in LOG_FORMATTERS.items()
    }

    # Assert arguments
    if formatter not in formatters:
        choice = ",".join(formatters.keys())
        raise ValueError(
            f"Invalid formatter: '{formatter}', please choose one of: {choice}"
        )

    # Logging config
    logging_config = {
        "version": 1,
        "disable_existing_loggers": False,  # Breaks exisitng logger if True
        # How logs looks like
        "formatters": formatters,
        # Where goes the logs
        "handlers": {
            "default": {
                "level": level,
                "formatter": formatter,
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stderr",  # Default is stderr
            },
        },
        # Where logs come from
        "loggers": {
            # Used to catch ALL logs
            "": _logger_entry(level="WARNING"),  # root logger
        },
    }

    # Prepare logger components
    for name, conf in loggers.items():
        logging_config["loggers"][name] = _logger_entry(**conf)

    # Load logger
    logging.config.dictConfig(logging_config)


def _format_logger_name(name, fields):
    """Expand ``{package}``-style fields of a logger name."""
    try:
        return name.format_map(fields)
    except (KeyError, IndexError, ValueError) as err:
        valid = ", ".join(f"{{{key}}}" for key in fields)
        raise ValueError(
            f"Invalid logger name {name!r} ({err!r}), valid fields: {valid}"
        ) from err


def _log_colors_env(node) -> str:
    """Env var name(s) read for ``--log-colors``, for help text.

    ``Meta.log_colors_env`` (legacy alias) wins; else the names built from
    ``Meta.env_prefixes``, joined by ``/``.
    """
    alias = node.query_cfg_parents("log_colors_env", default=None)
    if alias:
        return alias
    return "/".join(ENV_LOG_COLORS.names(node_prefixes(node)))


def _log_colors_value(node):
    """Env value for ``--log-colors`` (None when unset)."""
    alias = node.query_cfg_parents("log_colors_env", default=None)
    if alias:
        return env_bool(alias)
    return env_get(ENV_LOG_COLORS, node_prefixes(node))


class LoggingOptMixin(MixinBase):
    "Logging options support"

    verbosity = Argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase verbosity level (-v, -vv, -vvv, -vvvv)",
        api=False,
    )

    log_format = Argument(
        "--log-format",
        choices=list(LOG_FORMATTERS),
        help="Set log formatter",
        default="default",
        api=False,
    )

    app_trace_mode = Argument(
        TRACE_FLAG,
        default=False,
        action=argparse.BooleanOptionalAction,
        help="Enable trace logging on errors",
        api=False,
    )

    log_colors = Argument(
        "--log-colors",
        default=None,
        action=argparse.BooleanOptionalAction,
        help=(
            "Enable colored logs (default: on for TTY; "
            "override with {log_colors_env} or this flag)"
        ),
        api=False,
    )

    # Meta settings
    meta__config__log_prefix = MetaSetting(
        help=(
            "Base name for self.logger, usually __name__. "
            "If omitted, the parser module name is used."
        ),
    )
    meta__config__log_suffix = MetaSetting(
        help="Suffix of the logger name, override the right part.",
    )
    meta__config__log_default_level = MetaSetting(
        help="Default log level of the logger, usually WARNING, INFO or DEBUG",
    )

    meta__config__log_levels = MetaSetting(
        help="List of log levels to use, usually INFO and DEBUG",
    )

    meta__config__log_package = MetaSetting(
        help=(
            "Value of the {package} field in log_levels/log_silent. "
            "Default: first segment of log_prefix, else of the parser module."
        ),
    )

    meta__config__log_silent = MetaSetting(
        help="List of loggers to silent, usually too verbose loggers",
    )

    meta__config__log_colors_env = MetaSetting(
        help=(
            "Env var name for --log-colors default (help text + resolve). "
            f"Default: {DEFAULT_LOG_COLORS_ENV}"
        ),
    )

    logger = None

    def _prepare_argument(self, key: str, arg: Argument) -> Argument:
        """Format ``--log-colors`` help with ``Meta.log_colors_env``."""
        arg = super()._prepare_argument(key, arg)
        if key == "log_colors":
            help_text = arg.kwargs.get("help")
            if isinstance(help_text, str) and "{log_colors_env}" in help_text:
                env_name = _log_colors_env(self)
                arg = arg.with_kwargs(help=help_text.format(log_colors_env=env_name))
        return arg

    @staticmethod
    def _log_level(value):
        "Return a validated numeric logging level."
        if isinstance(value, int):
            return value
        if not isinstance(value, str):
            raise TypeError(f"Log level must be a string or integer, got {type(value)}")
        # logging has no public name→level map on all supported Pythons.
        name_to_level = logging._nameToLevel
        level = name_to_level.get(value.upper())
        if level is None:
            choices = ", ".join(sorted(name_to_level))
            raise ValueError(f"Unknown log level '{value}', choose one of: {choices}")
        return level

    @staticmethod
    def _log_package(instance):
        "Package name for ``{package}``: Meta.log_package, log_prefix, module."
        package = instance.query_cfg_parents("log_package", default=None)
        if package is None:
            package = instance.query_cfg_parents("log_prefix", default=None)
        if package is None:
            package = instance.__class__.__module__
        return str(package).split(".", maxsplit=1)[0]

    def assemble_user_config(self, configs, package=""):
        """Build cumulative verbosity tiers from ``Meta.log_levels``.

        Explicit entries use ``LEVEL|logger``. Legacy configurations containing
        only logger names are expanded to INFO and DEBUG tiers for each group.
        Logger names may use the ``{package}`` field.
        """
        fields = {"package": package}
        if not isinstance(configs, list) or not configs:
            raise ValueError("log_levels must be a non-empty list of lists")
        if not all(isinstance(tier, list) for tier in configs):
            raise TypeError("Each log_levels tier must be a list")

        entries = [entry for tier in configs for entry in tier]
        if not all(isinstance(entry, str) for entry in entries):
            raise TypeError("Each log_levels entry must be a string")

        legacy = all("|" not in entry for entry in entries)
        if legacy:
            configs = [
                [f"{logging.getLevelName(level)}|{logger_name}" for logger_name in tier]
                for tier in configs
                for level in (logging.INFO, logging.DEBUG)
            ]

        user_config = []
        for idx, lvl_config in enumerate(configs):
            final = []
            for entry in lvl_config:
                if "|" in entry:
                    level_name, logger_name = entry.split("|", maxsplit=1)
                    level = self._log_level(level_name)
                else:
                    logger_name = entry
                    level = (logging.INFO, logging.DEBUG)[idx % 2]
                final.append(
                    SimpleNamespace(
                        logger_name=_format_logger_name(logger_name, fields),
                        level=level,
                    )
                )
            user_config.append(final)
        return user_config

    def select_user_config(self, user_config, req=0):
        "Select user config from requested level"
        max_level = len(user_config) - 1
        if not isinstance(req, int) or req < 0:
            raise ClakAppError(f"Verbosity must be a non-negative integer, got {req!r}")
        req = min(req, max_level)  # extra -v beyond the last tier: stay at max

        req_config = {}
        for idx, logger_config in enumerate(user_config):
            if idx > req:
                break

            for logger_ns in logger_config:
                req_config[logger_ns.logger_name] = _logger_entry(level=logger_ns.level)

        return SimpleNamespace(
            config=req_config,
            max_level=max_level,
            level=req,
        )

    def cli_hook__logging(self, instance, ctx, **_):
        "Configure logging once (first node), then bind a logger to *instance*"

        logger.debug("Load Logging hook for %s", instance)
        # An HTTP API request leaves the server's logging alone.
        if ctx.cli_first and not ctx.plugins.get("api"):
            self._configure_logging(instance, ctx)
        self._bind_logger(instance, ctx)

    def _configure_logging(self, instance, ctx):
        "Build the logging config from Meta + CLI flags and apply it."
        log_levels = instance.query_cfg_parents("log_levels", default=None)
        log_silent = instance.query_cfg_parents("log_silent", default=None)
        log_default_level = instance.query_cfg_parents(
            "log_default_level", default=DEFAULT_LOG_LEVEL
        )
        if log_default_level is None:
            log_default_level = DEFAULT_LOG_LEVEL
        log_verbosity = ctx.args.verbosity
        log_colors = resolve_log_colors(
            ctx.args.get("log_colors"),
            env_value=_log_colors_value(instance),
        )

        log_silent = log_silent or []
        if not isinstance(log_silent, list) or not all(
            isinstance(name, str) for name in log_silent
        ):
            raise TypeError("log_silent must be a list of logger names")

        package = self._log_package(instance)
        log_silent = [_format_logger_name(n, {"package": package}) for n in log_silent]
        user_config = self.assemble_user_config(
            log_levels or DEFAULT_LOG_LEVELS, package=package
        )
        log_config = self.select_user_config(user_config, req=log_verbosity)

        logger_config = {
            "": _logger_entry(level=self._log_level(log_default_level)),
        }
        logger_config.update(log_config.config)

        logs_silenced = log_verbosity < log_config.max_level
        if logs_silenced:
            for logger_name in log_silent:
                logger_config[logger_name] = _logger_entry(level=logging.WARNING)

        configure_logging(
            loggers=logger_config,
            level=logging.NOTSET,
            formatter=ctx.args.log_format,
            colors=log_colors,
        )

        logger.info(
            "Logging set to %s/%s",
            log_verbosity,
            log_config.max_level,
        )
        for name, conf in logger_config.items():
            logger.info("  %s: %s", logging.getLevelName(int(conf["level"])), name)
        if log_silent:
            if logs_silenced:
                logger.info("Logging to WARNING: %s", ", ".join(log_silent))
            else:
                logger.info("All configured logs are shown")

    def _bind_logger(self, instance, ctx):
        "Set ``instance.logger`` and publish the naming choices in ``ctx.plugins``."
        log_prefix = instance.query_cfg_parents("log_prefix", default=None)
        log_suffix = instance.query_cfg_parents("log_suffix", default=None)
        if log_suffix is None:
            log_suffix = LOG_SUFFIX_FLAT

        if log_suffix == argparse.SUPPRESS:
            suffix = ""
        elif log_suffix == LOG_SUFFIX_FLAT:
            suffix = f".{instance.__class__.__name__}"
        elif log_suffix == LOG_SUFFIX_NESTED:
            suffix = _dotted_suffix(instance.get_fname(attr="key"))
        else:
            suffix = _dotted_suffix(log_suffix)

        log_name = instance.__class__.__module__
        if log_prefix is not None:
            log_name = f"{log_prefix}{suffix}"
        instance.logger = logging.getLogger(log_name)
        logger.debug("Enable logging for '%s': %s", instance, log_name)

        logger.debug("Logging hook loaded for %s", instance)

        ctx.plugins.update(
            {
                "log_acquired_root_logger": True,
                "log_prefix": log_prefix,
                "log_suffix_req": log_suffix,
                "log_suffix": suffix,
            }
        )
