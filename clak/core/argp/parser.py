"""Stable ArgumentParser across Python 3.10-3.14."""

from __future__ import annotations

import argparse
import difflib
from typing import Any, cast

from clak.core.argp import errors
from clak.core.argp.actions import SubParsersAction
from clak.core.argp.capabilities import ArgparseCapabilities


def _tag_error(err: argparse.ArgumentError, parser: argparse.ArgumentParser) -> None:
    """Record the parser that raised *err* (read back by the dispatcher)."""
    cast("Any", err).clak_parser = parser


class ArgumentParser(argparse.ArgumentParser):
    """Argparse adapter with Clak-stable parse and error behavior.

    Does not import ParserNode. The owner sets ``parse_intermixed`` and
    optional ``clak_help_renderer`` (duck-typed ``format_help``).
    ``format_usage`` stays stdlib argparse (uncolored ``usage:`` prefix).
    """

    def __init__(
        self,
        *args,
        clak_instance=None,
        parse_intermixed=True,
        capabilities=None,
        **kwargs,
    ):
        self.capabilities = capabilities or ArgparseCapabilities.detect()
        if self.capabilities.has_color_kwarg:
            kwargs.setdefault("color", False)
        else:
            kwargs.pop("color", None)
        super().__init__(*args, **kwargs)
        self._usage_before_intermixed: Any = None
        self.clak_instance: Any = clak_instance
        self.parse_intermixed: bool = parse_intermixed
        self._intermixed_reentrant = False
        self.clak_help_renderer: Any = None
        self._validating_action = False

    @property
    def clak_usage(self) -> str | None:
        """User-provided usage; argparse < 3.12 overwrites ``usage`` while
        parsing intermixed args (so ``-h`` there would see its own text)."""
        saved = self._usage_before_intermixed
        return self.usage if saved is None else saved[0]

    def add_argument(self, *args, **kwargs):
        # argparse builds a HelpFormatter per call only to validate the
        # metavar; skip its terminal-size lookup (a syscall) in that case.
        self._validating_action = True
        try:
            return super().add_argument(*args, **kwargs)
        finally:
            self._validating_action = False

    def _get_formatter(self):
        if self._validating_action:
            try:
                return cast("Any", self.formatter_class)(prog=self.prog, width=80)
            except TypeError:  # custom formatter without a ``width`` option
                pass
        return super()._get_formatter()

    def format_help(self):
        renderer = self.clak_help_renderer
        if renderer is not None:
            return renderer.format_help()
        return super().format_help()

    def error(self, message):
        if getattr(self, "exit_on_error", True):
            return super().error(message)
        err = argparse.ArgumentError(None, message)
        _tag_error(err, self)
        raise err

    def _check_value(self, action, value):
        if isinstance(action, SubParsersAction):
            self._check_command(action, value)
            return
        if action.choices is not None and value not in action.choices:
            msg = errors.invalid_choice_message(value, action.choices)
            raise argparse.ArgumentError(action, msg)

    def _check_command(self, action, value):
        """Validate a subcommand name; the action expands a unique prefix.

        Errors use ``ArgumentError(None, ...)`` so the internal
        ``__cli_cmd__N`` dest never reaches the user.
        """
        if action.resolve(value) is not None:
            return
        names = action.command_names()
        if action.allow_abbrev:
            matches = action.prefix_matches(value) if value else []
            if len(matches) > 1:
                raise argparse.ArgumentError(
                    None, errors.ambiguous_command_message(value, matches)
                )
        suggestions = [name for name in names if value and name.startswith(value)]
        for name in difflib.get_close_matches(value, names, n=3, cutoff=0.75):
            if name not in suggestions:
                suggestions.append(name)
        raise argparse.ArgumentError(
            None,
            errors.unknown_command_message(value, names, suggestions[:3]),
        )

    def _supports_intermixed(self):
        """True when argparse intermixed parse can run on this parser.

        Subparsers (nargs=PARSER) and remainder positionals are incompatible.
        """
        for action in self._get_positional_actions():
            if action.nargs in (argparse.PARSER, argparse.REMAINDER):
                return False
        return True

    def _use_intermixed(self):
        """True when the owner enabled intermixed and this parser can run it.

        Python 3.10-3.11 parse_known_intermixed_args calls parse_known_args
        twice. Those reentrant calls must use standard parse, not intermixed.
        """
        if self.capabilities.intermixed_reenters and self._intermixed_reentrant:
            return False
        if not self.parse_intermixed:
            return False
        return self._supports_intermixed()

    def parse_known_args(self, args=None, namespace=None):
        try:
            if self._use_intermixed():
                self._intermixed_reentrant = True
                self._usage_before_intermixed = (self.usage,)
                try:
                    return super().parse_known_intermixed_args(args, namespace)
                finally:
                    self._intermixed_reentrant = False
                    self._usage_before_intermixed = None
            return super().parse_known_args(args, namespace)
        except argparse.ArgumentError as err:
            if getattr(err, "clak_parser", None) is None:
                _tag_error(err, self)
            raise

    def parse_args(self, args=None, namespace=None):
        parsed, argv = self.parse_known_args(args, namespace)
        if argv:
            msg = errors.unrecognized_arguments_message(argv)
            if self.exit_on_error:
                self.error(msg)
            err = argparse.ArgumentError(None, msg)
            leaf = getattr(parsed, "__cli_self__", None)
            _tag_error(err, getattr(leaf, "parser", None) or self)
            raise err
        return parsed
